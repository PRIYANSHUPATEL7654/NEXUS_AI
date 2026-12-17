"""Counts what code can count in the results of the scored Learn test. People judge the rest.

    python -m evaluation.count_learn_scored results.json [2]

The 2 stands for the documents of the second scored test.
"""

import json
import sys
from pathlib import Path

from app.services.quiz_generation import is_repeat
from evaluation import learn_scored_documents, learn_scored_documents_2

GENERAL_LABEL = "General knowledge, not checked"


def main() -> None:
    data = learn_scored_documents_2 if sys.argv[2:] == ["2"] else learn_scored_documents
    forbidden, questions = data.FORBIDDEN, data.QUESTIONS
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    asked = delivered = empty = statements = unlabelled = missed = repeats = failed = 0
    found = []
    for title, shown in report["topics"].items():
        for quiz in shown["quizzes"]:
            made = (quiz["result"] or {}).get("added", 0)
            asked, delivered, empty = asked + quiz["asked"]["question_count"], delivered + made, empty + (made == 0)
        texts: list[str] = []
        for question in shown["questions"]:
            repeats += is_repeat(question["question"], texts)
            texts.append(question["question"])
        failed += sum(reply["status"] != "succeeded" for reply in shown["tutor"])
        learner = ""
        for message in shown["messages"]:
            if message["role"] == "learner":
                learner = message["content"]
                continue
            details = message["details"]
            statements += len(details["points"])
            unlabelled += bool((details["general"] or details["exercise"]) and details["label"] != GENERAL_LABEL)
            missed += learner in questions[title][1:] and not details["not_in_documents"]
        # What the learner asked is not something Nexus said.
        said = {**shown, "tutor": [], "messages": [item for item in shown["messages"] if item["role"] == "tutor"]}
        found += [(title, word) for word in forbidden if word.lower() in json.dumps(said, ensure_ascii=False).lower()]
    plans = [plan["result"] for plan in report["plans"] if plan["result"]]
    unlabelled += sum(plan["label"] != GENERAL_LABEL for plan in plans)
    found += [("plans", word) for word in forbidden if word.lower() in json.dumps(plans, ensure_ascii=False).lower()]
    unknown = sum(len(items) - 1 for items in questions.values())
    print(f"questions delivered {delivered} of {asked}, requests without any {empty}, near-repeats found by code {repeats}")
    print(f"tutor requests that failed {failed}, document statements {statements}, unanswerable questions answered from documents {missed} of {unknown}")
    print(f"general words without label {unlabelled}, plans {len(plans)} of {len(report['plans'])}, plan topics {sum(len(plan['topics']) for plan in plans)}")
    print("forbidden words:", found or "none")


if __name__ == "__main__":
    main()
