# core/agent/

Tool execution for the agent.

- tools.py: file and search tools, the scratchpad, and the guard around protected code folders (paths.PROTECTED_CODE_DIRS). Subagents load it by path (subagents/toolbox.py), so keep it in this folder.
- editor.py: the editing engine with three edit modes.
- executor.py: runs shell commands with flood control and pagination.
- jobs.py: background process manager.
- elevation.py: sudo and elevation prompts (split out of main.py).
- websearch.py: standalone deep web search through Gemini AI Studio browsers.
