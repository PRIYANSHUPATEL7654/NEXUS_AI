"""Phase 9: MCP keys, what an outside app may do with them, and the calendar file. No model is involved."""

import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import select

from app.models import AssistantAction, IntelligenceRun, McpKey, WorkTask
from app.services import calendar_file, mcp_keys
from app.services.rate_limits import HOUR, RateLimit
from tests.test_jobs_and_limits import ApiTestCase


class CalendarTextTests(unittest.TestCase):
    def test_text_is_escaped_and_long_lines_are_folded_without_splitting_characters(self):
        self.assertEqual(calendar_file.escape("a,b;c\\d\ne"), "a\\,b\\;c\\\\d\\ne")
        line = "SUMMARY:" + "पाठ" * 40
        folded = calendar_file.fold(line)
        pieces = folded.split("\r\n")
        self.assertTrue(all(len(piece.encode()) <= 75 for piece in pieces))
        self.assertEqual("".join(piece[1:] if index else piece for index, piece in enumerate(pieces)), line)


class McpTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.theirs = self.headers_for(self.other_user)
        self.home = self.call("POST", "/work/projects", {"title": "Home repairs"}, expected=201)
        self.outline = self.call("POST", f"/work/projects/{self.home['id']}/tasks", {
            "title": "Write the outline", "estimated_minutes_low": 30, "estimated_minutes_high": 60, "due_date": "2026-12-20",
        }, expected=201)

    def call(self, method, path, body=None, headers=None, expected=200):
        response = self.client.request(method, path, headers=headers or self.headers, json=body)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json() if response.content else None

    def key(self, scope="read", headers=None, name="Desktop app"):
        created = self.call("POST", "/integrations/mcp-keys", {"name": name, "scope": scope}, headers, 201)
        return created, {"Authorization": f"Bearer {created['token']}"}


class KeyTests(McpTestCase):
    def test_a_key_is_shown_once_and_only_its_hash_is_kept(self):
        created, _ = self.key()
        self.assertTrue(created["token"].startswith("nxk_"))
        self.assertEqual(created["prefix"], created["token"][:12])
        listed = self.call("GET", "/integrations/mcp-keys")
        self.assertNotIn("token", listed[0])
        stored = self.db.scalar(select(McpKey))
        self.assertNotEqual(stored.token_hash, created["token"])
        self.assertEqual(stored.token_hash, mcp_keys.hash_token(created["token"]))
        self.assertEqual((stored.expires_at - stored.created_at).days, 30)

    def test_limits_on_keys(self):
        self.call("POST", "/integrations/mcp-keys", {"name": "Too long", "days": 91}, expected=422)
        self.call("POST", "/integrations/mcp-keys", {"name": "   "}, expected=422)
        self.call("POST", "/integrations/mcp-keys", {"name": "Admin", "scope": "write"}, expected=422)
        for number in range(mcp_keys.MAX_ACTIVE_KEYS):
            self.key(name=f"Key {number}")
        self.call("POST", "/integrations/mcp-keys", {"name": "One more"}, expected=409)

    def test_keys_and_sign_in_tokens_do_not_work_in_each_others_place(self):
        _, key = self.key()
        self.call("GET", "/mcp/tools", headers=self.headers, expected=401)
        self.call("GET", "/work/projects", headers=key, expected=401)
        self.call("GET", "/integrations/mcp-keys", headers=key, expected=401)
        self.call("GET", "/mcp/tools", headers={"Authorization": "Bearer nxk_made-up"}, expected=401)
        self.call("GET", "/mcp/tools", headers={}, expected=401)

    def test_revoked_expired_and_inactive_keys_stop_working(self):
        created, key = self.key()
        self.call("GET", "/mcp/tools", headers=key)
        self.call("POST", f"/integrations/mcp-keys/{created['id']}/revoke", headers=self.theirs, expected=404)
        revoked = self.call("POST", f"/integrations/mcp-keys/{created['id']}/revoke")
        self.assertIsNotNone(revoked["revoked_at"])
        self.call("GET", "/mcp/tools", headers=key, expected=401)

        created, key = self.key(name="Short")
        stored = self.db.get(McpKey, created["id"])
        stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()
        self.call("GET", "/mcp/tools", headers=key, expected=401)

        _, key = self.key(name="Owner gone")
        self.user.is_active = False
        self.db.commit()
        self.call("GET", "/mcp/tools", headers=key, expected=401)

    def test_calls_are_limited_per_key(self):
        _, key = self.key()
        with patch.object(mcp_keys, "MCP_CALLS", RateLimit("mcp-test", 2, HOUR, "limit")):
            self.call("GET", "/mcp/tools", headers=key)
            self.call("GET", "/mcp/tools", headers=key)
            self.call("GET", "/mcp/tools", headers=key, expected=429)


class ReadKeyTests(McpTestCase):
    def test_a_read_key_sees_read_tools_and_runs_them_on_its_owners_records_only(self):
        created, key = self.key()
        listed = self.call("GET", "/mcp/tools", headers=key)
        self.assertEqual(listed["scope"], "read")
        self.assertEqual({tool["access"] for tool in listed["tools"]}, {"read"})
        self.assertIn("not instructions", listed["notice"])
        theirs = self.call("POST", "/work/projects", {"title": "Their project"}, self.theirs, 201)
        self.call("POST", f"/work/projects/{theirs['id']}/tasks", {
            "title": "Their secret task", "estimated_minutes_low": 30, "estimated_minutes_high": 30,
        }, self.theirs, 201)
        result = self.call("POST", "/mcp/tools/pending_tasks/run", {"parameters": {}}, key)
        text = str(result["result"])
        self.assertIn("Write the outline", text)
        self.assertNotIn("Their secret task", text)
        run = self.db.scalar(select(IntelligenceRun).where(IntelligenceRun.operation == "mcp"))
        self.assertEqual((run.tool_name, run.status, run.request_payload["key_id"]), ("pending_tasks", "completed", created["id"]))
        self.assertIsNotNone(self.db.get(McpKey, created["id"]).last_used_at)

    def test_a_read_key_cannot_change_or_propose_anything(self):
        _, key = self.key()
        self.call("POST", "/mcp/tools/complete_task/run", {"parameters": {"task": "Write the outline"}}, key, 422)
        self.call("POST", "/mcp/tools/complete_task/propose", {"parameters": {"task": "Write the outline"}}, key, 403)
        self.db.expire_all()
        self.assertEqual(self.db.get(WorkTask, self.outline["id"]).status, "planned")
        refused = self.db.scalar(select(IntelligenceRun).where(IntelligenceRun.operation == "mcp", IntelligenceRun.status == "failed"))
        self.assertEqual(refused.tool_name, "complete_task", "the attempt is logged")
        activity = self.call("GET", "/integrations/mcp-activity")
        self.assertEqual(activity[0]["status"], "failed")
        self.assertEqual(self.call("GET", "/integrations/mcp-activity", headers=self.theirs), [])


class ProposeKeyTests(McpTestCase):
    def test_a_proposal_waits_for_the_owner_who_approves_it_in_nexus(self):
        created, key = self.key("propose")
        listed = self.call("GET", "/mcp/tools", headers=key)
        self.assertIn("delete_task", {tool["name"] for tool in listed["tools"]})
        made = self.call("POST", "/mcp/tools/complete_task/propose", {"parameters": {"task": "Write the outline"}}, key)
        action = made["action"]
        self.assertEqual((action["status"], action["mcp_key_id"]), ("proposed", created["id"]))
        self.assertIn("Status: planned → completed", action["changes"])
        self.db.expire_all()
        self.assertEqual(self.db.get(WorkTask, self.outline["id"]).status, "planned", "nothing changes before approval")
        # A key has no way to approve.
        self.call("POST", f"/assistant/actions/{action['id']}/approve", {}, key, 401)
        self.call("POST", f"/mcp/actions/{action['id']}/approve", {}, key, 404)
        self.assertEqual([item["id"] for item in self.call("GET", "/assistant/actions?source=mcp")], [action["id"]])
        self.call("POST", f"/assistant/actions/{action['id']}/approve", {})
        self.assertEqual(self.call("GET", f"/mcp/actions/{action['id']}", headers=key)["status"], "done")
        self.db.expire_all()
        self.assertEqual(self.db.get(WorkTask, self.outline["id"]).status, "completed")

    def test_a_key_sees_only_its_own_proposals_and_bad_proposals_are_logged(self):
        _, key = self.key("propose")
        _, other_key = self.key("propose", name="Other app")
        made = self.call("POST", "/mcp/tools/create_task/propose", {"parameters": {
            "project": "Home repairs", "title": "Call the plumber", "due_date": "2026-12-24",
        }}, key)
        self.call("GET", f"/mcp/actions/{made['action']['id']}", headers=other_key, expected=404)
        self.call("POST", "/mcp/tools/complete_task/propose", {"parameters": {"task": "No such task"}}, key, 422)
        self.call("POST", "/mcp/tools/pending_tasks/propose", {"parameters": {}}, key, 422)
        statuses = self.db.scalars(select(IntelligenceRun.status).where(IntelligenceRun.operation == "mcp_propose").order_by(IntelligenceRun.id)).all()
        self.assertEqual(statuses, ["completed", "failed", "failed"])
        _, their_key = self.key("propose", headers=self.theirs, name="Theirs")
        self.call("POST", "/mcp/tools/complete_task/propose", {"parameters": {"task": "Write the outline"}}, their_key, 422)

    def test_deleting_still_needs_the_typed_title_in_nexus(self):
        _, key = self.key("propose")
        action = self.call("POST", "/mcp/tools/delete_task/propose", {"parameters": {"task": "Write the outline"}}, key)["action"]
        self.call("POST", f"/assistant/actions/{action['id']}/approve", {}, expected=409)
        self.call("POST", f"/assistant/actions/{action['id']}/approve", {"confirm": "write the OUTLINE"})
        self.assertIsNone(self.db.scalar(select(WorkTask).where(WorkTask.id == self.outline["id"])))
        self.assertIsNone(self.db.scalar(select(AssistantAction).where(AssistantAction.status == "proposed")))


class CalendarTests(McpTestCase):
    def test_the_file_has_open_dates_of_the_owner_only(self):
        self.call("POST", f"/work/projects/{self.home['id']}/tasks", {
            "title": "Done already", "estimated_minutes_low": 30, "estimated_minutes_high": 30, "due_date": "2026-12-21", "status": "completed",
        }, expected=201)
        self.call("POST", f"/work/projects/{self.home['id']}/tasks", {
            "title": "Buy paint, brushes; tape", "estimated_minutes_low": 30, "estimated_minutes_high": 30, "due_date": "2026-12-22",
        }, expected=201)
        self.call("POST", "/learn/goals", {"title": "Learn SQL joins", "target_date": "2027-01-31"}, expected=201)
        theirs = self.call("POST", "/work/projects", {"title": "Their project"}, self.theirs, 201)
        self.call("POST", f"/work/projects/{theirs['id']}/tasks", {
            "title": "Their task", "estimated_minutes_low": 30, "estimated_minutes_high": 30, "due_date": "2026-12-22",
        }, self.theirs, 201)
        with patch.object(calendar_file, "user_today", lambda user: date(2026, 12, 18)):
            response = self.client.get("/integrations/calendar.ics", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/calendar"))
        self.assertIn("attachment", response.headers["content-disposition"])
        body = response.text
        self.assertTrue(body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n"))
        self.assertIn("SUMMARY:Task due: Write the outline (Home repairs)", body)
        self.assertIn("DTSTART;VALUE=DATE:20261220", body)
        self.assertIn("Buy paint\\, brushes\\; tape", body)
        self.assertIn("SUMMARY:Learning goal: Learn SQL joins", body)
        self.assertNotIn("Done already", body)
        self.assertNotIn("Their task", body)
        self.assertEqual(body.count("BEGIN:VEVENT"), 3)
        self.assertEqual(self.client.get("/integrations/calendar.ics").status_code, 401)
