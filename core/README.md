# core/

All CLI code lives here, grouped by purpose. Modules import each other by bare name (import session). paths.py at the project root puts every folder listed in paths.SOURCE_DIRS on sys.path, so a module can sit in any listed folder without its imports changing.

## Folders
- accounts/: Chrome profiles and token accounting (profile_ids.py, profiles.py, tokens.py)
- adapters/: one adapter per web AI site (base, claude, deepseek, gemini)
- agent/: tool execution (editor, elevation, executor, jobs, websearch)
- interface/: terminal UI, audio, notifications, attachments, /skill command
- prompting/: the system prompt (prompts.py and system_prompt.txt)
- runtime/: shared runtime helpers (config.py, debuglog.py)
- session/: saved sessions and turn logs (session.py, turnlog.py)
- subagents/: sub-agent system (a real package, imported as "from subagents import X")
- web/: browser control, network capture, stream decoding

## Files kept in core/ itself
Tests import these as "from core import X", so they stay here: cmdformat.py (command format parser), handover.py (account transfer packet), imageread.py (image for the read tool), parser.py (reply tag extractor), protection.py (guards that keep a failure from crashing the CLI).

## Rules
- A folder path needed by several files goes into paths.py, not into a new __file__ calculation.
- New code goes into the folder that matches its purpose. Add a new folder to paths.SOURCE_DIRS and paths.PROTECTED_CODE_DIRS.
