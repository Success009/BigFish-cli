
# adapters/__init__.py - Web Agent Adapter Registry
from typing import Dict, List, Optional
from adapters.base import BaseWebAdapter
from adapters.gemini import GeminiWebAdapter
from adapters.deepseek import DeepSeekWebAdapter
from adapters.claude import ClaudeWebAdapter

_ADAPTERS: Dict[str, BaseWebAdapter] = {
    "deepseek": DeepSeekWebAdapter(),
    "gemini": GeminiWebAdapter(),
    "claude": ClaudeWebAdapter(),
}

_PROVIDER_CYCLE = ["deepseek", "gemini", "claude"]

def get_adapter(name: Optional[str] = None) -> BaseWebAdapter:
    """Returns the adapter instance for the specified provider name, defaulting to deepseek."""
    if not name:
        return _ADAPTERS["deepseek"]
    name_clean = name.strip().lower()
    if name_clean in _ADAPTERS:
        return _ADAPTERS[name_clean]
    # Check aliases (supports single-letter shortcuts: d / g / c)
    if name_clean in ("d", "ds", "deep-seek"):
        return _ADAPTERS["deepseek"]
    if name_clean in ("g", "google", "ai_studio", "aistudio"):
        return _ADAPTERS["gemini"]
    if name_clean in ("c", "anthropic", "claude-ai", "claude.ai"):
        return _ADAPTERS["claude"]
    return _ADAPTERS.get(name_clean, _ADAPTERS["deepseek"])

def list_available_adapters() -> List[str]:
    """Returns list of registered adapter names."""
    return list(_ADAPTERS.keys())

def get_next_provider(current: str) -> str:
    """Returns the next provider in the switching cycle (deepseek -> gemini -> claude -> deepseek)."""
    cur = (current or "deepseek").strip().lower()
    if cur not in _PROVIDER_CYCLE:
        return _PROVIDER_CYCLE[0]
    idx = _PROVIDER_CYCLE.index(cur)
    return _PROVIDER_CYCLE[(idx + 1) % len(_PROVIDER_CYCLE)]

def detect_adapter_by_url(url: str) -> Optional[BaseWebAdapter]:
    """Inspects a URL and returns the matching adapter if recognized."""
    if not url:
        return None
    for adapter in _ADAPTERS.values():
        if adapter.is_matching_url(url):
            return adapter
    return None
def detect_provider_from_url(url: str) -> Optional[str]:
    """Returns the provider name whose domain_keywords match the URL, else None.

    Single source of truth for URL -> provider mapping. Adding a new adapter to
    _ADAPTERS (with domain_keywords) makes it automatically discoverable here,
    so no other module needs provider-specific URL sniffing.
    """
    if not url:
        return None
    url_lower = url.lower()
    for name, adapter in _ADAPTERS.items():
        try:
            if adapter.is_matching_url(url_lower):
                return name
        except Exception:
            continue
    return None

def infer_provider(data, default: str = "gemini") -> str:
    """Resolves the provider for a session dict OR a raw URL string.

    Order of precedence:
      1. An explicit ``provider`` field on a session dict.
      2. URL-based detection via each adapter's domain_keywords.
      3. ``default`` (kept as "gemini" for backward compatibility with
         legacy sessions that predate the provider field).

    This is the canonical helper every caller should use instead of the
    historical ``"deepseek" if "deepseek" in url else "gemini"`` pattern,
    which silently misclassified any newer provider (e.g. Claude).
    """
    if isinstance(data, dict):
        prov = data.get("provider")
        if prov:
            return prov
        url = data.get("url")
    else:
        url = data
    detected = detect_provider_from_url(url) if url else None
    return detected or default
__all__ = [
    "BaseWebAdapter",
    "GeminiWebAdapter",
    "DeepSeekWebAdapter",
    "ClaudeWebAdapter",
    "get_adapter",
    "get_next_provider",
    "list_available_adapters",
    "detect_adapter_by_url",
    "detect_provider_from_url",
    "infer_provider"
]
