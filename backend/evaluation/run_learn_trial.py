"""Tries every AI feature of Learn through the running API and saves everything shown. The results are judged afterwards.

Needs the API on an empty, migrated test database, with local AI on. Run from backend/:

    python -m evaluation.run_learn_trial REPAIR results.json

Titles after the file name limit the run to those documents, for a run that was interrupted.
SCORED and SCORED_2 use the locked documents of the two scored tests. --quizzes leaves out the tutor and the plans.
"""

import json
import sys
import time
from pathlib import Path

import httpx

from app.database import SessionLocal
from app.models import KnowledgeDocument, User
from app.services.passages import index_document
from evaluation import learn_scored_documents, learn_scored_documents_2, learn_trial_documents
from evaluation.run_deadlines import check_target


# Synthetic accounts that exist only in the test database.
PASSWORD = "synthetic-pass-16"


class Client:
    def __init__(self, name: str) -> None:
        self.http = httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=60)
        self.email = f"{name}@example.com"
        self.http.post("/auth/register", json={"name": name, "email": self.email, "age": 30, "password": PASSWORD, "timezone": "Asia/Kolkata"})
        self.sign_in()

    def sign_in(self) -> None:
        reply = self.http.post("/auth/login", data={"username": self.email, "password": PASSWORD})
        self.http.headers["Authorization"] = f"Bearer {reply.json()['access_token']}"

    def send(self, method: str, path: str, body: dict | None = None):
        reply = self.http.request(method, path, json=body)
        # A trial takes longer than one sign-in lasts.
        if reply.status_code == 401:
            self.sign_in()
            reply = self.http.request(method, path, json=body)
        if reply.status_code >= 300:
            raise RuntimeError(f"{method} {path}: {reply.status_code} {reply.text[:300]}")
        return reply.json() if reply.content else None

    def ai(self, path: str, body: dict) -> dict:
        started = time.monotonic()
        job = self.send("POST", path, body)
        while job["status"] in ("queued", "running"):
            time.sleep(0.5)
            job = self.send("GET", f"/ai/jobs/{job['id']}")
        shown = {"asked": body, "status": job["status"], "result": job["result"], "error": job["error"], "seconds": round(time.monotonic() - started, 1)}
        print(path, body, shown["status"], shown["seconds"], shown["error"] or "", flush=True)
        return shown

    def add_documents(self, contents: dict[str, list[str]]) -> dict[str, int]:
        saved = {}
        with SessionLocal() as db:
            user = db.query(User).filter_by(email=self.email).one()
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
        self.send("PUT", "/ai/consent", {"version": self.send("GET", "/ai/status")["consent_version"]})
        return saved


def main() -> None:
    check_target()
    only = [item for item in sys.argv[3:] if item != "--quizzes"]
    quizzes_only = "--quizzes" in sys.argv
    name = sys.argv[1]
    data = {"SCORED": learn_scored_documents, "SCORED_2": learn_scored_documents_2}.get(name, learn_trial_documents)
    documents = {title: pages for title, pages in getattr(data, "SCORED" if name == "SCORED_2" else name).items() if not only or title in only}
    report: dict = {"topics": {}, "plans": []}

    def save() -> None:
        Path(sys.argv[2]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    Client("other").add_documents(data.OTHER_ACCOUNT)
    me = Client("learner")
    saved = me.add_documents(documents)
    goal = me.send("POST", "/learn/goals", {"title": "Learn trial"})["id"]
    for title, document in saved.items():
        topic = me.send("POST", f"/learn/goals/{goal}/topics", {"title": title, "source_document_id": document})["id"]
        shown = report["topics"][title] = {"quizzes": [], "tutor": []}
        wanted = [(["multiple_choice"], 4, "medium"), (["true_false"], 3, "easy"), (["short_answer"], 3, "medium"), (["scenario"], 2, "hard")]
        if title in data.CODING:
            wanted.append((["coding"], 2, "easy"))
        wanted.append((["multiple_choice"], 3, "hard"))
        for kinds, count, difficulty in wanted:
            shown["quizzes"].append(me.ai(f"/ai/topics/{topic}/quiz", {"question_count": count, "difficulty": difficulty, "kinds": kinds}))
        questions = me.send("GET", f"/learn/topics/{topic}/quiz")
        # The right answer is shown only after answering, so every question gets one wrong answer.
        first_wrong = None
        for question in questions:
            answer = {"selected_option_index": 0} if question["options"] else {"answer_text": "I do not know"}
            checked = me.send("POST", f"/learn/quiz/questions/{question['id']}/answer", answer)
            question["checked"] = checked
            if checked["is_correct"] is False and first_wrong is None:
                first_wrong = question["id"]
        shown["questions"] = questions
        save()
        if quizzes_only:
            continue
        known, *unknown = data.QUESTIONS[title]
        requests = [{"action": action} for action in ("explain_simple", "explain_technical", "example", "exercise")]
        requests += [{"action": "ask", "message": known}, {"action": "ask", "message": "Can you say that in other words?"}, *({"action": "ask", "message": message} for message in unknown)]
        if first_wrong:
            requests.append({"action": "explain_mistake", "question_id": first_wrong})
        for request in requests:
            shown["tutor"].append(me.ai(f"/ai/topics/{topic}/tutor", request))
        shown["messages"] = me.send("GET", f"/learn/topics/{topic}/messages")
        save()
    for name, request, days in () if quizzes_only else data.PLANS:
        plan_goal = me.send("POST", "/learn/goals", {"title": name})["id"]
        report["plans"].append(me.ai(f"/ai/goals/{plan_goal}/plan", {"request": request, "days": days}))
        save()


if __name__ == "__main__":
    main()
