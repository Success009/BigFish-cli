How the user wants work on Big Fish CLI done, and how skills in this project are written.

## What the user wants
- Everything finished and proven before he restarts the CLI. He restarts it himself, always. A restart mid-work breaks his setup.
- Backups before edits. Only what he asked, in small steps, nothing broken, nothing extra.
- Honest reports: what changed, test counts, what was not verified. "Not checked" is better than a guess.
- No duplicated text: the same prompt, result or skill text never appears twice in a transfer packet or a reply.
- Compact replies without filler. Plans described as how he will experience the feature, not as code.
- Real causes: the code or the failing test is read before any fix.
- Transfer quality matters most: the next model must continue without guessing or re-asking.
- He corrects through short messages. A correction replaces the old understanding, so the matching line changes instead of a new line being added.

## How skills here are written
- File skills/NAME.md. NAME is lowercase with hyphens and no spaces. It is never list, on, off, show, activate, deactivate or README.
- Line 1 is the description: one plain sentence, no heading, under 90 characters.
- Content is what the model cannot see by itself: the user's intent, project traps, paths. It is never orders, padding, or a copy of a doc (a doc is named by path).
- Under 60 lines and 3000 characters. One topic per skill. A topic that grows becomes a second skill.
- Maintained by editing: wrong or stale lines are changed or deleted, never contradicted by a later line.
- Written for the model only. Nothing in a skill is addressed to the human or explains a CLI command.
