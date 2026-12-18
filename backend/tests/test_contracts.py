import unittest

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.orm import configure_mappers

from app.main import app
from app.models import Notification


class ContractTests(unittest.TestCase):
    def test_models_openapi_and_migration_head(self):
        configure_mappers()
        self.assertEqual(app.version, "0.21.0")
        self.assertEqual(ScriptDirectory.from_config(Config("alembic.ini")).get_heads(), ["20261218_21"])
        self.assertEqual(
            {column.name for column in Notification.__table__.columns},
            {"id", "user_id", "kind", "module", "title", "message", "severity", "route", "is_read", "dedupe_key", "created_at", "read_at"},
        )

    def test_day_19_routes_are_in_openapi(self):
        paths = app.openapi()["paths"]
        expected = {
            "/profile/me", "/intelligence/search", "/notifications/sync",
            "/notifications", "/notifications/unread-count",
            "/notifications/{notification_id}/read", "/notifications/read-all",
            "/notifications/{notification_id}",
        }
        self.assertTrue(expected.issubset(paths))
        self.assertIn("patch", paths["/profile/me"])
        self.assertIn("get", paths["/intelligence/search"])

    def test_every_frontend_api_operation_matches_openapi(self):
        paths = app.openapi()["paths"]
        operations = {
            ("get", "/health"), ("post", "/auth/login"), ("post", "/auth/register"), ("get", "/auth/me"),
            ("get", "/intelligence/daily-brief"), ("get", "/intelligence/recommendations"),
            ("post", "/intelligence/ask"), ("get", "/intelligence/search"),
            ("get", "/profile/me"), ("patch", "/profile/me"), ("post", "/files/upload"),
            ("post", "/imports"), ("get", "/imports"), ("get", "/imports/{import_job_id}"),
            ("post", "/imports/{import_job_id}/retry"),
            ("get", "/knowledge/documents"), ("get", "/knowledge/documents/{document_id}"),
            ("get", "/knowledge/documents/{document_id}/text"), ("post", "/knowledge/documents/from-import/{import_job_id}"),
            ("delete", "/knowledge/documents/{document_id}"), ("get", "/knowledge/documents/{document_id}/summaries"),
            ("post", "/knowledge/documents/{document_id}/summaries"), ("get", "/knowledge/summaries/{summary_id}/pdf"),
            ("get", "/learn/goals"), ("post", "/learn/goals"), ("patch", "/learn/goals/{goal_id}"),
            ("delete", "/learn/goals/{goal_id}"), ("get", "/learn/topics"), ("post", "/learn/goals/{goal_id}/topics"),
            ("patch", "/learn/topics/{topic_id}"), ("get", "/learn/topics/{topic_id}/progress"),
            ("post", "/learn/topics/{topic_id}/progress"), ("get", "/learn/goals/{goal_id}/skill-gaps"),
            ("get", "/learn/quiz-ready-documents"), ("get", "/learn/topics/{topic_id}/quiz/readiness"),
            ("post", "/learn/topics/{topic_id}/quiz/generate"), ("get", "/learn/topics/{topic_id}/quiz"),
            ("post", "/learn/quiz/questions/{question_id}/answer"), ("get", "/learn/topics/{topic_id}/quiz/score"),
            ("get", "/money/transactions"), ("post", "/money/transactions"), ("delete", "/money/transactions/{transaction_id}"),
            ("post", "/money/imports/pasted-text"), ("post", "/money/imports/from-job/{import_job_id}"),
            ("get", "/money/imports"), ("get", "/money/imports/{batch_id}"),
            ("patch", "/money/imports/drafts/{draft_id}"), ("delete", "/money/imports/drafts/{draft_id}"),
            ("post", "/money/imports/{batch_id}/approve"), ("post", "/money/imports/{batch_id}/cancel"),
            ("get", "/money/analytics/summary"), ("get", "/money/transactions/export.csv"),
            ("get", "/work/dashboard"), ("get", "/work/projects"), ("post", "/work/projects"),
            ("patch", "/work/projects/{project_id}"), ("get", "/work/tasks"), ("post", "/work/projects/{project_id}/tasks"),
            ("patch", "/work/tasks/{task_id}"), ("delete", "/work/tasks/{task_id}"),
            ("get", "/work/projects/{project_id}/estimate"), ("get", "/work/imports"),
            ("get", "/work/imports/{plan_id}"), ("post", "/work/imports/from-job/{import_job_id}"),
            ("patch", "/work/imports/drafts/{draft_id}"), ("delete", "/work/imports/drafts/{draft_id}"),
            ("post", "/work/imports/{plan_id}/approve"), ("post", "/work/imports/{plan_id}/cancel"),
            ("post", "/notifications/sync"), ("get", "/notifications"), ("get", "/notifications/unread-count"),
            ("patch", "/notifications/{notification_id}/read"), ("post", "/notifications/read-all"),
            ("delete", "/notifications/{notification_id}"),
            ("get", "/ai/status"), ("put", "/ai/consent"), ("delete", "/ai/consent"), ("post", "/ai/check"),
            ("get", "/ai/jobs/{job_id}"), ("get", "/ai/usage"), ("post", "/ai/jobs/{job_id}/cancel"),
            ("get", "/ai/documents"), ("post", "/ai/documents/ask"), ("post", "/ai/documents/compare"),
            ("post", "/ai/documents/{document_id}/summary"), ("post", "/ai/documents/{document_id}/details"),
            ("patch", "/knowledge/documents/{document_id}"), ("get", "/knowledge/documents/{document_id}/parts"),
            ("get", "/knowledge/documents/{document_id}/related"), ("get", "/knowledge/documents/{document_id}/details"),
            ("get", "/knowledge/documents/{document_id}/compare/{other_id}"), ("patch", "/knowledge/details/{detail_id}"),
            ("get", "/knowledge/collections"), ("post", "/knowledge/collections"),
            ("delete", "/knowledge/collections/{collection_id}"),
            ("put", "/knowledge/collections/{collection_id}/documents/{document_id}"),
            ("delete", "/knowledge/collections/{collection_id}/documents/{document_id}"),
            ("get", "/knowledge/answers"), ("post", "/knowledge/answers"), ("delete", "/knowledge/answers/{answer_id}"),
            ("delete", "/knowledge/summaries/{summary_id}"),
            ("delete", "/learn/topics/{topic_id}"), ("delete", "/learn/quiz/questions/{question_id}"),
            ("patch", "/learn/quiz/attempts/{attempt_id}"), ("get", "/learn/goals/{goal_id}/results"),
            ("get", "/learn/topics/{topic_id}/messages"), ("delete", "/learn/topics/{topic_id}/messages"),
            ("get", "/learn/goals/{goal_id}/plan"), ("post", "/learn/goals/{goal_id}/plan"),
            ("delete", "/learn/goals/{goal_id}/plan"), ("post", "/learn/goals/{goal_id}/plan/preview"),
            ("get", "/learn/goals/{goal_id}/plan/change"), ("post", "/learn/goals/{goal_id}/plan/change"),
            ("patch", "/learn/sessions/{session_id}"),
            ("patch", "/money/transactions/{transaction_id}"), ("get", "/money/merchants"), ("delete", "/money/merchants/{merchant_id}"),
            ("get", "/money/budgets"), ("put", "/money/budgets"), ("delete", "/money/budgets/{budget_id}"),
            ("get", "/money/goals"), ("post", "/money/goals"), ("patch", "/money/goals/{goal_id}"), ("delete", "/money/goals/{goal_id}"),
            ("get", "/money/findings"), ("put", "/money/repeated"), ("post", "/money/transactions/categories"),
            ("post", "/ai/money/categories"), ("post", "/ai/money/ask"), ("post", "/ai/money/explain"),
            ("post", "/ai/topics/{topic_id}/quiz"), ("post", "/ai/topics/{topic_id}/tutor"), ("post", "/ai/goals/{goal_id}/plan"),
        }
        missing = sorted((method, path) for method, path in operations if path not in paths or method not in paths[path])
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()


class WordingTests(unittest.TestCase):
    def test_counts_dates_and_amounts_are_written_the_same_way_everywhere(self):
        from datetime import date
        from decimal import Decimal

        from app.services.wording import amount_text, day_text, plural
        self.assertEqual((plural(1, "task"), plural(3, "task"), plural(2, "entry", "entries")), ("1 task", "3 tasks", "2 entries"))
        self.assertEqual(day_text(date(2026, 12, 6)), "Sun 6 Dec 2026")
        self.assertEqual(amount_text("INR", Decimal("1234567.5")), "₹12,34,567.50")
        self.assertEqual(amount_text("INR", "-13249.5"), "−₹13,249.50")
        self.assertEqual(amount_text("INR", 300), "₹300.00")
        self.assertEqual(amount_text("USD", "1200"), "USD 1,200.00")


class SecurityHeaderTests(unittest.TestCase):
    def test_api_answers_carry_security_headers_and_are_not_cached(self):
        from fastapi.testclient import TestClient
        client = TestClient(app)
        response = client.get("/health")
        for name, value in (
            ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"), ("Cache-Control", "no-store"),
        ):
            self.assertEqual(response.headers.get(name), value, name)
        docs = client.get("/docs")
        self.assertNotIn("content-security-policy", {key.lower() for key in docs.headers}, "the docs page loads its own scripts")
        big = client.post("/auth/login", content=b"x" * (3 * 1024 * 1024), headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual((big.status_code, big.headers.get("X-Frame-Options")), (413, "DENY"))
        refused = client.get("/auth/me")
        self.assertEqual((refused.status_code, refused.headers.get("Cache-Control")), (401, "no-store"))
