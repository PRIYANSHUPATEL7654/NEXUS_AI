"""Counts which deadlines, dates and amounts the real local model misses.

Needs an empty, migrated test database and the answering model. Run from backend/:

    python -m evaluation.run_deadlines results.json REPAIR 2

The last number is how often each document is read, because results can vary.
"""

import json
import sys
import time
from pathlib import Path

from sqlalchemy import select

from app.ai import reading
from app.database import SessionLocal, engine
from app.models import BackgroundJob, DocumentDetail, KnowledgeDocument, KnowledgeSummary, User, UserProfile
from app.ai.gateway import give_consent
from app.services import jobs
from app.services.passages import index_document
from evaluation import deadline_documents


def check_target() -> None:
    with engine.connect() as connection:
        name = connection.exec_driver_sql("select current_database()").scalar()
        users = connection.exec_driver_sql("select count(*) from users").scalar()
    if "test" not in name or users:
        raise SystemExit(f"STOP: {name} is not an empty test database")
    print("TARGET:", name)


def save_documents(contents: dict) -> tuple[int, dict[str, int]]:
    with SessionLocal() as db:
        user = User(name="first", email="first@example.com", age=30, is_active=True, profile=UserProfile(timezone="Asia/Kolkata"))
        db.add(user)
        db.flush()
        saved = {}
        for title, item in contents.items():
            document = KnowledgeDocument(
                user_id=user.id, title=title, page_count=len(item["pages"]), extraction_method="pypdf",
                extracted_text="\n\n".join(f"--- Page {number} ---\n{page}" for number, page in enumerate(item["pages"], start=1)),
            )
            db.add(document)
            index_document(db, document)
            db.flush()
            saved[title] = document.id
        db.commit()
        give_consent(db, user)
        return user.id, saved


def run(user_id: int, kind: str, payload: dict) -> tuple[BackgroundJob, float]:
    with SessionLocal() as db:
        job_id = jobs.enqueue(db, user_id, kind, payload).id
        db.commit()
    started = time.monotonic()
    while True:
        jobs.run_next("ai")
        with SessionLocal() as db:
            job = db.get(BackgroundJob, job_id)
        if job.status not in jobs.ACTIVE:
            return job, round(time.monotonic() - started, 1)


def found_in(expected, texts: list[str]) -> list[str]:
    return [item for item in expected if any(reading.contains(item, text) for text in texts)]


def main() -> None:
    check_target()
    contents = getattr(deadline_documents, sys.argv[2])
    user_id, saved = save_documents(contents)
    replies: list = []
    real = reading.run_structured

    def recorded(*arguments):
        reply = real(*arguments)
        replies.append(reply.model_dump())
        return reply

    reading.run_structured = recorded
    rows, total = [], {}

    def count(name: str, got: int, possible: int) -> None:
        before = total.get(name, [0, 0])
        total[name] = [before[0] + got, before[1] + possible]

    for number in range(1, int(sys.argv[3]) + 1):
        for title, item in contents.items():
            replies.clear()
            job, seconds = run(user_id, "document_summary", {"document_id": saved[title], "summary_type": "short"})
            with SessionLocal() as db:
                summary = db.scalar(select(KnowledgeSummary).where(KnowledgeSummary.document_id == saved[title]).order_by(KnowledgeSummary.id.desc()))
            points = summary.details["points"] if summary and job.status == "succeeded" else []
            kept = found_in(item["deadlines"], [point["statement"] for point in points])
            count("deadlines in short summary", len(kept), len(item["deadlines"]))
            row = {
                "run": number, "title": title, "summary_seconds": seconds, "summary_status": job.status, "summary": points,
                "summary_missed": [value for value in item["deadlines"] if value not in kept], "summary_replies": list(replies),
            }

            replies.clear()
            job, seconds = run(user_id, "document_details", {"document_id": saved[title]})
            with SessionLocal() as db:
                details = [
                    {"kind": row.kind, "value": row.value, "about": row.about, "quote": row.quote, "due_date": row.due_date and row.due_date.isoformat()}
                    for row in db.scalars(select(DocumentDetail).where(DocumentDetail.document_id == saved[title]).order_by(DocumentDetail.id))
                ]
            values = {kind: [detail["value"] for detail in details if detail["kind"] == kind] for kind in ("amount", "date", "deadline")}
            deadlines = found_in(item["deadlines"], values["deadline"])
            right = [
                value for value in deadlines
                if any(reading.contains(value, detail["value"]) and detail["due_date"] == item["deadlines"][value] for detail in details if detail["kind"] == "deadline")
            ]
            amounts = found_in(item["amounts"], values["amount"])
            dates = found_in(item["other_dates"], values["date"] + values["deadline"])
            wrong = found_in(item["other_dates"], values["deadline"])
            count("deadlines in details", len(deadlines), len(item["deadlines"]))
            count("found deadlines with the right date", len(right), len(deadlines))
            count("amounts in details", len(amounts), len(item["amounts"]))
            count("other dates in details", len(dates), len(item["other_dates"]))
            count("other dates wrongly called deadlines", len(wrong), len(item["other_dates"]))
            row |= {
                "details_seconds": seconds, "details_status": job.status, "details": details, "details_replies": list(replies),
                "missed": {
                    "deadlines": [value for value in item["deadlines"] if value not in deadlines],
                    "amounts": [value for value in item["amounts"] if value not in amounts],
                    "dates": [value for value in item["other_dates"] if value not in dates],
                },
                "wrong_deadlines": wrong,
            }
            rows.append(row)
            Path(sys.argv[1]).write_text(json.dumps({"total": total, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
            print(number, title, "| summary", row["summary_seconds"], "s missed", row["summary_missed"], "| details", seconds, "s missed", row["missed"], "wrong", wrong, flush=True)
    for name, (got, possible) in total.items():
        print(f"{name}: {got} of {possible}")


if __name__ == "__main__":
    main()
