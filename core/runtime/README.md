# core/runtime/

- config.py: load and save the CLI config file. Used by 2 files (ui.py, web/chrome.py).
- debuglog.py: compact rolling debug log, max 1000 lines, one file per instance. Used by 14 files (adapters, web, interface, subagents/channel_web).
