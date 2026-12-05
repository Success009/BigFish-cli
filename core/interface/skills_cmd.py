"""Skills for the /skill command. One place for: listing, reading by exact name, the active set.

A skill is skills/NAME.md. Names never contain spaces. README.md is not a skill.
The skill text is sent once (first prompt after /skill, or first prompt after a transfer).
The transfer packet names active skills but never carries their text.
"""
import os
import paths

SKILLS_DIR = paths.SKILLS_DIR
RESERVED = ("list", "on", "off", "show", "view", "disable", "activate", "deactivate")
ACTIVE = []  # skills turned on in the running CLI (shared with the tab completer)


def _block(name, text, skills_dir=None):
    return "=== ACTIVE SKILL: %s ===\nSkills folder: %s\n%s\n=== END SKILL ===" % (name, skills_dir or SKILLS_DIR, text)
SIZE_WARN_LINES = 60
SIZE_WARN_CHARS = 3000


def list_skills(skills_dir=None):
    d = skills_dir or SKILLS_DIR
    try:
        names = [f[:-3] for f in os.listdir(d) if f.endswith(".md") and f != "README.md" and " " not in f]
    except OSError:
        return []
    return sorted(n for n in names if n.lower() not in RESERVED)


def read_skill(name, skills_dir=None):
    """Return the skill text for an exact name, or None."""
    d = skills_dir or SKILLS_DIR
    name = (name or "").strip()
    if name.lower().endswith(".md"):
        name = name[:-3]
    if not name or name not in list_skills(d):
        return None
    try:
        with open(os.path.join(d, name + ".md"), "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def describe(name, skills_dir=None):
    """First non-heading text line of a skill, as a short description."""
    text = read_skill(name, skills_dir) or ""
    for ln in text.split("\n"):
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            return ln[:90]
    return ""


def size_warning(text):
    lines = len((text or "").split("\n"))
    if lines > SIZE_WARN_LINES or len(text or "") > SIZE_WARN_CHARS:
        return "Skill is long (%d lines, %d chars). Keep skills under %d lines." % (lines, len(text or ""), SIZE_WARN_LINES)
    return ""


def parse_skill_args(arg):
    """Split '/skill' arguments. Returns (action, name, prompt).
    action: 'list', 'on', 'off', 'use'. 'use' = send skill with prompt (prompt may be empty)."""
    parts = (arg or "").strip().split(None, 1)
    if not parts:
        return "list", "", ""
    first = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if first == "list":
        return "list", "", ""
    if first == "view":
        return "show", rest.split(None, 1)[0] if rest else "", ""
    if first == "disable":
        return "off", rest.split(None, 1)[0] if rest else "", ""
    return "use", parts[0], rest


def build_skill_prompt(name, text, prompt=""):
    block = _block(name, text)
    return block + ("\n\n" + prompt if prompt else "")


def missing_skills(names, skills_dir=None):
    return [n for n in names if read_skill(n, skills_dir) is None]


def skills_block(names, skills_dir=None):
    """Text of several active skills, each once. Missing skills are skipped."""
    out = []
    for n in names:
        t = read_skill(n, skills_dir)
        if t:
            out.append(_block(n, t, skills_dir))
    return "\n\n".join(out)
