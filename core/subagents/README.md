# core/subagents/

The sub-agent system. It is a real Python package, imported as "from subagents import X" (about 70 import lines across the code and tests), so its files are kept flat on purpose.

## Files
- manager.py: starts and tracks sub-agent runs.
- factory.py: builds sub-agents. profile_pick.py: chooses the Chrome profile for a sub-agent.
- runner.py: the run loop. It finds the project root itself because it can be loaded by path.
- channel_web.py: the web channel to the model. fake.py: a scripted channel for offline tests.
- toolbox.py: the tools a sub-agent may use. It loads core/agent/tools.py by path.
- contracts.py: run and role contracts. It sets RUNS_DIR and ROLES_DIR from its own folder.
- prompts.py: sub-agent prompts (the main system prompt is in core/prompting/).
- isolation.py: private working copies for workers.
- browserpool.py: browser slots. orphans.py: cleans up leftover sub-agent Chromes.
- finishline.py: the short finish line shown when a parallel sub-agent ends.

## Folders
- roles/: role configs (explore.toml, worker.toml).
- runs/: run data (transcripts). Not code. It is left out of backups and compile checks.
- tests/: the subagent test suite.
