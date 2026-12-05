# core/adapters/

One adapter per web AI site. Each adapter holds the site-specific selectors and reply handling.

- __init__.py: the adapter registry and provider detection from a URL.
- base.py: the base interface every adapter implements.
- claude.py: claude.ai adapter.
- deepseek.py: DeepSeek chat adapter.
- gemini.py: Google AI Studio adapter.

To add a site: add a new adapter file here and register it in __init__.py.
