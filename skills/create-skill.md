Use to write or fix a skill from what the model knows.

Skills folder: /home/success0/Documents/BigFish-cli/skills. This file has all the rules; read no other skill.

## When active
- No task text: one short line (skill understood, waiting), then stop.
- Task text: it names the skill's purpose or points at work to learn from. Write the skill, no questions.

## Rules
- Compact. Only what the model needs and cannot see itself: intent, traps, paths, step order. No padding, no copied docs (name them by path).
- File NAME.md, lowercase hyphens. Never list, on, off, show, activate, deactivate, README.
- Line 1: one plain sentence, under 90 characters, no heading.
- Under 40 lines and 2000 characters. One topic per skill.
- Generic for any future instance. Drop one-time facts.
- If the skill needs user text to act, include the same "When active" rule.
- Models only. Edit wrong lines, never contradict them.

## Steps
1. ls skills. If a skill covers the topic, edit it instead of adding one.
2. Write it.
3. Check counts with wc. Report name, counts, unverified assumptions.
