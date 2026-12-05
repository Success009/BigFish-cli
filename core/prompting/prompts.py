# prompts.py - Agent Persona and Instructions
import os

_PROMPT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "system_prompt.txt")


def _load_system_prompt():
    with open(_PROMPT_FILE, encoding="utf-8") as f:
        text = f.read().strip()
    if not text:
        raise RuntimeError("core/prompting/system_prompt.txt is empty")
    return text


def fill_paths(text):
    """Fill the folder placeholders with this machine's real paths (from paths.py)."""
    import paths
    return (text.replace("{ROOT}", paths.ROOT)
                .replace("{PROJECTS_DIR}", paths.PROJECTS_DIR)
                .replace("{SKILLS_DIR}", paths.SKILLS_DIR))


SYSTEM_PROMPT = fill_paths(_load_system_prompt())
