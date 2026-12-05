import os, sys, tempfile, unittest

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", ".."), os.path.join(os.path.dirname(__file__), "..", "..", "core")]
import paths  # noqa: F401  (adds core/interface etc. to sys.path)
import skills_cmd as s


class TestSkills(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        for n, t in (("alpha", "# alpha\nDoes A.\nmore"), ("list", "x"), ("README", "r"), ("beta", "# beta\nDoes B.")):
            with open(os.path.join(self.d, n + ".md"), "w") as f:
                f.write(t)

    def test_list_skips_readme_and_reserved(self):
        self.assertEqual(s.list_skills(self.d), ["alpha", "beta"])

    def test_read_exact_only(self):
        self.assertIn("Does A.", s.read_skill("alpha", self.d))
        self.assertIsNone(s.read_skill("alp", self.d))
        self.assertIsNone(s.read_skill("list", self.d))
        self.assertIn("Does B.", s.read_skill("beta.md", self.d))

    def test_describe(self):
        self.assertEqual(s.describe("alpha", self.d), "Does A.")

    def test_parse_args(self):
        self.assertEqual(s.parse_skill_args(""), ("list", "", ""))
        self.assertEqual(s.parse_skill_args("list"), ("list", "", ""))
        self.assertEqual(s.parse_skill_args("view alpha"), ("show", "alpha", ""))
        self.assertEqual(s.parse_skill_args("view"), ("show", "", ""))
        self.assertEqual(s.parse_skill_args("disable alpha"), ("off", "alpha", ""))
        self.assertEqual(s.parse_skill_args("disable"), ("off", "", ""))
        self.assertEqual(s.parse_skill_args("alpha fix the bug now"), ("use", "alpha", "fix the bug now"))
        self.assertEqual(s.parse_skill_args("alpha"), ("use", "alpha", ""))

    def test_prompt_and_block_once(self):
        p = s.build_skill_prompt("alpha", "TEXT", "do it")
        self.assertEqual(p.count("TEXT"), 1)
        self.assertTrue(p.endswith("do it"))
        b = s.skills_block(["alpha", "beta", "gone"], self.d)
        self.assertEqual(b.count("ACTIVE SKILL: alpha"), 1)
        self.assertIn("Skills folder: ", b)
        self.assertNotIn("gone", b)

    def test_size_warning(self):
        self.assertEqual(s.size_warning("a\nb"), "")
        self.assertIn("long", s.size_warning("x\n" * 80))

    def test_shipped_skill_is_short(self):
        t = s.read_skill("self-improvement")
        self.assertIsNotNone(t)
        self.assertFalse(t.split("\n")[0].startswith("#"))
        self.assertLess(len(s.describe("self-improvement")), 90)
        self.assertEqual(s.size_warning(t), "")


if __name__ == "__main__":
    unittest.main()
