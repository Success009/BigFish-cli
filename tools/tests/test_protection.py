import os, sys, unittest

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", ".."), os.path.join(os.path.dirname(__file__), "..", "..", "core")]
from core import protection as p
import paths  # noqa: F401  (adds core/interface etc. to sys.path)
import skills_cmd as s


class TestProtection(unittest.TestCase):
    def test_error_is_reported_not_raised(self):
        msgs = []
        self.assertEqual(p.safe_call(lambda: 1 / 0, default="d", report=msgs.append, label="x"), "d")
        self.assertIn("x failed", msgs[0])

    def test_ok_value_returned(self):
        self.assertEqual(p.safe_call(lambda a: a + 1, 1), 2)

    def test_missing_skill_listed(self):
        self.assertEqual(s.missing_skills(["no-such-skill-xyz"]), ["no-such-skill-xyz"])


if __name__ == "__main__":
    unittest.main()
