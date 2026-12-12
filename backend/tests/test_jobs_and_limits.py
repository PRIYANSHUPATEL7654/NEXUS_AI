"""Job queue and rate limit tests against real PostgreSQL locks."""

import os
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

from app import security
from app.database import get_db
from app.main import app
from app.models import BackgroundJob, RateLimitCounter, User
from app.services import import_processing, jobs, rate_limits
from tests.database_case import DatabaseTestCase


class ApiTestCase(DatabaseTestCase):
    """Calls the real API while every session uses the test database."""

    session_modules = (jobs, import_processing)

    def setUp(self):
        super().setUp()
        self.sessions = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)
        for module in self.session_modules:
            patcher = patch.object(module, "SessionLocal", self.sessions)
            patcher.start()
            self.addCleanup(patcher.stop)

        def session():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = session
        self.addCleanup(app.dependency_overrides.clear)
        # Without a "with" block the app's own workers do not start.
        self.client = TestClient(app)
        self.headers = self.headers_for(self.user)

    def headers_for(self, user: User) -> dict[str, str]:
        return {"Authorization": f"Bearer {security.create_access_token(str(user.id))}"}

    def handler(self, run, lane="imports", on_failure=None):
        patcher = patch.dict(jobs.HANDLERS, {"test": jobs.JobHandler(lane, run, on_failure)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, **options) -> BackgroundJob:
        job = jobs.enqueue(self.db, self.user.id, "test", {}, **options)
        self.db.commit()
        return job

    def reload(self, record):
        self.db.expire_all()
        return self.db.get(type(record), record.id)

    def expire_lease(self, job):
        self.reload(job).lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()


class JobQueueTests(ApiTestCase):
    def test_many_workers_run_each_job_once(self):
        ran, lock = [], threading.Lock()

        def run(job):
            with lock:
                ran.append(job.id)
            time.sleep(0.01)

        self.handler(run)
        expected = [self.add().id for _ in range(20)]

        def work():
            while jobs.run_next("imports"):
                pass

        threads = [threading.Thread(target=work) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(ran), expected)

    def test_duplicate_active_jobs_are_merged(self):
        self.handler(lambda job: None)
        first, second = self.add(dedupe_key="same"), self.add(dedupe_key="same")
        self.assertEqual(first.id, second.id)
        jobs.run_next("imports")
        self.assertNotEqual(self.add(dedupe_key="same").id, first.id)

    def test_job_is_recovered_after_its_worker_disappears(self):
        self.handler(lambda job: {"done": True})
        job = self.add()
        with self.sessions() as db:
            jobs.claim(db, "imports")
            self.assertIsNone(jobs.claim(db, "imports"), "a held job must not be taken")
        self.expire_lease(job)
        self.assertTrue(jobs.run_next("imports"))
        job = self.reload(job)
        self.assertEqual((job.status, job.attempts, job.result), ("succeeded", 2, {"done": True}))

    def test_job_that_keeps_stopping_the_process_is_given_up(self):
        failed = []
        self.handler(lambda job: None, on_failure=lambda db, job, message: failed.append(message))
        job = self.add()
        for _ in range(2):
            with self.sessions() as db:
                jobs.claim(db, "imports")
            self.expire_lease(job)
        self.assertFalse(jobs.run_next("imports"))
        self.assertEqual(self.reload(job).status, "failed")
        self.assertEqual(failed, [jobs.INTERRUPTED_MESSAGE])

    def test_result_from_a_worker_that_lost_its_lease_is_ignored(self):
        def run(job):
            with self.sessions() as db:
                db.get(BackgroundJob, job.id).lease_token = "another-worker"
                db.commit()
            return {"late": True}

        self.handler(run)
        job = self.add()
        jobs.run_next("imports")
        job = self.reload(job)
        self.assertEqual((job.status, job.result), ("running", None))

    def test_unexpected_errors_retry_later_then_fail_without_internal_detail(self):
        def crash(job):
            raise RuntimeError("secret internal detail")

        self.handler(crash)
        job = self.add()
        with self.assertLogs("app.services.jobs"):
            jobs.run_next("imports")
        job = self.reload(job)
        self.assertEqual(job.status, "queued")
        self.assertGreater(jobs.seconds_until_due("imports"), 20)
        self.assertFalse(jobs.run_next("imports"))
        job.run_after = datetime.now(timezone.utc)
        self.db.commit()
        with self.assertLogs("app.services.jobs"):
            jobs.run_next("imports")
        job = self.reload(job)
        self.assertEqual(job.status, "failed")
        self.assertNotIn("secret", job.error)

    def test_known_errors_fail_at_once_with_their_message(self):
        def refuse(job):
            raise jobs.JobError("Clear reason")

        self.handler(refuse)
        job = self.add()
        jobs.run_next("imports")
        job = self.reload(job)
        self.assertEqual((job.status, job.error, job.attempts), ("failed", "Clear reason", 1))

    def test_lease_is_renewed_while_a_long_job_runs(self):
        renewed = []

        def run(job):
            time.sleep(0.4)
            with self.sessions() as db:
                renewed.append(db.get(BackgroundJob, job.id).lease_expires_at > job.lease_expires_at)

        self.handler(run)
        self.add()
        with patch.object(jobs, "HEARTBEAT_SECONDS", 0.1):
            jobs.run_next("imports")
        self.assertEqual(renewed, [True])

    def test_only_queued_jobs_of_the_same_user_can_be_cancelled(self):
        self.handler(lambda job: None)
        job = self.add()
        self.assertEqual(jobs.cancel(self.db, self.other_user.id, job.id), 0)
        self.assertEqual(jobs.cancel(self.db, self.user.id, job.id), 1)
        self.assertFalse(jobs.run_next("imports"))

    def test_workers_wake_for_new_work_and_do_not_poll_when_idle(self):
        import_done, ai_started, release = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def slow_ai(job):
            ai_started.set()
            release.wait(10)

        handlers = {
            "test": jobs.JobHandler("imports", lambda job: import_done.set()),
            "test-ai": jobs.JobHandler("ai", slow_ai),
        }
        workers = jobs.JobWorkers()
        with patch.dict(jobs.HANDLERS, handlers), patch.object(jobs, "run_next", wraps=jobs.run_next) as looked:
            workers.start()
            try:
                time.sleep(0.5)
                idle = looked.call_count
                time.sleep(0.7)
                self.assertEqual(looked.call_count, idle)
                jobs.enqueue(self.db, self.user.id, "test-ai", {})
                self.db.commit()
                jobs.wake("ai")
                self.assertTrue(ai_started.wait(5))
                self.add()
                jobs.wake("imports")
                self.assertTrue(import_done.wait(5), "a slow AI job must not block imports")
            finally:
                release.set()
                workers.stop()

    def test_import_runs_through_the_queue(self):
        upload = self.client.post(
            "/files/upload", headers=self.headers, files={"file": ("a.txt", b"Synthetic notes", "text/plain")},
        )
        self.assertEqual(upload.status_code, 201, upload.text)
        payload = {"file_id": upload.json()["id"], "target_module": "knowledge"}
        created = self.client.post("/imports", headers=self.headers, json=payload)
        self.assertEqual((created.status_code, created.json()["status"]), (202, "uploaded"))
        self.assertTrue(jobs.run_next("imports"))
        ready = self.client.get(f"/imports/{created.json()['id']}", headers=self.headers).json()
        self.assertEqual(ready["status"], "awaiting_review")

    def test_import_that_keeps_stopping_the_process_is_reported_as_failed(self):
        job = self.add_job(self.add_file(self.user), "knowledge", status="extracting")
        import_processing.queue_import(self.db, job)
        queued = jobs.find_active(self.db, import_processing.import_key(job.id))
        queued.attempts, queued.status = 2, "running"
        queued.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(import_processing.fail_interrupted_imports(self.db), 0)
        jobs.run_next("imports")
        job = self.reload(job)
        self.assertEqual((job.status, job.failure_reason), ("failed", jobs.INTERRUPTED_MESSAGE))


class RateLimitTests(ApiTestCase):
    def login(self, email="owner@nexus.test", password="wrong-password", headers=None):
        return self.client.post("/auth/login", data={"username": email, "password": password}, headers=headers)

    def give_password(self):
        self.user.hashed_password = security.hash_password("synthetic-password")
        self.db.commit()

    def test_failed_sign_ins_are_limited_per_account(self):
        self.give_password()
        self.assertEqual([self.login().status_code for _ in range(10)], [401] * 10)
        blocked = self.login(password="synthetic-password")
        self.assertEqual(blocked.status_code, 429)
        self.assertGreater(int(blocked.headers["Retry-After"]), 0)
        self.assertEqual(self.login("OWNER@nexus.test").status_code, 429)
        self.assertEqual(self.login("other@nexus.test").status_code, 401)

    def test_successful_sign_ins_do_not_use_up_the_limit(self):
        self.give_password()
        self.assertEqual({self.login(password="synthetic-password").status_code for _ in range(12)}, {200})

    def test_unknown_accounts_look_the_same_as_known_ones(self):
        self.give_password()
        with patch.object(security, "verify_password", wraps=security.verify_password) as verify:
            known, unknown = self.login(), self.login("nobody@nexus.test")
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))
        self.assertEqual(verify.call_count, 2, "both cases must do the slow password check")
        self.assertEqual([self.login("nobody@nexus.test").status_code for _ in range(10)][-1], 429)

    def test_address_limit_cannot_be_avoided_with_a_forged_header(self):
        codes = [
            self.login(f"user{index}@nexus.test", headers={"X-Forwarded-For": f"203.0.113.{index}"}).status_code
            for index in range(31)
        ]
        self.assertEqual(codes, [401] * 30 + [429])

    def test_simultaneous_requests_cannot_exceed_the_limit(self):
        rule = rate_limits.RateLimit("test", 5, 3600, "Full")
        allowed, barrier = [], threading.Barrier(20)

        def attempt():
            with self.sessions() as db:
                barrier.wait()
                try:
                    rate_limits.enforce(db, rule, "same")
                    allowed.append(1)
                except rate_limits.HTTPException:
                    pass

        threads = [threading.Thread(target=attempt) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(len(allowed), 5)

    def test_registration_limit_and_default_timezone(self):
        def register(index):
            return self.client.post("/auth/register", json={
                "name": "Synthetic", "email": f"new{index}@example.com", "age": 30, "password": "synthetic-password",
            }).status_code

        self.assertEqual([register(index) for index in range(6)], [201] * 5 + [429])
        created = self.db.scalar(select(User).where(User.email == "new0@example.com"))
        self.assertEqual(created.profile.timezone, "Asia/Kolkata")

    def test_upload_limit_is_separate_for_each_user(self):
        def upload(headers):
            return self.client.post(
                "/files/upload", headers=headers, files={"file": ("a.txt", b"Synthetic", "text/plain")},
            ).status_code

        self.assertEqual([upload(self.headers) for _ in range(21)], [201] + [200] * 19 + [429])
        self.assertEqual(upload(self.headers_for(self.other_user)), 201)

    def test_counters_hold_no_readable_identity_and_expire(self):
        self.login("private.person@nexus.test")
        keys = " ".join(self.db.scalars(select(RateLimitCounter.key)))
        self.assertNotIn("private", keys)
        self.assertNotIn("testclient", keys)
        for counter in self.db.scalars(select(RateLimitCounter)):
            counter.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()
        rate_limits.enforce(self.db, rate_limits.UPLOADS, "new")
        self.assertEqual(self.db.scalar(select(func.count()).select_from(RateLimitCounter)), 1)


class ClientAddressTests(unittest.TestCase):
    def address(self, client="198.51.100.7", trusted="", headers=None) -> str:
        raw = [(name.lower().encode(), value.encode()) for name, value in (headers or {}).items()]
        request = Request({"type": "http", "headers": raw, "client": (client, 1)})
        with patch.dict(os.environ, {"CLIENT_IP_HEADER": trusted}):
            return rate_limits.client_address(request)

    def test_only_the_configured_header_is_trusted(self):
        forged = {"X-Forwarded-For": "203.0.113.9", "CF-Connecting-IP": "203.0.113.9"}
        self.assertEqual(self.address(headers=forged), "198.51.100.7")
        self.assertEqual(self.address(trusted="CF-Connecting-IP", headers=forged), "203.0.113.9")
        self.assertEqual(self.address(trusted="CF-Connecting-IP"), "198.51.100.7")
        self.assertEqual(self.address(trusted="CF-Connecting-IP", headers={"CF-Connecting-IP": "junk"}), "unknown")

    def test_ipv6_addresses_are_limited_by_network(self):
        self.assertEqual(self.address("2001:db8::1"), self.address("2001:db8::ffff"))
        self.assertNotEqual(self.address("2001:db8::1"), self.address("2001:db8:0:1::1"))
        self.assertEqual(self.address("::ffff:198.51.100.7"), "198.51.100.7")


if __name__ == "__main__":
    unittest.main()
