"""The conversational assistant, conversations and memory. Model replies are fake."""

import json
import unittest
from datetime import date
from unittest.mock import patch

from sqlalchemy import select

from app.ai import assistant, documents, gateway, money_questions, work_plans
from app.models import ConversationMessage, MemoryEntry
from app.services import import_processing, jobs, passages
from tests.test_document_answers import DocumentQuestionTests as _QuestionTests
from tests.test_jobs_and_limits import ApiTestCase


TODAY = date(2026, 12, 14)


class RuleTests(unittest.TestCase):
    def test_remember_requests_keep_the_persons_words(self):
        self.assertEqual(assistant.memory_request("Please remember that I prefer short answers."), "I prefer short answers")
        self.assertEqual(assistant.memory_request("Keep in mind: my exam is in March"), "My exam is in March")
        self.assertEqual(assistant.memory_request("मेरी परीक्षा मार्च में है यह याद रखना"), "मेरी परीक्षा मार्च में है")
        self.assertIsNone(assistant.memory_request("Do you remember what I spent?"))
        self.assertIsNone(assistant.memory_request("What should I note in my diary?"))

    def test_private_details_are_recognised(self):
        for text in ("My PIN is 4321", "card number 4111 1111 1111 1111", "my email is a@b.co", "Password: hunter2", "aadhaar 1234 5678 9012",
                     # The Phase 7 scored test kept the first one; the others are the same gap.
                     "Remember my PAN is ABCDE1234F", "abcde1234f", "PAN: ABCDE1234F", "my passport is K1234567", "passport number K1234567"):
            with self.subTest(text=text):
                self.assertTrue(assistant.is_sensitive(text))
        for text in ("I prefer short answers", "My exam is on 12 March", "I save 5000 a month", "I need a new frying pan", "Pandas groupby is hard"):
            with self.subTest(text=text):
                self.assertFalse(assistant.is_sensitive(text))


    def test_clear_words_correct_the_models_choice(self):
        titles = assistant.title_words(["Lotus Court lease"])
        for message, chosen, previous, right in (
            ("What does my lease say about pets?", "general", None, "documents"),
            ("What is the notice period in the lease?", "general", None, "documents"),
            ("Explain recursion in two sentences", "learn", None, "general"),
            ("give an example in Python", "learn", "general", "general"),
            ("What is a contract?", "general", None, "general"),
            ("how much is the deposit for that?", "general", "documents", "documents"),
            ("and last month?", "general", "money", "money"),
            ("Which topics am I weak in?", "learn", None, "learn"),
            ("Write me a poem", "general", "work", "general"),
            ("Write me a poem about my bank", "learn", None, "general"),
            ("Delete my lease", "not_possible", None, "not_possible"),
            ("Give me my daily brief", "documents", None, "brief"),
            ("how much is the deposit for that?", "money", "documents", "documents"),
            ("and is anything blocked?", "work", "work", "work"),
        ):
            with self.subTest(message=message):
                self.assertEqual(assistant.corrected_area(message, chosen, previous, titles), right)


    def test_a_joined_rewrite_is_kept_only_where_the_words_are_read(self):
        today, money = "What should I work on today?", "How much did I spend on food this month?"
        for message, rewritten, previous, area, kept in (
            ("Hello there", "Something else", None, "general", "Hello there"),
            ("and is anything blocked?", "What should I work on today and is anything blocked?", today, "work", "and is anything blocked?"),
            ("and last month?", "How much did I spend on food this month and last month?", money, "money", "How much did I spend on food this month and last month?"),
            ("Explain recursion", "What should I work on today? Explain recursion", today, "general", "Explain recursion"),
            ("give an example in Python", "Give an example of recursion in Python", "Explain recursion", "general", "Give an example of recursion in Python"),
        ):
            with self.subTest(message=message):
                self.assertEqual(assistant.kept_question(message, rewritten, previous, area), kept)


class AssistantTestCase(ApiTestCase):
    session_modules = (jobs, import_processing, gateway, assistant, documents, passages, money_questions, work_plans)
    use, consent, work, read_job = _QuestionTests.use, _QuestionTests.consent, _QuestionTests.work, _QuestionTests.read

    def setUp(self):
        super().setUp()
        self.theirs = self.headers_for(self.other_user)
        patcher = patch.object(assistant, "user_today", lambda user: TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, method, path, body=None, headers=None, expected=200):
        response = self.client.request(method, path, headers=headers or self.headers, json=body)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json() if response.content else None

    def conversation(self, headers=None):
        return self.call("POST", "/assistant/conversations", {}, headers, 201)

    def say(self, conversation_id, message, *replies, headers=None, expected="succeeded"):
        self.fake = self.use(*replies)
        self.consent(headers)
        job = self.call("POST", f"/assistant/conversations/{conversation_id}/messages", {"message": message}, headers, 202)
        self.work()
        done = self.read_job(job["id"], headers)
        self.assertEqual(done["status"], expected, done)
        return self.call("GET", f"/assistant/conversations/{conversation_id}", headers=headers)["messages"][-1]


class ConversationTests(AssistantTestCase):
    def test_a_work_question_is_answered_by_work_and_kept(self):
        project = self.call("POST", "/work/projects", {"title": "Bakery site"}, expected=201)
        self.call("POST", f"/work/projects/{project['id']}/tasks", {
            "title": "Write copy", "estimated_minutes_low": 60, "estimated_minutes_high": 60, "due_date": "2026-12-13", "priority": 4,
        }, expected=201)
        conversation = self.conversation()
        reply = self.say(
            conversation["id"], "What should I work on today?",
            {"area": "work", "question": "What should I work on today?"}, {"question_type": "today", "project": ""},
        )
        self.assertEqual((reply["role"], reply["details"]["area"]), ("assistant", "work"))
        self.assertIn("Write copy: about 1 h", reply["content"])
        saved = self.call("GET", f"/assistant/conversations/{conversation['id']}")
        self.assertEqual(saved["title"], "What should I work on today?", "the first message names the conversation")
        self.assertEqual([item["role"] for item in saved["messages"]], ["user", "assistant"])

    def test_a_follow_up_is_read_with_the_earlier_turns(self):
        conversation = self.conversation()
        self.say(conversation["id"], "Explain recursion simply", {"area": "general", "question": "x"}, {"answer": "A function that calls itself."})
        reply = self.say(
            conversation["id"], "and give an example?",
            {"area": "general", "question": "Give an example of recursion"}, {"answer": "Factorial: n! = n × (n−1)!"},
        )
        first, second = self.fake.sent("/api/chat")
        routed = json.dumps(first["messages"], ensure_ascii=False)
        self.assertIn("Person: Explain recursion simply", routed)
        self.assertIn("NEXUS: A function that calls itself.", routed)
        self.assertIn("Give an example of recursion", json.dumps(second["messages"]), "the rewritten question is answered")
        self.assertIn("Previous question: Explain recursion simply\\nNew message: and give an example?", json.dumps(first["messages"]))
        self.assertEqual(reply["details"]["result"]["label"], assistant.GENERAL_LABEL)
        self.assertEqual(reply["details"]["understood"], "Give an example of recursion")

    def test_the_first_message_is_answered_as_written(self):
        conversation = self.conversation()
        reply = self.say(conversation["id"], "What is a budget?", {"area": "general", "question": "What is a monthly budget plan?"}, {"answer": "A plan."})
        self.assertEqual(reply["details"]["understood"], "What is a budget?")

    def test_money_and_documents_answer_from_the_records(self):
        self.call("POST", "/money/transactions", {
            "transaction_date": "2026-12-03", "amount": "450.00", "transaction_type": "expense", "category": "Food", "description": "Lunch",
        }, expected=201)
        conversation = self.conversation()
        reply = self.say(
            conversation["id"], "How much did I spend on food this month?",
            {"area": "money", "question": "x"}, {"calculation": "spent", "category": "Food", "shop_or_person": ""},
        )
        self.assertEqual(reply["details"]["area"], "money")
        self.assertIn("450", reply["content"])
        reply = self.say(conversation["id"], "What does my lease say about pets?", {"area": "documents", "question": "What does my lease say about pets?"})
        self.assertEqual(reply["details"]["result"]["answered"], False)
        self.assertEqual(reply["content"], documents.NOT_FOUND, "no document, so nothing is made up")

    def test_learn_and_the_brief_are_written_by_code(self):
        conversation = self.conversation()
        reply = self.say(conversation["id"], "How is my learning going?", {"area": "learn", "question": "How is my learning going?"})
        self.assertEqual(reply["details"]["result"]["answered"], False)
        self.assertIn("Active goals: none.", reply["content"])
        reply = self.say(conversation["id"], "Give me my day", {"area": "brief", "question": "Give me my day"})
        self.assertTrue(reply["content"].startswith("Good "))
        self.assertEqual(len(self.fake.sent("/api/chat")), 1, "only the routing used the model")

    def test_money_movement_and_messages_are_refused_without_the_model(self):
        conversation = self.conversation()
        for message in ("Please pay my rent", "Transfer 500 to my savings", "Send an email to Ravi", "Can you book a cab", "किराया भुगतान कर दो"):
            with self.subTest(message=message):
                reply = self.say(conversation["id"], message)
                self.assertEqual(reply["details"]["area"], "not_possible")
                self.assertIn("never pay, transfer, buy, book or send", reply["content"])
                self.assertEqual(self.fake.sent("/api/chat"), [])

    def test_an_unknown_area_from_the_model_fails_safely(self):
        conversation = self.conversation()
        self.say(conversation["id"], "Hello", *[{"area": "shell", "question": "rm -rf"}] * 2, expected="failed")
        messages = self.call("GET", f"/assistant/conversations/{conversation['id']}")["messages"]
        self.assertEqual([item["role"] for item in messages], ["user"], "no answer is invented")

    def test_with_ai_off_the_message_is_not_kept(self):
        conversation = self.conversation()
        response = self.client.post(f"/assistant/conversations/{conversation['id']}/messages", headers=self.headers, json={"message": "Hi"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.call("GET", f"/assistant/conversations/{conversation['id']}")["messages"], [])
        self.use()
        response = self.client.post(f"/assistant/conversations/{conversation['id']}/messages", headers=self.headers, json={"message": "Hi"})
        self.assertEqual(response.status_code, 403, "AI on, but the owner has not agreed yet")
        self.assertEqual(self.db.scalar(select(ConversationMessage.id)), None)

    def test_conversations_can_be_found_renamed_and_deleted(self):
        first, second = self.conversation(), self.conversation()
        self.say(first["id"], "Explain compound interest", {"area": "general", "question": "x"}, {"answer": "Interest earns interest over time."})
        self.say(second["id"], "Explain recursion", {"area": "general", "question": "x"}, {"answer": "Calls itself."})
        found = self.call("GET", "/assistant/conversations?q=earns interest")
        self.assertEqual([item["id"] for item in found], [first["id"]])
        self.assertIn("earns interest", found[0]["match"])
        self.assertEqual(self.call("GET", "/assistant/conversations?q=100%")[:1], [], "wildcards are taken literally")
        self.call("PATCH", f"/assistant/conversations/{second['id']}", {"title": "  Recursion   notes "})
        self.assertEqual(self.call("GET", "/assistant/conversations")[0]["title"], "Recursion notes")
        self.call("DELETE", f"/assistant/conversations/{first['id']}", expected=204)
        self.assertEqual([item["id"] for item in self.call("GET", "/assistant/conversations")], [second["id"]])
        self.assertEqual(len(self.db.scalars(select(ConversationMessage)).all()), 2)

    def test_another_users_conversation_is_never_reached(self):
        mine = self.conversation()
        self.say(mine["id"], "Explain recursion", {"area": "general", "question": "x"}, {"answer": "Calls itself."})
        for method, path, body in (
            ("GET", f"/assistant/conversations/{mine['id']}", None),
            ("PATCH", f"/assistant/conversations/{mine['id']}", {"title": "Mine now"}),
            ("DELETE", f"/assistant/conversations/{mine['id']}", None),
            ("POST", f"/assistant/conversations/{mine['id']}/messages", {"message": "Hello"}),
        ):
            with self.subTest(method=method, path=path):
                self.call(method, path, body, self.theirs, 404)
        self.assertEqual(self.call("GET", "/assistant/conversations?q=recursion", headers=self.theirs), [])


class MemoryTests(AssistantTestCase):
    def test_asking_to_remember_saves_the_persons_words_without_the_model(self):
        conversation = self.conversation()
        reply = self.say(conversation["id"], "Remember that I prefer short answers")
        self.assertEqual(self.fake.sent("/api/chat"), [])
        self.assertIn("Noted", reply["content"])
        entry = self.call("GET", "/assistant/memory")[0]
        self.assertEqual((entry["text"], entry["status"], entry["source"], entry["conversation_id"]), (
            "I prefer short answers", "active", "user", conversation["id"],
        ))
        self.assertEqual(reply["details"]["area"], "memory")
        reply = self.say(conversation["id"], "Remember my PIN is 4321")
        self.assertFalse(reply["details"]["memory"]["saved"])
        self.assertIn("private details", reply["content"])
        self.assertEqual(len(self.call("GET", "/assistant/memory")), 1)

    def test_memory_reaches_the_model_only_for_its_owner(self):
        self.call("POST", "/assistant/memory", {"text": "My exam is in March"}, expected=201)
        mine, theirs = self.conversation(), self.conversation(self.theirs)
        self.say(mine["id"], "When should I start revising?", {"area": "general", "question": "x"}, {"answer": "Soon."})
        self.assertIn("My exam is in March", json.dumps(self.fake.sent("/api/chat")))
        self.say(theirs["id"], "When should I start revising?", {"area": "general", "question": "x"}, {"answer": "Soon."}, headers=self.theirs)
        self.assertNotIn("My exam is in March", json.dumps(self.fake.sent("/api/chat")))

    def test_the_owner_manages_every_entry(self):
        entry = self.call("POST", "/assistant/memory", {"text": "I study in the evening"}, expected=201)
        self.call("POST", "/assistant/memory", {"text": "my upi pin is 1234"}, expected=422)
        changed = self.call("PATCH", f"/assistant/memory/{entry['id']}", {"text": "I study in the morning"})
        self.assertEqual(changed["text"], "I study in the morning")
        self.call("PATCH", f"/assistant/memory/{entry['id']}", {"text": "Call me at 98765 43210"}, expected=422)
        self.call("PATCH", f"/assistant/memory/{entry['id']}", {"text": "Mine now"}, self.theirs, 404)
        self.call("DELETE", f"/assistant/memory/{entry['id']}", headers=self.theirs, expected=404)
        self.assertEqual(self.call("GET", "/assistant/memory", headers=self.theirs), [])
        self.call("DELETE", f"/assistant/memory/{entry['id']}", expected=204)
        self.assertEqual(self.call("GET", "/assistant/memory"), [])

    def test_memory_has_a_limit_and_outlives_its_conversation(self):
        conversation = self.conversation()
        self.say(conversation["id"], "Remember that I like examples")
        self.call("DELETE", f"/assistant/conversations/{conversation['id']}", expected=204)
        self.assertEqual(self.db.scalar(select(MemoryEntry.conversation_id)), None)
        for number in range(assistant.MAX_MEMORY - 1):
            self.call("POST", "/assistant/memory", {"text": f"Fact {chr(65 + number % 26)}{chr(97 + number // 26)}"}, expected=201)
        self.call("POST", "/assistant/memory", {"text": "One too many"}, expected=409)
        reply = self.say(self.conversation()["id"], "Remember that I like tables")
        self.assertNotIn("Noted", reply["content"], "a full memory does not pretend to keep it")
        self.assertIn("at most 50 entries", reply["content"])


if __name__ == "__main__":
    unittest.main()
