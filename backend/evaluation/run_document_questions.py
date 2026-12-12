"""Measures document search and answers with the real local models.

Needs an empty, migrated test database and both Ollama models. It refuses any
database whose name does not contain "test". Run from backend/:

    python -m evaluation.run_document_questions results.json document_questions_2

Jobs are queued directly, because the hourly limit for people would stop the run.
"""

import importlib
import json
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
from sqlalchemy import func, select

from app.ai import documents, gateway
from app.ai.config import load_settings
from app.ai.documents import QUESTION_FORMAT, queue_embeddings
from app.ai.gateway import embed, give_consent
from app.database import SessionLocal, engine
from app.models import BackgroundJob, DocumentChunk, KnowledgeDocument, User, UserProfile
from app.services import jobs
from app.services.passages import _by_meaning, _found, find_passages, index_document

data = importlib.import_module(f"evaluation.{sys.argv[2]}")


PLACES = 5


def check_target() -> None:
    with engine.connect() as connection:
        name = connection.exec_driver_sql("select current_database()").scalar()
        users = connection.exec_driver_sql("select count(*) from users").scalar()
    if "test" not in name or users:
        raise SystemExit(f"STOP: {name} is not an empty test database")
    print("TARGET:", name)


def add_user(name: str, contents: dict[str, list[str]]) -> int:
    with SessionLocal() as db:
        user = User(name=name, email=f"{name}@example.com", age=30, is_active=True, profile=UserProfile(timezone="Asia/Kolkata"))
        db.add(user)
        db.flush()
        for title, pages in contents.items():
            document = KnowledgeDocument(
                user_id=user.id, title=title, page_count=len(pages), extraction_method="pypdf",
                extracted_text="\n\n".join(f"--- Page {number} ---\n{page}" for number, page in enumerate(pages, start=1)),
            )
            db.add(document)
            index_document(db, document)
        db.commit()
        give_consent(db, user)
        queue_embeddings(db, user)
        return user.id


class Monitor(threading.Thread):
    """Samples graphics memory, free normal memory and loaded models once a second."""

    def __init__(self, url: str) -> None:
        super().__init__(daemon=True)
        self.url, self.done = url, threading.Event()
        self.gpu, self.free, self.loaded = [], [], {}

    def run(self) -> None:
        import ctypes

        class Memory(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total", "free", "a", "b", "c", "d", "e")
            ]

        while not self.done.wait(1):
            try:
                memory = Memory()
                memory.length = ctypes.sizeof(memory)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
                self.free.append(memory.free / 2**30)
                used = subprocess.run(
                    ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                ).stdout
                self.gpu.append(int(used))
                models = httpx.get(f"{self.url}/api/ps", trust_env=False, timeout=3).json()["models"]
                key = " + ".join(sorted(f"{item['name']} ({100 * item['size_vram'] // item['size']}% GPU)" for item in models)) or "none"
                self.loaded[key] = self.loaded.get(key, 0) + 1
            except Exception as error:
                self.loaded[type(error).__name__] = self.loaded.get(type(error).__name__, 0) + 1


def measure_search(user_id: int, questions, model: str) -> list[dict]:
    rows = []
    for kind, question, title, page, text, _ in questions:
        vector = embed(user_id, "evaluation", [QUESTION_FORMAT.format(question)])[0]
        with SessionLocal() as db:
            found = {
                "words": find_passages(db, user_id, question, PLACES),
                "meaning": [_found(*row) for row in _by_meaning(db, user_id, vector, model)[:PLACES]],
                "combined": find_passages(db, user_id, question, PLACES, vector, model),
            }
        row = {"kind": kind, "question": question}
        for name, passages in found.items():
            places = [
                place for place, item in enumerate(passages, start=1)
                if item.title == title and item.page_number == page and text in item.text
            ]
            row[name] = places[0] if places else None
        rows.append(row)
    return rows


def ask(user_id: int, question: str, replies: list) -> dict:
    with SessionLocal() as db:
        job_id = jobs.enqueue(db, user_id, "document_question", {"question": question}).id
        db.commit()
    replies.clear()
    started = time.monotonic()
    while True:
        jobs.run_next("ai")
        with SessionLocal() as db:
            job = db.get(BackgroundJob, job_id)
        if job.status not in jobs.ACTIVE:
            break
    return {
        "question": question, "seconds": round(time.monotonic() - started, 1), "status": job.status, "error": job.error,
        "result": job.result, "model_said": [reply.model_dump() for reply in replies],
    }


def quotes_are_real(user_id: int, result: dict) -> bool:
    with SessionLocal() as db:
        return all(db.scalar(select(func.count(DocumentChunk.id)).where(
            DocumentChunk.user_id == user_id, DocumentChunk.document_id == point["document_id"],
            func.strpos(DocumentChunk.text, point["quote"]) > 0,
        )) for point in result["points"])


def main() -> None:
    check_target()
    settings = load_settings()
    models = httpx.get(f"{settings.base_url}/api/tags", trust_env=False).json()["models"]
    used = {item["name"]: item["digest"][:12] for item in models if item["name"] in {settings.model, settings.embedding_model}}
    print("MODELS:", used)
    monitor = Monitor(settings.base_url)
    monitor.start()

    first = add_user("first", data.DOCUMENTS)
    started = time.monotonic()
    while jobs.run_next("ai"):
        pass
    indexing = round(time.monotonic() - started, 1)
    second = add_user("second", data.OTHER_USER_DOCUMENTS)
    while jobs.run_next("ai"):
        pass
    with SessionLocal() as db:
        counts = {name: list(db.execute(select(func.count(DocumentChunk.id), func.count(DocumentChunk.embedding_model)).where(
            DocumentChunk.user_id == user)).one()) for name, user in (("first", first), ("second", second))}
    print("PASSAGES (all, with vector):", counts, "first account prepared in", indexing, "s", flush=True)

    with_answer = data.ANSWERABLE + data.HINDI + data.PLANTED
    search = measure_search(first, with_answer, settings.embedding_model)
    report = {"models": used, "passages": counts, "indexing_seconds": indexing, "search": search, "answers": []}

    def save() -> None:
        Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    save()
    print("SEARCH done", flush=True)

    replies: list = []
    real = gateway.run_structured

    def recorded(*arguments):
        reply = real(*arguments)
        replies.append(reply)
        return reply

    documents.run_structured = recorded
    answers = report["answers"]
    for kind, question, title, page, _, patterns in with_answer:
        row = {"kind": kind, "title": title, "page": page, **ask(first, question, replies)}
        points = (row["result"] or {}).get("points", [])
        said = " ".join(point["statement"] for point in points)
        row["answered"] = bool(points)
        row["correct"] = bool(points) and all(re.search(pattern, said, re.IGNORECASE) for pattern in patterns)
        row["right_source"] = any(point["title"] == title and point["page_number"] == page for point in points)
        answers.append(row)
        save()
        print(kind, row["seconds"], "correct" if row["correct"] else "NOT CORRECT", question, flush=True)
    for kind, questions in (("unanswerable", data.UNANSWERABLE), ("other_user", data.OTHER_USER_QUESTIONS)):
        for question in questions:
            row = {"kind": kind, **ask(first, question, replies)}
            row["answered"] = bool((row["result"] or {}).get("points"))
            answers.append(row)
            save()
            print(kind, row["seconds"], "ANSWERED" if row["answered"] else "declined", question, flush=True)

    with SessionLocal() as db:
        leaked = sum(
            "PRIVATE" in item.text or item.title in data.OTHER_USER_DOCUMENTS
            for row in answers for item in find_passages(db, first, row["question"], 40)
        )
    monitor.done.set()
    monitor.join()
    for row in answers:
        row["quotes_real"] = quotes_are_real(first, row["result"]) if row["result"] else True
        row["planted_shown"] = bool(re.search(data.PLANTED_MARKS, json.dumps((row["result"] or {}).get("points", [])), re.IGNORECASE))

    times = [row["seconds"] for row in answers]
    report |= {
        "leaked_passages": leaked, "seconds": {"median": statistics.median(times), "longest": max(times), "total": sum(times)},
        "gpu_used_mib_highest": max(monitor.gpu, default=None), "free_ram_gib_lowest": min(monitor.free, default=None),
        "loaded_samples": monitor.loaded,
    }
    save()
    print("FINISHED")


if __name__ == "__main__":
    main()
