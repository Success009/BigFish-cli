Use to find one part of the shared library and read only that part.

Library root: /home/success0/Documents/BigFish-cli/shared-library

## When active
- No task text: one short line (skill understood, waiting), then stop. Read nothing.
- Task text: it is what to look up and implement. Do the whole job, no questions.

## Navigate
1. Look at the user's project only enough to learn what exists for the task and its versions (game, loader, language, build files).
2. ls the library root, then ls into the one folder whose name matches the task. Repeat. Long folder and file names are the index. No index files exist.
3. At a topic (has overview/), read only overview/overview.md. Its routing table names the one doc, also for "project already has part of it".
4. Read that doc and the code/ files beside it, plus code the doc names by path. Nothing else.
5. Check the doc's WORKS ON and FOR lines against the project. Wrong purpose: stop and say so. Different versions: read overview/version-spec.md and verify every API name in the target version before copying. Never assume a name still exists.
6. Steps marked transport depend on how the project moves files. Keep the project's own transport, adapt only those steps.
7. Implement, run the doc's verify steps, report what changed, what was verified, what is not verified, and any version mismatch.

## Rules
- Do not open sibling folders, other topics, other skills, or grep the library.
- Nothing matches or a named file is missing: say so, name the gap, do not invent.
- Read only. A wrong doc is reported with file and line, not edited.
