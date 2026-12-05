import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import paths  # noqa: E402
import prompts  # noqa: E402


class TestPortableSetup(unittest.TestCase):
    def test_ensure_dirs_creates_missing_folders(self):
        d = tempfile.mkdtemp()
        paths.ensure_dirs(d)
        for name in ("skills", "projects", "docs", "backups"):
            self.assertTrue(os.path.isdir(os.path.join(d, name)))

    def test_ensure_dirs_is_repeatable(self):
        d = tempfile.mkdtemp()
        paths.ensure_dirs(d)
        paths.ensure_dirs(d)

    def test_prompt_has_no_placeholders_left(self):
        for p in ("{ROOT}", "{PROJECTS_DIR}", "{SKILLS_DIR}"):
            self.assertNotIn(p, prompts.SYSTEM_PROMPT)

    def test_prompt_names_this_machines_folders(self):
        self.assertIn(paths.SKILLS_DIR, prompts.SYSTEM_PROMPT)
        self.assertIn(paths.PROJECTS_DIR, prompts.SYSTEM_PROMPT)

    def test_fill_paths_uses_given_paths(self):
        self.assertIn(paths.ROOT, prompts.fill_paths("x {ROOT} y"))


if __name__ == "__main__":
    unittest.main()
