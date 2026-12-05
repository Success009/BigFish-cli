# /fork copies a session to fork-<name> and leaves the original untouched
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import paths  # noqa
import session  # noqa


class TestFork(unittest.TestCase):
    def setUp(self):
        self.old = session.SESSION_DIR
        session.SESSION_DIR = tempfile.mkdtemp()
        with open(os.path.join(session.SESSION_DIR, "proj.json"), "w") as f:
            f.write('{"history": []}')

    def tearDown(self):
        session.SESSION_DIR = self.old

    def test_fork_copies_and_keeps_original(self):
        new = session.fork_session("proj.json")
        self.assertEqual(new, "fork-proj.json")
        self.assertTrue(os.path.exists(os.path.join(session.SESSION_DIR, "proj.json")))
        self.assertEqual(open(os.path.join(session.SESSION_DIR, new)).read(), '{"history": []}')

    def test_second_fork_gets_new_name(self):
        session.fork_session("proj.json")
        self.assertEqual(session.fork_session("proj.json"), "fork-proj-2.json")

    def test_missing_or_empty(self):
        self.assertIsNone(session.fork_session(None))
        self.assertIsNone(session.fork_session("nope.json"))


if __name__ == "__main__":
    unittest.main()
