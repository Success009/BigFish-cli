# core/accounts/

- profile_ids.py: finds the Chrome data folder and reads profile info. No imports from the rest of the CLI. Used by 7 files.
- profiles.py: Chrome profile selection, built on session, tokens and profile_ids. Used by 6 files.
- tokens.py: per-account token ledger. Used by 10 files.

The Chrome data folder is paths.CHROME_SANDBOX_DIR (a folder literally named "~" in the project root, on purpose).
