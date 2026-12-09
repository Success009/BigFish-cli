Add a new web chat provider adapter to Big Fish and prove it with tests.

## When active
- No task text: one short line (skill understood, waiting), then stop.
- Task text: it names the provider. Build it. Ask only what the user alone knows (login, limits, page behaviour).

## Files
- core/adapters/NAME.py, a BaseWebAdapter subclass. Read base.py, then copy the closest of claude.py, gemini.py, deepseek.py.
- Register in core/adapters/__init__.py (_ADAPTERS, _PROVIDER_CYCLE). /model completion reads it. The d/g/c aliases are hard-coded in main.py and get_adapter.
- Tests: tools/test files named test_NAME.py in tools/tests. Run tools/run_tests.py and unittest discover -s core/subagents/tests -t .

## Must have
1. Free logged-in account only. Unique default_url and domain_keywords.
2. Prompt in by fill or JS insert. Never a Playwright click or bring_to_front (raises the window). Clipboard only as fallback.
3. Attachments: controller.attach_files uses the page file input. Wanted order: files first, prompt text last. browser.py pastes text first today, so check and fix.
4. Network capture: register_stream_listener fills live_payloads and stream_finished, parse_stream_payload returns the reply. Record a real stream with a probe first, keep a sample as a test fixture. DOM scrape is last resort.
5. Replies keep tags, quotes, newlines and code intact. Test with a real tagged reply.
6. Usage: set controller.last_sniffed_prompt_tokens if the site shows it. check_page_errors returns "RATE_LIMIT" only for a real limit banner or HTTP 429, never normal text (see claude.py false-positive note). Limits feed tokens.mark_rate_limited (core/accounts/tokens.py) and account switching.
7. get_current_profile_identity returns the account email or handle, so usage counts per account.
8. wait_for_chat_ready, is_generating, stop_generation, new chat, extract_prompt_id (for /resume).
9. Works as a sub-agent channel (core/subagents/channel_web.py) on many accounts at once.

## Check
- Offline tests with fake page and payload fixtures: parse, errors, registry, URL. Then one live turn by hand.
- Report what only the live run can prove. Do not touch other adapters.
