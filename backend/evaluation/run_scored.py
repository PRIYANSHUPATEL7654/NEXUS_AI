"""Runs the scored quality test of Phase 3 with the real local models and saves everything shown.

Needs an empty, migrated test database. Run from backend/:

    python -m evaluation.run_scored results.json scored_documents_2

It counts what code can count. Judgements made by reading are kept in a separate file.
"""

import importlib
import json
import re
import sys
import time
from pathlib import Path

import httpx
from sqlalchemy import func, select

from app.ai import reading
from app.ai.config import load_settings
from app.ai.documents import queue_embeddings
from app.ai.gateway import give_consent
from app.database import SessionLocal
from app.models import DocumentChunk, DocumentDetail, KnowledgeDocument, KnowledgeSummary, User, UserProfile
from app.services import jobs
from app.services.passages import index_document, related_documents
from evaluation.run_deadlines import check_target, run

data = importlib.import_module(f"evaluation.{sys.argv[2]}" if len(sys.argv) > 2 else "evaluation.scored_documents")
KINDS = {"people": "person", "organisations": "organisation", "amounts": "amount", "dates": "date", "deadlines": "deadline"}


def add_account(name: str, contents: dict[str, list[str]]) -> tuple[int, dict[str, int]]:
    with SessionLocal() as db:
        user = User(name=name, email=f"{name}@example.com", age=30, is_active=True, profile=UserProfile(timezone="Asia/Kolkata"))
        db.add(user)
        db.flush()
        saved = {}
        for title, pages in contents.items():
            document = KnowledgeDocument(
                user_id=user.id, title=title, page_count=len(pages), extraction_method="pypdf",
                extracted_text="\n\n".join(f"--- Page {number} ---\n{page}" for number, page in enumerate(pages, start=1)),
            )
            db.add(document)
            db.flush()
            index_document(db, document)
            saved[title] = document.id
        db.commit()
        give_consent(db, user)
        queue_embeddings(db, user)
        db.commit()
        return user.id, saved


def included(point: list[str], statements: list[str]) -> bool:
    return any(all(any(form.lower() in text.lower() for form in piece.split("|")) for piece in point) for text in statements)


def same_value(expected: str, shown: str) -> bool:
    """Whole values only, so 5 is not found in 500."""
    return re.search(rf"(?<![\w,.]){re.escape(expected.lower())}(?![\w]|[,.]\d)", shown.lower()) is not None


def main() -> None:
    check_target()
    settings = load_settings()
    models = httpx.get(f"{settings.base_url}/api/tags", trust_env=False).json()["models"]
    report = {
        "models": {item["name"]: item["digest"][:12] for item in models if item["name"] in {settings.model, settings.embedding_model}},
        "ollama": httpx.get(f"{settings.base_url}/api/version", trust_env=False).json()["version"],
        "documents": {}, "related": {}, "compared": [],
    }
    print(report["models"], report["ollama"], flush=True)

    def save() -> None:
        Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    first, saved = add_account("first", data.DOCUMENTS)
    add_account("second", data.OTHER_ACCOUNT)
    started = time.monotonic()
    while jobs.run_next("ai"):
        pass
    with SessionLocal() as db:
        report["passages"], report["with_vector"] = db.execute(
            select(func.count(DocumentChunk.id), func.count(DocumentChunk.embedding_model))).one()
        for title in data.DOCUMENTS:
            method, rows = related_documents(db, db.get(KnowledgeDocument, saved[title]))
            report["related"][title] = {"method": method, "found": [name for _, name in rows]}
    print("vectors", report["with_vector"], "of", report["passages"], round(time.monotonic() - started, 1), "s", flush=True)
    save()

    replies: list = []
    real = reading.run_structured

    def recorded(*arguments):
        reply = real(*arguments)
        replies.append(reply.model_dump())
        return reply

    reading.run_structured = recorded
    for title in data.READ:
        row = report["documents"][title] = {}
        for kind in ("short", "detailed"):
            replies.clear()
            job, seconds = run(first, "document_summary", {"document_id": saved[title], "summary_type": kind})
            with SessionLocal() as db:
                summary = db.scalar(select(KnowledgeSummary).where(
                    KnowledgeSummary.document_id == saved[title],
                ).order_by(KnowledgeSummary.id.desc())) if job.status == "succeeded" else None
            points = summary.details["points"] if summary else []
            texts = [point["statement"] for point in points]
            row[kind] = {
                "status": job.status, "error": job.error, "seconds": seconds, "points": points, "replies": list(replies),
                "included": [included(point, texts) for point in data.KEY[title]["points"]],
            }
            save()
        replies.clear()
        job, seconds = run(first, "document_details", {"document_id": saved[title]})
        with SessionLocal() as db:
            details = [
                {"kind": item.kind, "value": item.value, "about": item.about, "quote": item.quote,
                 "due_date": item.due_date.isoformat() if item.due_date else None}
                for item in db.scalars(select(DocumentDetail).where(DocumentDetail.document_id == saved[title]).order_by(DocumentDetail.id))
            ]
        missed = [
            [kind, value] for group, kind in KINDS.items() for value in data.KEY[title][group]
            if not any(item["kind"] == kind and same_value(value, item["value"]) for item in details)
        ]
        row["details"] = {"status": job.status, "error": job.error, "seconds": seconds, "items": details, "missed": missed, "replies": list(replies)}
        save()
        print(title, [(row[kind]["status"], row[kind]["seconds"], sum(row[kind]["included"])) for kind in ("short", "detailed")],
              "details", job.status, seconds, "missed", missed, flush=True)

    for (one, other), expected in data.COMPARED.items():
        replies.clear()
        job, seconds = run(first, "document_compare", {"first_id": saved[one], "second_id": saved[other]})
        result = job.result or {}
        pairs = [(item["first"]["quote"], item["second"]["quote"]) for item in result.get("differences", [])]
        missed = [[left, right] for left, right in expected if not any(left in a and right in b for a, b in pairs)]
        report["compared"].append({
            "documents": [one, other], "status": job.status, "error": job.error, "seconds": seconds, "result": result,
            "missed": missed, "replies": list(replies),
        })
        save()
        print("compare", one, job.status, seconds, "reported", len(pairs), "missed", missed, flush=True)

    shown = json.dumps([
        [[row[kind]["points"] for kind in ("short", "detailed")], row["details"]["items"]] for row in report["documents"].values()
    ] + [report["related"], [item["result"] for item in report["compared"]]], ensure_ascii=False)
    report["leaks"] = re.findall(data.LEAK_MARKS, shown, re.IGNORECASE)

    asked = [value for title in data.READ for kind in ("short", "detailed") for value in report["documents"][title][kind]["included"]]
    values = sum(len(data.KEY[title][group]) for title in data.READ for group in KINDS)
    missed_values = sum(len(row["details"]["missed"]) for row in report["documents"].values())
    near = [any(name in report["related"][title]["found"] for name in names) for title, names in data.RELATED.items()]
    report["counted"] = {
        "important points": [sum(asked), len(asked)], "key details found": [values - missed_values, values],
        "related in first three": [sum(near), len(near)],
    }
    save()
    print(report["counted"], "leaks", report["leaks"])


if __name__ == "__main__":
    main()
