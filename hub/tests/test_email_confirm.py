import json
import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401  (sys.path + dotenv stub)

import config
from tools import confirm, email


class ConfirmTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.gate = confirm.Confirm(ttl=300, clock=lambda: self.now)

    def test_nothing_pending(self):
        self.assertEqual(self.gate.check("send_email", draft_id="d1"), "missing")

    def test_wrong_action(self):
        self.gate.register("send_email", draft_id="d1")
        self.assertEqual(self.gate.check("delete_notes"), "mismatch")

    def test_draft_mismatch(self):
        self.gate.register("send_email", draft_id="d1")
        self.assertEqual(self.gate.check("send_email", draft_id="d2"), "mismatch")

    def test_needs_yes(self):
        self.gate.register("send_email", draft_id="d1")
        self.gate.remember("what is the weather")
        self.assertEqual(self.gate.check("send_email", draft_id="d1"), "denied")

    def test_yes_allows(self):
        self.gate.register("send_email", draft_id="d1")
        self.gate.remember("yes, send it")
        self.assertEqual(self.gate.check("send_email", draft_id="d1"), "ok")

    def test_no_clears(self):
        self.gate.register("send_email", draft_id="d1")
        self.gate.remember("no, cancel that")
        self.assertEqual(self.gate.check("send_email", draft_id="d1"), "missing")

    def test_expiry(self):
        self.gate.register("send_email", draft_id="d1")
        self.gate.remember("yes")
        self.now += 301
        self.assertEqual(self.gate.check("send_email", draft_id="d1"), "expired")

    def test_fresh_request_needs_fresh_yes(self):
        self.gate.remember("yes")
        self.gate.register("send_email", draft_id="d1")
        self.assertEqual(self.gate.check("send_email", draft_id="d1"), "denied")

    def test_affirmative_and_negative(self):
        self.assertTrue(confirm.is_affirmative("Yes, go ahead."))
        self.assertFalse(confirm.is_affirmative("no, don't send it"))
        self.assertFalse(confirm.is_affirmative("what time is it"))
        self.assertTrue(confirm.is_negative("nope"))


class EmailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = config.DATA_DIR
        config.DATA_DIR = Path(self.tmp.name)
        email.reset_cache()
        confirm.gate = confirm.Confirm()

    def tearDown(self):
        config.DATA_DIR = self._old
        self.tmp.cleanup()

    def test_list_seeds_demo_mailbox(self):
        inbox = email.list_email("", limit=5)
        self.assertEqual(inbox["backend"], "demo")
        self.assertEqual(inbox["count"], 4)
        self.assertEqual(inbox["messages"][0]["subject"], "Demo slot confirmed for 15:00")
        self.assertTrue(inbox["messages"][0]["unread"])

    def test_query_filters(self):
        inbox = email.list_email("microphone")
        self.assertEqual(inbox["count"], 1)
        self.assertEqual(inbox["messages"][0]["subject"], "Microphone arrived")

    def test_read_wraps_untrusted(self):
        msg = email.read_email("m1")
        self.assertIn(email.UNTRUSTED, msg["body"])
        self.assertIn(email.UNTRUSTED_END, msg["body"])
        self.assertFalse(msg["truncated"])

    def test_read_truncates(self):
        email.list_email("", limit=1)  # seeds the demo mailbox
        inbox = json.loads((config.DATA_DIR / "mailbox.json").read_text(encoding="utf-8"))
        inbox.append({
            "id": "long", "from": "a@b.example", "subject": "Long one",
            "date": "2026-11-30T10:00:00", "unread": False, "body": "x" * 4000,
        })
        (config.DATA_DIR / "mailbox.json").write_text(json.dumps(inbox), encoding="utf-8")
        msg = email.read_email("long")
        self.assertTrue(msg["truncated"])
        self.assertEqual(len(msg["body"]) - len(email.UNTRUSTED) - len(email.UNTRUSTED_END) - 2, email.BODY_LIMIT)

    def test_read_unknown_id(self):
        self.assertIn("error", email.read_email("nope"))

    def test_draft_does_not_send(self):
        result = email.draft_email("sam@team.example", "Demo", "See you at 15:00.")
        self.assertIn("not sent", result["status"])
        self.assertFalse((config.DATA_DIR / "outbox.jsonl").exists())

    def test_send_refused_without_yes(self):
        draft = email.draft_email("sam@team.example", "Demo", "See you at 15:00.")
        result = email.send_email(draft["id"])
        self.assertFalse(result["sent"])
        self.assertEqual(result["reason"], "the user has not said yes yet")
        self.assertFalse((config.DATA_DIR / "outbox.jsonl").exists())

    def test_send_after_yes(self):
        draft = email.draft_email("sam@team.example", "Demo", "See you at 15:00.")
        confirm.gate.remember("yes, send it")
        result = email.send_email(draft["id"])
        self.assertTrue(result["sent"])
        lines = (config.DATA_DIR / "outbox.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)

    def test_send_after_no(self):
        draft = email.draft_email("sam@team.example", "Demo", "See you at 15:00.")
        confirm.gate.remember("no")
        self.assertFalse(email.send_email(draft["id"])["sent"])

    def test_send_wrong_draft(self):
        draft = email.draft_email("sam@team.example", "Demo", "See you at 15:00.")
        confirm.gate.remember("yes")
        self.assertFalse(email.send_email(draft["id"] + "x")["sent"])


if __name__ == "__main__":
    unittest.main()
