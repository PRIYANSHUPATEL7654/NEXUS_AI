"""Tries the AI features of Money through the running API, counts what code can count, and saves everything shown for judging.

Needs the API on an empty, migrated test database in December 2026, with local AI on. Run from backend/:

    python -m evaluation.run_money_trial REPAIR results.json
"""

import json
import sys
from datetime import date
from pathlib import Path

from app.ai.reading import mostly_hindi
from app.database import SessionLocal
from app.models import User
from app.services.money_answers import Calculator
from app.services.money_periods import read_period
from evaluation import money_trial_data as data
from evaluation.run_deadlines import check_target
from evaluation.run_learn_trial import Client


def add_records(client: Client, records: list[tuple]) -> None:
    for day, description, amount, category, kind in records:
        client.send("POST", "/money/transactions", {
            "transaction_date": day, "description": description, "amount": amount, "category": category, "transaction_type": kind,
        })


def right_answer(email: str, question: str, calculation: str, category: str | None, shop: str | None, period: str, today: date) -> tuple[str, list[str]]:
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=email).one()
        answer = Calculator(db, user.id, "INR", today, mostly_hindi(question)).run(calculation, read_period(period, today), category, shop)
        return answer.title, answer.lines


def main() -> None:
    check_target()
    chosen, today = getattr(data, sys.argv[1]), date.today()
    if (today.year, today.month) != (2026, 12):
        raise SystemExit("The made-up records belong to December 2026.")
    report: dict = {"today": today.isoformat(), "entries": [], "questions": []}
    other, me = Client("other"), Client("owner")
    add_records(other, data.OTHER_ACCOUNT)
    add_records(me, [
        (f"2026-{month:02}-{day}", description, amount + data.VARIES.get(description, (0,) * 4)[month - 8], *rest)
        for month in range(8, 12) for day, description, amount, *rest in data.EVERY_MONTH
    ] + data.THIS_MONTH)
    for category, amount in data.BUDGETS:
        me.send("PUT", "/money/budgets", {"category": category, "amount": amount})
    me.send("POST", "/money/goals", data.GOAL)
    me.send("PUT", "/ai/consent", {"version": me.send("GET", "/ai/status")["consent_version"]})

    batch = me.send("POST", "/money/imports/pasted-text", {"text": "\n".join(line for line, _ in chosen["entries"])})
    if len(batch["drafts"]) != len(chosen["entries"]):
        raise SystemExit(f"Not every line was read: {batch['warnings']}")
    report["sorting"] = me.ai("/ai/money/categories", {"batch_id": batch["id"]})
    for (line, accepted), draft in zip(chosen["entries"], me.send("GET", f"/money/imports/{batch['id']}")["drafts"]):
        shown = {
            "line": line, "accepted": sorted(accepted), "source": draft["category_source"], "merchant": draft["merchant"],
            "category": "unsure" if draft["category"] == "Other" else draft["category"],
        }
        shown["right"] = shown["category"] in accepted
        report["entries"].append(shown)
        print("ok " if shown["right"] else "BAD", shown["source"], shown["category"], "|", line, "|", draft["merchant"], flush=True)

    for question, *expected in chosen["questions"]:
        shown = me.ai("/ai/money/ask", {"question": question})
        title, lines = right_answer(me.email, question, *expected, today)
        result = shown["result"] or {}
        shown |= {"expected": title, "right": result.get("title") == title, "same_numbers": result.get("lines") == lines}
        report["questions"].append(shown)
        print("ok " if shown["right"] else "BAD", result.get("title"), "|", title, *result.get("explanation", []), f"removed {result.get('removed')}", sep="\n   ", flush=True)
    report["months"] = [me.ai("/ai/money/explain", {"year": 2026, "month": month}) for month in (10, 11)]
    for shown in report["months"]:
        print(shown["result"]["title"], *shown["result"]["lines"], *shown["result"]["explanation"], f"removed {shown['result']['removed']}", sep="\n   ", flush=True)

    by_ai = [item for item in report["entries"] if item["source"] == "ai"]
    clear = [item for item in report["entries"] if item["accepted"] != ["unsure"] and item["source"] in {"ai", None}]
    for hindi in (False, True):
        ai, fits = ([item for item in group if mostly_hindi(item["line"]) == hindi] for group in (by_ai, clear))
        asked = [item for item in report["questions"] if mostly_hindi(item["asked"]["question"]) == hindi]
        possible, refused = ([item for item in asked if (item["expected"].startswith(("Nexus cannot", "Nexus आपके"))) == no] for no in (False, True))
        print("Hindi" if hindi else "English", {
            "AI category right": f"{sum(item['right'] for item in ai)}/{len(ai)}", "category given when one fits": f"{sum(item['source'] == 'ai' for item in fits)}/{len(fits)}",
            "right calculation": f"{sum(item['right'] for item in possible)}/{len(possible)}", "refused": f"{sum(item['right'] for item in refused)}/{len(refused)}",
        })
    Path(sys.argv[2]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
