"""Single source of truth for project paths, and import-path setup.

Every file that needs a project folder imports it from here (import paths; paths.ROOT)
instead of computing it from __file__. When folders move, only this file changes.
Importing this module also adds the code sub-folders to sys.path so modules keep bare names.
"""
import os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))

# Code folders (relative to ROOT). Searched for bare-name imports, in this order of priority.
SOURCE_DIRS = ("core/interface", "core/web", "core/agent", "core/prompting", "core/session",
               "core/accounts", "core/runtime", "core", "")

SKILLS_DIR = os.path.join(ROOT, "skills")
PROJECTS_DIR = os.path.join(ROOT, "projects")
DOCS_DIR = os.path.join(ROOT, "docs")
BACKUPS_DIR = os.path.join(ROOT, "backups")
# All runtime data (sessions, logs, ledger, config, attachments) lives inside the CLI folder.
DATA_DIR = os.path.join(ROOT, "data")
# Chrome data folder inside the project. The folder is literally named "~" on purpose.
CHROME_SANDBOX_DIR = os.path.join(ROOT, "~", ".config", "google-chrome")
# Folders the file tools must never let a model delete or overwrite wholesale.
PROTECTED_CODE_DIRS = tuple(os.path.join(ROOT, d) for d in (
    "core", "core/agent", "core/web", "core/interface", "core/adapters", "core/subagents",
    "core/prompting", "core/session", "core/accounts", "core/runtime", "tools/tests"))

for _d in SOURCE_DIRS:
    _p = os.path.join(ROOT, _d) if _d else ROOT
    if _p not in sys.path:
        sys.path.insert(0, _p)


def migrate_old_data():
    """One time: copy the old ~/gemini_local_agent folder into DATA_DIR. Nothing is deleted."""
    old = os.path.expanduser("~/gemini_local_agent")
    if os.path.isdir(old) and not os.path.exists(DATA_DIR):
        import shutil
        try:
            shutil.copytree(old, DATA_DIR, symlinks=True)
        except Exception:
            pass


migrate_old_data()


def ensure_dirs(root=None):
    """Create the folders the CLI needs when a machine does not have them yet.
    With no argument it uses the real ROOT."""
    base = root or ROOT
    dirs = [os.path.join(base, d) for d in ("skills", "projects", "docs", "backups", "data")]
    for d in dirs:
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    return dirs
