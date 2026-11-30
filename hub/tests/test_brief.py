import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _bootstrap  # noqa: F401  (sys.path + dotenv stub)

import config
from tools import brief, confirm, email


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = config.DATA_DIR
        config.DATA_DIR = Path(self.tmp.name)
        email.reset_cache()
        confirm.gate = confirm.Confirm()

    def tearDown(self):
        config.DATA_DIR = self._old
        self.tmp.cleanup()

    def test_brief_includes_email(self):
        result = brief.daily_brief()
        self.assertIsInstance(result["email"], dict)
        self.assertEqual(result["email"]["backend"], "demo")
        self.assertEqual(result["email"]["unread"], 3)
        self.assertEqual(result["email"]["top_subjects"][0], "Demo slot confirmed for 15:00")
        self.assertIn("date", result)
        self.assertIn("recent_notes", result)

    def test_brief_without_email(self):
        with mock.patch.object(brief, "list_email", side_effect=RuntimeError("no token")):
            result = brief.daily_brief()
        self.assertTrue(result["email"].startswith("Email not available"))
        self.assertIn("date", result)
        self.assertIn("time", result)
        self.assertIn("recent_notes", result)


if __name__ == "__main__":
    unittest.main()
