import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import paths  # noqa: F401,E402
import websearch as ws  # noqa: E402


class FakeCh:
    made = 0

    def __init__(self):
        FakeCh.made += 1
        self.prompts = []
        self.closed = False

    def send(self, prompt):
        self.prompts.append(prompt)
        tail = prompt.split("sensibly):\n", 1)[1].strip()
        return "```result\nanswer covering: " + tail.replace("\n", " | ") + "\n```"

    def close(self):
        self.closed = True


class TestBatch(unittest.TestCase):
    def setUp(self):
        FakeCh.made = 0
        ws._PENDING.clear()
        self.chans = []

        def factory(idx):
            c = FakeCh()
            self.chans.append(c)
            return c
        self.pool = ws.SearchPool(channel_factory=factory, max_sessions=3)

    def test_batch_is_one_browser_one_prompt(self):
        res = self.pool.search_batch([("alpha", "line"), ("beta", "line"), ("gamma", "line")])
        self.assertEqual(FakeCh.made, 1)
        self.assertEqual(len(self.chans[0].prompts), 1)
        p = self.chans[0].prompts[0]
        for q in ("1. alpha", "2. beta", "3. gamma"):
            self.assertIn(q, p)
        self.assertIn("alpha", res[0])
        self.assertIn("gamma", res[0])
        self.assertEqual(res[1], "")
        self.assertEqual(res[2], "")

    def test_highest_level_is_used(self):
        self.pool.search_batch([("a", "line"), ("b", "deep")])
        self.assertIn("DETAIL LEVEL (deep)", self.chans[0].prompts[0])

    def test_prefetch_several_is_one_prompt(self):
        ws.prefetch([("one", "line"), ("two", "line"), ("three", "line")], pool=self.pool)
        outs = [ws.web_search(q, "line", pool=self.pool) for q in ("one", "two", "three")]
        self.assertEqual(FakeCh.made, 1)
        self.assertEqual(len(self.chans[0].prompts), 1)
        self.assertIn("three", outs[0])
        self.assertEqual(outs[1], "")

    def test_single_query_uses_the_normal_prompt(self):
        ws.prefetch([("solo", "line")], pool=self.pool)
        out = ws.web_search("solo", "line", pool=self.pool)
        self.assertIn("answer covering: solo", out)
        self.assertEqual(FakeCh.made, 1)
        self.assertNotIn("SEARCH QUERIES", self.chans[0].prompts[0])

    def test_empty_queries_make_no_browser(self):
        res = self.pool.search_batch([("", "line"), ("  ", "line")])
        self.assertTrue(all(r.startswith("ERROR") for r in res))
        self.assertEqual(FakeCh.made, 0)

    def test_channel_error_reaches_every_query(self):
        def bad(idx):
            raise RuntimeError("no browser")
        pool = ws.SearchPool(channel_factory=bad)
        res = pool.search_batch([("a", "line"), ("b", "line")])
        self.assertTrue(all(r.startswith("ERROR") for r in res))

    def test_default_window_mode_is_behind(self):
        os.environ.pop("BF_SEARCH_WINDOW", None)
        self.assertEqual(ws._window_mode(), "behind")
        self.assertEqual(ws._window_args(0), ("--window-position=0,0",))
        self.assertEqual(ws._window_args(2), ("--window-position=0,80",))


if __name__ == "__main__":
    unittest.main()
