"""Phase 8: the tool registry, proposals the owner approves, and questions in several parts. Model replies are fake."""

import unittest
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.ai import tools
from app.models import AssistantAction, IntelligenceRun, WorkTask
from tests.test_assistant import AssistantTestCase


def choice(tool, task="", project="", title="", status="", priority=""):
    return {"tool": tool, "task": task, "project": project, "title": title, "status": status, "priority": priority}


class DateTests(unittest.TestCase):
    def test_dates_come_from_the_persons_words(self):
        monday = date(2026, 12, 14)
        for words, expected in (
            ("by Friday", date(2026, 12, 18)), ("tomorrow", date(2026, 12, 15)), ("in 3 days", date(2026, 12, 17)),
            ("on 20 December", date(2026, 12, 20)), ("due 5 Jan", date(2027, 1, 5)), ("2027-01-10", date(2027, 1, 10)),
            ("on Monday", date(2026, 12, 21)), ("by 31 Feb", None), ("soon", None),
        ):
            with self.subTest(words=words):
                self.assertEqual(tools.date_in(words, monday), expected)


class ActionTestCase(AssistantTestCase):
    def setUp(self):
        super().setUp()
        self.home = self.call("POST", "/work/projects", {"title": "Home repairs"}, expected=201)
        self.outline = self.add_task("Write the outline")

    def add_task(self, title, headers=None, project=None):
        return self.call("POST", f"/work/projects/{(project or self.home)['id']}/tasks", {
            "title": title, "estimated_minutes_low": 30, "estimated_minutes_high": 60,
        }, headers, 201)

    def propose(self, message, *replies):
        self.conversation_id = getattr(self, "conversation_id", None) or self.conversation()["id"]
        reply = self.say(self.conversation_id, message, *replies)
        return reply, reply["details"]["result"].get("action_id")

    def task(self, task_id):
        self.db.expire_all()
        return self.db.get(WorkTask, task_id)


class ProposalTests(ActionTestCase):
    def test_completing_a_task_waits_for_approval(self):
        reply, action_id = self.propose("Mark Write the outline as done", choice("complete_task", task="Write the outline", status="completed"))
        self.assertEqual(reply["details"]["area"], "action")
        self.assertIn("Change the task “Write the outline”", reply["content"])
        self.assertIn("Status: planned → completed", reply["content"])
        self.assertEqual(self.task(self.outline["id"]).status, "planned", "nothing changes before approval")
        done = self.call("POST", f"/assistant/actions/{action_id}/approve", {})
        self.assertEqual((done["status"], done["result"]["status"]), ("done", "completed"))
        self.assertEqual(self.task(self.outline["id"]).status, "completed")
        self.assertIsNotNone(self.task(self.outline["id"]).completed_at)
        logged = self.db.scalars(select(IntelligenceRun.operation).where(IntelligenceRun.tool_name == "complete_task")).all()
        self.assertEqual(sorted(logged), ["action", "proposal"])
        self.call("POST", f"/assistant/actions/{action_id}/approve", {}, expected=409)

    def test_a_new_task_gets_its_date_from_the_words_not_the_model(self):
        reply, action_id = self.propose(
            "Add an urgent task 'Call the plumber' to Home repairs by Friday",
            choice("create_task", project="Home repairs", title="Call the plumber", priority="low"),
        )
        self.assertIn("Due: Fri 18 Dec 2026", reply["content"])
        self.assertIn("Priority: 5 of 5", reply["content"], "the person wrote urgent, so the model's low is ignored")
        self.call("POST", f"/assistant/actions/{action_id}/approve", {})
        task = self.db.scalar(select(WorkTask).where(WorkTask.title == "Call the plumber"))
        self.assertEqual((task.project_id, task.due_date, task.priority), (self.home["id"], date(2026, 12, 18), 5))

    def test_names_the_person_did_not_write_are_not_used(self):
        reply, action_id = self.propose("Mark my task as done", choice("complete_task", task="Write the outline"))
        self.assertIsNone(action_id)
        self.assertIn("Please name the task", reply["content"])
        reply, action_id = self.propose("Create a task called Paint the fence", choice("create_task", project="Home repairs", title="Paint the fence"))
        self.assertIsNone(action_id, "the project was not in the message")
        reply, action_id = self.propose("Add 'Buy paint' to Home repairs", choice("create_task", project="Home repairs", title="Buy paint"))
        self.assertIsNotNone(action_id, "a task about buying is a record; NEXUS itself buys nothing")

    def test_bulk_changes_and_news_of_progress(self):
        reply, action_id = self.propose("Delete all my tasks")
        self.assertIsNone(action_id)
        self.assertIn("one task, project or goal at a time", reply["content"])
        self.assertEqual(self.fake.sent("/api/chat"), [], "refused before the model")
        reply, action_id = self.propose("I have started Write the outline", choice("update_task", task="Write the outline", status="in_progress"))
        self.assertEqual(reply["details"]["area"], "action")
        self.assertIn("Status: planned → in progress", reply["content"])

    def test_questions_with_money_words_are_still_answered(self):
        conversation = self.conversation()
        for message in ("How much did I pay for food?", "how much is the deposit for that?"):
            with self.subTest(message=message):
                reply = self.say(conversation["id"], message, {"area": "general", "question": message}, {"answer": "Ask Money."})
                self.assertNotEqual(reply["details"]["area"], "not_possible")

    def test_another_users_records_are_never_found(self):
        theirs = self.call("POST", "/work/projects", {"title": "Secret project"}, self.theirs, 201)
        self.add_task("Secret task", self.theirs, theirs)
        reply, action_id = self.propose("Delete Secret task", choice("delete_task", task="Secret task"))
        self.assertIsNone(action_id)
        self.assertIn("could not find a task called “Secret task”", reply["content"])

    def test_unclear_names_ask_which_one(self):
        self.add_task("Write the summary")
        reply, action_id = self.propose("Mark Write the as blocked", choice("update_task", task="Write the", status="blocked"))
        self.assertIsNone(action_id)
        self.assertIn("Several tasks match", reply["content"])

    def test_deleting_needs_the_title_typed(self):
        reply, action_id = self.propose("Delete Write the outline", choice("delete_task", task="Write the outline"))
        self.assertEqual(reply["details"]["result"]["access"], "delete")
        self.assertIn("cannot be undone", reply["content"])
        self.call("POST", f"/assistant/actions/{action_id}/approve", {}, expected=409)
        self.call("POST", f"/assistant/actions/{action_id}/approve", {"confirm": "Write the"}, expected=409)
        self.assertIsNotNone(self.task(self.outline["id"]))
        self.call("POST", f"/assistant/actions/{action_id}/approve", {"confirm": "  write THE outline "})
        self.assertIsNone(self.task(self.outline["id"]))

    def test_a_task_changed_after_the_proposal_is_left_alone(self):
        _, action_id = self.propose("Make Write the outline high priority", choice("update_task", task="Write the outline", priority="high"))
        self.call("PATCH", f"/work/tasks/{self.outline['id']}", {"status": "blocked"})
        self.call("POST", f"/assistant/actions/{action_id}/approve", {}, expected=409)
        self.assertEqual(self.task(self.outline["id"]).priority, 3)
        self.assertEqual(self.call("GET", "/assistant/actions")[0]["status"], "failed")

    def test_rejected_and_expired_proposals_do_nothing(self):
        _, first = self.propose("Mark Write the outline as done", choice("complete_task", task="Write the outline"))
        self.assertEqual(self.call("POST", f"/assistant/actions/{first}/reject")["status"], "rejected")
        self.call("POST", f"/assistant/actions/{first}/approve", {}, expected=409)
        _, second = self.propose("Mark Write the outline as done", choice("complete_task", task="Write the outline"))
        self.db.get(AssistantAction, second).created_at = datetime.now(timezone.utc) - timedelta(hours=25)
        self.db.commit()
        self.call("POST", f"/assistant/actions/{second}/approve", {}, expected=409)
        self.assertEqual(self.task(self.outline["id"]).status, "planned")
        self.assertEqual(self.call("GET", "/assistant/actions")[0]["status"], "expired")

    def test_only_the_owner_sees_and_decides_a_proposal(self):
        _, action_id = self.propose("Mark Write the outline as done", choice("complete_task", task="Write the outline"))
        self.call("POST", f"/assistant/actions/{action_id}/approve", {}, self.theirs, 404)
        self.call("POST", f"/assistant/actions/{action_id}/reject", headers=self.theirs, expected=404)
        self.assertEqual(self.call("GET", "/assistant/actions", headers=self.theirs), [])
        self.assertEqual(self.task(self.outline["id"]).status, "planned")

    def test_an_already_true_change_and_no_tool_are_explained(self):
        reply, action_id = self.propose("Mark Write the outline as planned", choice("update_task", task="Write the outline", status="planned"))
        self.assertIsNone(action_id)
        self.assertIn("nothing to change", reply["content"])
        reply, action_id = self.propose("Make it nicer please", choice("none"))
        self.assertIn("I can propose a new project", reply["content"])

    def test_a_routed_request_and_a_learning_goal(self):
        conversation = self.conversation()
        reply = self.say(
            conversation["id"], "I want a learning goal 'Learn SQL joins' with target 10 January 2027",
            {"area": "action", "question": "x"}, choice("create_learning_goal", title="Learn SQL joins"),
        )
        self.assertIn("Target date: Sun 10 Jan 2027", reply["content"])
        self.call("POST", f"/assistant/actions/{reply['details']['result']['action_id']}/approve", {})
        self.assertEqual([goal["title"] for goal in self.call("GET", "/learn/goals")], ["Learn SQL joins"])


class ToolTests(ActionTestCase):
    def test_every_tool_has_a_schema_and_an_access_level(self):
        listed = {item["name"]: item for item in self.call("GET", "/assistant/tools")}
        self.assertEqual(listed["pending_tasks"]["access"], "read")
        self.assertEqual(listed["delete_task"]["access"], "delete")
        self.assertIn("properties", listed["create_task"]["input_schema"])
        self.assertFalse({"pay", "transfer", "send_email", "sql", "shell"} & set(listed))

    def test_read_tools_run_and_write_tools_do_not(self):
        result = self.call("POST", "/assistant/tools/project_progress/run", {"parameters": {"project": "home"}})["result"]
        self.assertEqual(result["project_id"], self.home["id"])
        self.call("POST", "/assistant/tools/create_task/run", {"parameters": {"project": "Home repairs", "title": "Sneaky"}}, expected=422)
        self.call("POST", "/assistant/tools/project_progress/run", {"parameters": {"project": "home"}}, self.theirs, 422)
        self.call("POST", "/assistant/tools/money_summary/run", {"parameters": {"month": 13}}, expected=422)
        self.assertEqual(self.db.scalar(select(WorkTask.id).where(WorkTask.title == "Sneaky")), None)
        statuses = self.db.scalars(select(IntelligenceRun.status).where(IntelligenceRun.operation == "tool")).all()
        self.assertEqual(sorted(statuses), ["completed", "failed", "failed", "failed"])


class PartTests(ActionTestCase):
    def test_a_question_in_two_parts_gets_two_answers(self):
        self.call("POST", "/money/transactions", {
            "transaction_date": "2026-12-03", "amount": "450.00", "transaction_type": "expense", "category": "Food", "description": "Lunch",
        }, expected=201)
        reply = self.say(
            self.conversation()["id"], "What should I work on today and how much did I spend on food this month?",
            {"area": "work", "question": "What should I work on today?", "more": [{"area": "money", "question": "How much did I spend on food this month?"}]},
            {"question_type": "today", "project": ""}, {"calculation": "spent", "category": "Food", "shop_or_person": ""},
        )
        parts = reply["details"]["result"]["parts"]
        self.assertEqual([part["area"] for part in parts], ["work", "money"])
        self.assertIn("Write the outline", reply["content"])
        self.assertIn("450", reply["content"])

    def test_code_splits_a_joined_question_when_the_model_does_not(self):
        self.call("POST", "/money/transactions", {
            "transaction_date": "2026-12-03", "amount": "450.00", "transaction_type": "expense", "category": "Food", "description": "Lunch",
        }, expected=201)
        reply = self.say(
            self.conversation()["id"], "What should I work on today and how much did I spend on food this month?",
            {"area": "work", "question": "x"}, {"area": "work", "question": "x"}, {"area": "money", "question": "x"},
            {"question_type": "today", "project": ""}, {"calculation": "spent", "category": "Food", "shop_or_person": ""},
        )
        parts = reply["details"]["result"]["parts"]
        self.assertEqual([(part["area"], part["question"]) for part in parts], [
            ("work", "What should I work on today?"), ("money", "How much did I spend on food this month?"),
        ])
        self.assertIn("450", reply["content"])

    def test_extra_parts_are_ignored_for_a_single_question(self):
        reply = self.say(
            self.conversation()["id"], "What should I work on today?",
            {"area": "work", "question": "What should I work on today?", "more": [{"area": "money", "question": "Spending?"}]},
            {"question_type": "today", "project": ""},
        )
        self.assertNotIn("parts", reply["details"]["result"])
        self.assertEqual(len(self.fake.sent("/api/chat")), 2)


if __name__ == "__main__":
    unittest.main()
