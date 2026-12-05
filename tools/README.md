# tools/

- selfcheck.py: startup check run by start-agent. It compiles the code, runs the key tests and snapshots known_good/. Bypass with --skip-check.
- restore-known-good: roll the code back to the last snapshot in known_good/.
- run_tests.py: runs the main suite in tests/.
- tests/: the main test suite. The subagent tests live in core/subagents/tests/.
- known_good/: the last snapshot that passed the startup check.
- requirements.txt: Python packages the CLI needs.
