Use to add or fix an entry in the shared library for later models to reuse.

Library root: /home/success0/Documents/BigFish-cli/shared-library
No index files exist. Readers navigate with ls, so names carry the meaning.

## When active
- No task text: one short line (skill understood, waiting), then stop. Change nothing.
- Task text: it says what to add or fix and points at work, files or a project. Read only that, write the entry, no questions.

## Layout
- category/domain/topic/module, lowercase hyphens. ls first and reuse folders.
- Long descriptive names (what + when). Depth is free. Split a folder past ~6 children or a doc past ~80 lines.
- Topic: overview/overview.md (what, data flow, variant differences, routing table task to doc incl. "project already has part of it", what the host provides) and overview/version-spec.md (exact versions, API names that changed).
- Module: docs/ and code/. Every doc has code beside it or names code by path.
- A small variant is an addon doc plus code/ with only the changed parts.
- Mark transport steps (server, p2p) apart from steps independent of how files travel.

## Version and scope (required)
- Top of every doc and code file: "WORKS ON:" exact versions it was run on (game, loader, API, language, runtime), and "FOR:" what it solves, "NOT FOR:" what it does not.
- Versions come from the project's build files, not memory. Never write a version that was not run.
- Name the source project in overview.md.

## Docs
Order: goal, rules and traps (with cause), steps, verify, not verified, names to change. Imperative, exact names, no history.

## Code
- Real files from a project that was run. Complete, no stubs. Pure logic apart from engine code. One concern per snippet, say where it plugs in.
- Comments: header gives purpose and the one trap; comment why, not what; mark lines to change with "ADAPT:".

## After
Update the routing table in the same change. Fix wrong lines, never contradict. No README, no index, no git push. List new files and unverified parts.
