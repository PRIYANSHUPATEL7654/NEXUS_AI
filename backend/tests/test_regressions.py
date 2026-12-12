"""Regression tests for defects found in the Phase 0 audit."""

import asyncio
import io
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.datastructures import Headers

from app.import_schemas import ImportJobCreate
from app.learn_schemas import LearningGoalUpdate, LearningTopicUpdate
from app.main import app
from app.models import (
    BackgroundJob, ImportJob, KnowledgeDocument, LearningGoal, LearningTopic, MoneyImportBatch,
    MoneyTransaction, MoneyTransactionDraft, User, WorkProject, WorkTask,
)
from app.money_schemas import (
    MoneyBatchApprove, MoneyDraftUpdate, MoneyFileImportCreate,
    PastedTransactionImportCreate,
)
from app.routers.files import upload_file
from app.routers.imports import create_import_job, retry_import_job
from app.routers.learn import list_goals
from app.routers.money import approve_batch, cancel_batch, import_money_file, import_pasted_text
from app.routers.users import delete_user
from app.routers.work import work_dashboard
from app.services.import_processing import fail_interrupted_imports, queue_import
from app.services.intelligence import daily_brief, infer_intent, run_tool
from app.services.money_file_parser import parse_money_file
from app.services.notifications import sync_notifications
from app.services.transaction_parser import parse_transaction_text
from app.work_schemas import WorkProjectUpdate, WorkTaskDraftUpdate, WorkTaskUpdate
from tests.database_case import DatabaseTestCase


CSV_STATEMENT = b"Date,Description,Amount\n01/12/2026,Groceries,-450.00\n02/12/2026,Monthly salary,50000.00\n"


def parse_content(content: str, extension: str = ".csv"):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / f"statement{extension}"
        path.write_text(content, encoding="utf-8")
        return parse_money_file(path, extension)


class MoneyParsingRegressions(unittest.TestCase):
    def types(self, content: str) -> list[str]:
        return [item.transaction_type for item in parse_content(content).transactions]

    def test_signed_amounts_treat_negative_as_expense(self):
        result = parse_content(CSV_STATEMENT.decode())
        self.assertEqual([item.transaction_type for item in result.transactions], ["expense", "income"])
        self.assertEqual([item.amount for item in result.transactions], [Decimal("450.00"), Decimal("50000.00")])

    def test_unsigned_amounts_default_to_expense_except_for_income_wording(self):
        self.assertEqual(
            self.types("Date,Description,Amount\n01/12/2026,Groceries,450\n02/12/2026,Salary credited,50000\n"),
            ["expense", "income"],
        )

    def test_explicit_type_wins_over_sign(self):
        self.assertEqual(
            self.types("Date,Description,Amount,Type\n01/12/2026,Refund,-20,income\n02/12/2026,Taxi,30,DR\n03/12/2026,Bonus,40,Credit\n"),
            ["income", "expense", "income"],
        )

    def test_debit_and_credit_columns_are_unchanged(self):
        self.assertEqual(
            self.types("Date,Description,Debit,Credit\n01/12/2026,Rent,900,\n02/12/2026,Salary,,50000\n"),
            ["expense", "income"],
        )

    def test_categories_match_words_not_fragments(self):
        expected = {
            "Paid 120 for cola": "Other",
            "Paid 80 for an abbess portrait": "Other",
            "Paid 120 for an ola ride": "Transport",
            "Paid 300 for groceries": "Food",
            "Paid 900 for electricity bills": "Bills",
            "UPI-SWIGGY8023 450": "Food",
            "AMAZONPAY purchase 999": "Shopping",
        }
        for text, category in expected.items():
            with self.subTest(text=text):
                self.assertEqual(parse_transaction_text(text, date(2026, 12, 12)).transactions[0].category, category)

    def test_text_files_are_supported(self):
        result = parse_content("01/12/2026 paid INR 450 for groceries\n", ".txt")
        self.assertEqual(result.transactions[0].amount, Decimal("450.00"))

    def test_page_markers_are_not_transactions(self):
        result = parse_transaction_text("--- Page 1 ---\n01/12/2026 paid INR 450 for groceries", date(2026, 12, 12))
        self.assertEqual(len(result.transactions), 1)


class IntentRegressions(unittest.TestCase):
    def test_intents_use_whole_words_and_document_requests_search(self):
        expected = {
            "Summarize my network security PDF": "search",
            "Find my homework": "search",
            "What did I learn about money laundering law?": "search",
            "How much did I pay for food?": "money_summary",
            "Which tasks are at risk?": "pending_work",
            "Show my spending": "money_summary",
        }
        for message, intent in expected.items():
            with self.subTest(message=message):
                self.assertEqual(infer_intent(message), intent)


class NullUpdateRegressions(unittest.TestCase):
    def test_required_columns_reject_null(self):
        cases = [
            (WorkProjectUpdate, ["title", "status"]),
            (WorkTaskUpdate, ["title", "status", "priority", "complexity", "estimated_minutes_low", "estimated_minutes_high", "dependencies"]),
            (WorkTaskDraftUpdate, ["title", "priority", "complexity", "estimated_minutes_low", "estimated_minutes_high"]),
            (LearningGoalUpdate, ["title", "status", "priority"]),
            (LearningTopicUpdate, ["title", "status", "target_level"]),
            (MoneyDraftUpdate, ["transaction_date", "description", "amount", "transaction_type", "category"]),
        ]
        for schema, fields in cases:
            for field in fields:
                with self.subTest(schema=schema.__name__, field=field), self.assertRaises(ValidationError):
                    schema(**{field: None})

    def test_optional_columns_still_accept_null(self):
        WorkTaskUpdate(due_date=None, description=None, notes=None, actual_minutes=None)
        WorkProjectUpdate(due_date=None, client_name=None)
        LearningTopicUpdate(source_document_id=None)
        LearningGoalUpdate(target_date=None)


class HealthRegressions(unittest.TestCase):
    def test_readiness_route_exists(self):
        self.assertIn("/health/ready", app.openapi()["paths"])


class ImportRegressions(DatabaseTestCase):
    def upload(self, content: bytes, name: str = "statement.csv"):
        upload = UploadFile(io.BytesIO(content), filename=name, headers=Headers({"content-type": "text/csv"}))
        return asyncio.run(upload_file(upload, Response(), db=self.db, current_user=self.user))

    def start(self, file_id: int, module: str):
        before = self.queued()
        job = create_import_job(ImportJobCreate(file_id=file_id, target_module=module), db=self.db, current_user=self.user)
        return job, self.queued() - before

    def queued(self) -> int:
        return self.db.scalar(select(func.count(BackgroundJob.id)).where(BackgroundJob.status == "queued"))

    def import_statement(self, stored):
        job = self.add_job(stored, "money")
        batch = import_money_file(job.id, MoneyFileImportCreate(), db=self.db, current_user=self.user)
        return job, batch

    def test_uploading_the_same_file_again_returns_the_existing_record(self):
        first = self.upload(CSV_STATEMENT)
        second = self.upload(CSV_STATEMENT)
        self.assertEqual(first.id, second.id)
        self.assertEqual(len([path for path in self.upload_root.rglob("*") if path.is_file()]), 1)

    def test_uploading_again_restores_lost_file_content(self):
        first = self.upload(CSV_STATEMENT)
        for path in self.upload_root.rglob("*.csv"):
            path.unlink()
        second = self.upload(CSV_STATEMENT)
        self.assertEqual(first.id, second.id)
        self.assertTrue(Path(second.storage_path).is_file())

    def test_one_file_can_be_imported_into_two_modules(self):
        stored = self.upload(CSV_STATEMENT)
        money, _ = self.start(stored.id, "money")
        knowledge, _ = self.start(stored.id, "knowledge")
        self.assertNotEqual(money.id, knowledge.id)

    def test_cancelled_import_can_be_started_again(self):
        stored = self.add_file(self.user, content=CSV_STATEMENT)
        job, batch = self.import_statement(stored)
        cancel_batch(batch["id"], db=self.db, current_user=self.user)
        restarted, scheduled = self.start(stored.id, "money")
        self.assertEqual((restarted.id, restarted.status, scheduled), (job.id, "uploaded", 1))
        restarted.status = "awaiting_review"
        self.db.commit()
        again = import_money_file(job.id, MoneyFileImportCreate(), db=self.db, current_user=self.user)
        self.assertNotEqual(again["id"], batch["id"])
        self.assertEqual(len(again["drafts"]), 2)

    def test_unfinished_review_is_reopened_instead_of_rejected(self):
        stored = self.add_file(self.user, content=CSV_STATEMENT)
        job, batch = self.import_statement(stored)
        existing, scheduled = self.start(stored.id, "money")
        self.assertEqual((existing.id, scheduled), (job.id, 0))
        reopened = import_money_file(job.id, MoneyFileImportCreate(), db=self.db, current_user=self.user)
        self.assertEqual(reopened["id"], batch["id"])

    def test_failed_import_can_be_started_again(self):
        stored = self.add_file(self.user)
        job = self.add_job(stored, "work", status="failed")
        restarted, scheduled = self.start(stored.id, "work")
        self.assertEqual((restarted.id, restarted.status, scheduled), (job.id, "uploaded", 1))

    def test_approved_import_is_not_repeated(self):
        stored = self.add_file(self.user, content=CSV_STATEMENT)
        _, batch = self.import_statement(stored)
        approve_batch(batch["id"], MoneyBatchApprove(), db=self.db, current_user=self.user)
        with self.assertRaises(HTTPException) as context:
            self.start(stored.id, "money")
        self.assertEqual(context.exception.status_code, 409)

    def test_another_users_file_stays_hidden(self):
        stored = self.add_file(self.other_user)
        with self.assertRaises(HTTPException) as context:
            self.start(stored.id, "money")
        self.assertEqual(context.exception.status_code, 404)

    def test_interrupted_import_can_be_retried(self):
        job = self.add_job(self.add_file(self.user), "knowledge", status="extracting")
        retried = retry_import_job(job.id, db=self.db, current_user=self.user)
        self.assertEqual((retried.status, self.queued()), ("uploaded", 1))

    def test_running_import_cannot_be_retried(self):
        job = self.add_job(self.add_file(self.user), "knowledge", status="extracting")
        queue_import(self.db, job)
        with self.assertRaises(HTTPException):
            retry_import_job(job.id, db=self.db, current_user=self.user)

    def test_restart_marks_interrupted_imports_as_failed(self):
        running = self.add_job(self.add_file(self.user), "knowledge", status="extracting")
        waiting = self.add_job(self.add_file(self.user, "b.csv", b"other"), "money")
        self.assertEqual(fail_interrupted_imports(self.db), 1)
        self.db.expire_all()
        self.assertEqual((running.status, running.file.processing_status), ("failed", "failed"))
        self.assertEqual(waiting.status, "awaiting_review")


class ApprovalRegressions(DatabaseTestCase):
    def test_simultaneous_approvals_create_records_once(self):
        batch = import_pasted_text(
            PastedTransactionImportCreate(text="01/12/2026 paid INR 450 for groceries"),
            db=self.db, current_user=self.user,
        )
        barrier, outcomes = threading.Barrier(2), []

        def approve():
            with Session(self.engine, expire_on_commit=False) as db:
                user = db.get(User, self.user.id)
                barrier.wait()
                try:
                    approve_batch(batch["id"], MoneyBatchApprove(), db=db, current_user=user)
                    outcomes.append("approved")
                except HTTPException as error:
                    outcomes.append(error.status_code)

        # Hold the row so both requests are in flight before either can finish.
        with Session(self.engine) as blocker:
            blocker.scalar(select(MoneyImportBatch).where(MoneyImportBatch.id == batch["id"]).with_for_update())
            threads = [threading.Thread(target=approve) for _ in range(2)]
            for thread in threads:
                thread.start()
            threads[0].join(timeout=1)
            blocker.rollback()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(sorted(outcomes, key=str), [409, "approved"])
        self.assertEqual(self.db.scalar(select(func.count(MoneyTransaction.id))), 1)


class AccountRegressions(DatabaseTestCase):
    def test_account_deletion_removes_only_that_users_files(self):
        mine = Path(self.add_file(self.user).storage_path)
        theirs = Path(self.add_file(self.other_user).storage_path)
        delete_user(self.user.id, db=self.db, current_user=self.user)
        self.assertFalse(mine.exists())
        self.assertTrue(theirs.exists())


class IntelligenceRegressions(DatabaseTestCase):
    def add_tasks(self, user, count: int, due: date | None):
        project = WorkProject(user_id=user.id, title="Synthetic project")
        self.db.add(project)
        self.db.flush()
        self.db.add_all([WorkTask(
            user_id=user.id, project_id=project.id, title=f"Task {index}", due_date=due,
            estimated_minutes_low=10, estimated_minutes_high=20,
        ) for index in range(count)])
        self.db.commit()

    def test_document_search_is_not_crowded_out_by_other_modules(self):
        self.db.add_all([MoneyTransaction(
            user_id=self.user.id, transaction_date=date(2026, 12, 1), description=f"Atlas {index}",
            amount=Decimal("1.00"), transaction_type="expense", category="Other",
        ) for index in range(5)])
        self.db.add(KnowledgeDocument(user_id=self.user.id, title="Notes", extracted_text="About Atlas", extraction_method="test"))
        self.db.commit()
        result = run_tool(self.db, self.user, "search_user_documents", {"query": "Atlas", "limit": 2})
        self.assertEqual([item["title"] for item in result["results"]], ["Notes"])

    def test_search_treats_wildcards_as_text(self):
        self.db.add(KnowledgeDocument(user_id=self.user.id, title="Plain", extracted_text="nothing special", extraction_method="test"))
        self.db.commit()
        self.assertEqual(run_tool(self.db, self.user, "search_user_documents", {"query": "%%"})["total"], 0)

    def test_daily_brief_reports_full_counts(self):
        self.add_tasks(self.user, 23, date(2020, 1, 1))
        goal = LearningGoal(user_id=self.user.id, title="Goal")
        self.db.add(goal)
        self.db.flush()
        self.db.add_all([LearningTopic(user_id=self.user.id, goal_id=goal.id, title=f"Topic {index}") for index in range(7)])
        self.db.commit()
        sections = {item["title"]: item for item in daily_brief(self.db, self.user)["sections"]}
        self.assertEqual(sections["Work"]["value"], "23 pending task(s)")
        self.assertEqual(sections["Work"]["detail"], "23 overdue")
        self.assertEqual(sections["Learning"]["value"], "7 topic(s) need attention")

    def test_overdue_uses_the_users_own_date(self):
        # These zones are 26 hours apart, so the server date is wrong for at least one.
        for index, zone in enumerate(["Pacific/Kiritimati", "Etc/GMT+12"]):
            with self.subTest(zone=zone):
                user = self.add_user(f"zone{index}", zone)
                local_today = datetime.now(ZoneInfo(zone)).date()
                self.add_tasks(user, 1, local_today)
                self.add_tasks(user, 1, local_today - timedelta(days=1))
                self.assertEqual(work_dashboard(db=self.db, current_user=user)["overdue_tasks"], 1)
                self.assertEqual(sync_notifications(self.db, user), 1)
                batch = import_pasted_text(PastedTransactionImportCreate(text="paid INR 10 today"), db=self.db, current_user=user)
                self.assertEqual(batch["drafts"][0].transaction_date, local_today)

    def test_learning_goals_list_most_urgent_first(self):
        self.db.add_all([LearningGoal(user_id=self.user.id, title=f"P{value}", priority=value) for value in (1, 5, 3)])
        self.db.commit()
        goals = list_goals(goal_status=None, db=self.db, current_user=self.user)
        self.assertEqual([goal.priority for goal in goals], [5, 3, 1])


if __name__ == "__main__":
    unittest.main()
