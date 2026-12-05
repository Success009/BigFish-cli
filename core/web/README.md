# core/web/

Browser control and reply capture for the web AI sites.

- browser.py: the web agent controller. It drives the page, pastes prompts through an adapter and waits for the reply.
- chrome.py: starts Chrome with remote debugging on port 9222 and the project's Chrome data folder.
- cdp_stream.py: raw network capture of a streaming completion through CDP.
- raw_tap.py: read-only raw byte tap for reply-carrying requests, so replies can be decoded offline.
- timeline_reader.py: decoder for the claude.ai StreamTimeline (Connect envelopes and protobuf).
