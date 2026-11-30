import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401  (sys.path + dotenv stub)

import config
from tools import notion


class NotionDemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_dir = config.DATA_DIR
        self._old_token = config.NOTION_TOKEN
        config.DATA_DIR = Path(self.tmp.name)
        config.NOTION_TOKEN = ""

    def tearDown(self):
        config.DATA_DIR = self._old_dir
        config.NOTION_TOKEN = self._old_token
        self.tmp.cleanup()

    def test_backend_defaults_to_demo(self):
        self.assertEqual(notion.backend(), "demo")
        self.assertTrue(notion.notion_available())

    def test_search_seeds_demo_store(self):
        found = notion.search_notion("", limit=5)
        self.assertEqual(found["backend"], "demo")
        self.assertEqual(found["count"], 3)
        self.assertEqual(found["pages"][0]["title"], "Hackathon run sheet")

    def test_search_filters_words(self):
        found = notion.search_notion("battery")
        self.assertEqual(found["count"], 1)
        self.assertEqual(found["pages"][0]["id"], "np1")

    def test_read_wraps_untrusted(self):
        page = notion.read_notion_page("np2")
        self.assertIn(notion.UNTRUSTED, page["body"])
        self.assertIn(notion.UNTRUSTED_END, page["body"])
        self.assertIn("INMP441", page["body"])
        self.assertFalse(page["truncated"])

    def test_read_truncates(self):
        pages = notion._demo_pages()
        pages.append({"id": "long", "title": "Long", "edited": "", "url": "", "body": "x" * 4000})
        notion._save_demo_pages(pages)
        page = notion.read_notion_page("long")
        self.assertTrue(page["truncated"])
        self.assertEqual(len(page["body"]) - len(notion.UNTRUSTED) - len(notion.UNTRUSTED_END) - 2, notion.BODY_LIMIT)

    def test_read_unknown_id(self):
        self.assertIn("error", notion.read_notion_page("nope"))

    def test_save_then_find(self):
        saved = notion.save_notion_note("Mic test", "The INMP441 needed 3.3 V on L/R.")
        self.assertTrue(saved["saved"])
        found = notion.search_notion("INMP441 needed")
        self.assertEqual(found["count"], 1)
        self.assertEqual(found["pages"][0]["title"], "Mic test")


class NotionLiveTests(unittest.TestCase):
    """The live backend, with the HTTP call replaced: the request shape is what we check."""

    def setUp(self):
        self.calls = []
        self.reply = {}
        self._old_request = notion._request
        self._old_token = config.NOTION_TOKEN
        self._old_parent = config.NOTION_PARENT_PAGE_ID
        config.NOTION_TOKEN = "ntn_test"
        config.NOTION_PARENT_PAGE_ID = "1111-2222-3333-4444"

        def fake(method, path, payload=None):
            self.calls.append((method, path, payload))
            return self.reply

        notion._request = fake

    def tearDown(self):
        notion._request = self._old_request
        config.NOTION_TOKEN = self._old_token
        config.NOTION_PARENT_PAGE_ID = self._old_parent

    def test_backend_is_notion_with_token(self):
        self.assertEqual(notion.backend(), "notion")

    def test_search_sends_query_and_limit(self):
        self.reply = {"results": [{
            "id": "p1", "url": "https://notion.so/p1",
            "properties": {"Name": {"type": "title", "title": [{"plain_text": "Run sheet"}]}},
        }]}
        found = notion.search_notion("run sheet", limit=10)
        self.assertEqual(found["pages"], [{"id": "p1", "title": "Run sheet", "url": "https://notion.so/p1"}])
        method, path, payload = self.calls[0]
        self.assertEqual((method, path), ("POST", "/search"))
        self.assertEqual(payload["query"], "run sheet")
        self.assertEqual(payload["page_size"], 10)

    def test_read_flattens_blocks(self):
        pages = [{"id": "p1", "properties": {"Name": {"type": "title", "title": [{"plain_text": "Run sheet"}]}}},
                 {"results": [
                     {"id": "b1", "type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Morning"}]}, "has_children": False},
                     {"id": "b2", "type": "bulleted_list_item", "bulleted_list_item": {"rich_text": [{"plain_text": "Set up table"}]}, "has_children": False},
                     {"id": "b3", "type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "Bring batteries."}]}, "has_children": False},
                 ]}]
        self.reply = None
        seq = iter(pages)
        notion._request = lambda m, p, payload=None: (self.calls.append((m, p, payload)), next(seq))[1]
        page = notion.read_notion_page("p1")
        self.assertEqual(page["title"], "Run sheet")
        self.assertEqual(page["body"], f"{notion.UNTRUSTED}\n# Morning\n- Set up table\nBring batteries.\n{notion.UNTRUSTED_END}")
        self.assertEqual(self.calls[1][1], "/blocks/p1/children?page_size=100")

    def test_save_creates_child_page(self):
        self.reply = {"id": "new1", "url": "https://notion.so/new1"}
        result = notion.save_notion_note("Mic test", "Line one\nLine two")
        self.assertTrue(result["saved"])
        method, path, payload = self.calls[0]
        self.assertEqual((method, path), ("POST", "/pages"))
        self.assertEqual(payload["parent"], {"page_id": "1111222233334444"})
        self.assertEqual(payload["properties"]["title"]["title"][0]["text"]["content"], "Mic test")
        self.assertEqual([b["paragraph"]["rich_text"][0]["text"]["content"] for b in payload["children"]],
                         ["Line one", "Line two"])

    def test_save_needs_parent_page(self):
        config.NOTION_PARENT_PAGE_ID = ""
        result = notion.save_notion_note("Mic test", "x")
        self.assertIn("NOTION_PARENT_PAGE_ID", result["error"])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
