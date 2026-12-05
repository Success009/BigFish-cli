# core/interface/

Everything the person sees or hears in the terminal.

- ui.py: the terminal UI and prompt handling.
- visual_cursor.py: moves the cursor one visual row up or down in a wrapped prompt (pure function).
- notify.py: turn-finished notification.
- audio.py: audio settings and audio files (under ~/gemini_audio).
- attachments.py: attachment storage for prompts.
- skills_cmd.py: the /skill command (list, read by exact name, active set). The skills folder is paths.SKILLS_DIR.
