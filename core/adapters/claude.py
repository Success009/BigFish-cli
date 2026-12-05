
# adapters/claude.py - Claude.ai Web Adapter for bigfish-claud
#
# Targets https://claude.ai/new using Playwright CDP. Claude.ai's composer is a
# ProseMirror contenteditable (not a <textarea>), so prompt delivery uses the
# clipboard path (same technique as the Gemini adapter) with a DOM fallback.
#
# Streaming capture: claude.ai emits SSE chunks over
#   /api/organizations/<org>/chat_conversations/<conv>/completion
# with payloads that have shifted formats across releases. The parser below
# handles the common shapes:
#   {"type":"completion","completion":"..."}                 (legacy)
#   {"type":"content_block_delta","delta":{"type":"text_delta","text":"..."}}
#   {"completion":"..."}                                     (bare)
#   {"delta":{"text":"..."}}
# UI extraction is the high-fidelity fallback.

import os
import re
import json
import time
import subprocess
from typing import Optional, List, Tuple

from adapters.base import BaseWebAdapter
import debuglog as dlog
from parser import strip_model_thoughts, is_pure_thought_text


# ---------------------------------------------------------------------------
# Stream payload parsing
# ---------------------------------------------------------------------------

def _iter_sse_data_lines(payload_text: str):
    """Yields the `data:` payload strings from an SSE body."""
    if not payload_text:
        return
    for line in payload_text.splitlines():
        line = line.strip()
        if not line or not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if not data_str or data_str == "[DONE]":
            continue
        yield data_str


def parse_claude_sse_payload(payload_text: str) -> str:
    """
    Extracts concatenated assistant text from a Claude SSE body.
    Tolerates partial/truncated JSON chunks by falling back to a regex scan.
    """
    if not payload_text:
        return ""

    pieces: List[str] = []
    for data_str in _iter_sse_data_lines(payload_text):
        try:
            chunk = json.loads(data_str)
        except Exception:
            # Regex fallback for partial / non-standard chunks
            for key in ("completion", "text"):
                for m in re.findall(r'"%s"\s*:\s*"((?:\\.|[^"\\])*)"' % key, data_str):
                    try:
                        pieces.append(json.loads('"%s"' % m))
                    except Exception:
                        pieces.append(m)
            continue

        # 1. Legacy simple completion chunks
        comp = chunk.get("completion")
        if isinstance(comp, str) and comp:
            pieces.append(comp)

        # 2. Modern content_block_delta
        delta = chunk.get("delta")
        if isinstance(delta, dict):
            t = delta.get("text")
            if isinstance(t, str) and t:
                pieces.append(t)

        # 3. content_block / message blocks
        cb = chunk.get("content_block")
        if isinstance(cb, dict):
            t = cb.get("text")
            if isinstance(t, str) and t:
                pieces.append(t)

        msg = chunk.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("content"), list):
            for block in msg["content"]:
                if isinstance(block, dict):
                    t = block.get("text")
                    if isinstance(t, str) and t:
                        pieces.append(t)

    return "".join(pieces).strip()


# ---------------------------------------------------------------------------
# Response cleaning helpers (mirrors gemini.py semantics)
# ---------------------------------------------------------------------------

def find_genuine_response_start(text: str) -> Optional[int]:
    """Finds the first genuine <command> / <message> block, skipping thought quotes."""
    if not text:
        return None
    candidates: List[int] = []

    for m in re.finditer(r'<(?:command|execute_tool|call_to_tool|tool_call|call)\b[^>]*>([\s\S]*?)(?:</(?:command|execute_tool|call_to_tool|tool_call|call)>|$)', text, re.IGNORECASE):
        if re.search(r'<(?:tool_name|name|tool_call_name)\b', m.group(1), re.IGNORECASE):
            candidates.append(m.start())
            break

    for m in re.finditer(r'<(?:message|talk_to_user|msg|explanation)\b[^>]*>([\s\S]*?)(?:</(?:message|talk_to_user|msg|explanation)>|$)', text, re.IGNORECASE):
        content = m.group(1).strip()
        if not is_pure_thought_text(content):
            candidates.append(m.start())
            break

    return min(candidates) if candidates else None


_NEW_TAG_NAMES = ("say", "sh", "write", "edit", "read", "ls", "cd", "rm", "mv", "grep",
                  "web", "bg_start", "bg_list", "bg_stop", "confirm")


def _cut_to_first_tag(text):
    """Drop a UI preamble (thought summaries and similar) in front of the first line that
    starts with a new-format tag. No such line: return the text unchanged."""
    lt = chr(60)
    pat = re.compile("^" + lt + "(" + "|".join(_NEW_TAG_NAMES) + r")(?::[A-Za-z0-9_]+)?(?=[ \t/" + chr(62) + "])", re.MULTILINE)
    m = pat.search(text)
    if m and m.start() > 0:
        return text[m.start():]
    return text


def clean_claude_payload(text):
    """New-format-safe cleaner. Never cuts text based on old tag names.
    Drops NULs, removes explicit thought blocks, strips a trailing done marker."""
    if not text:
        return ""
    text = text.replace(chr(0), "")
    lt = chr(60)
    thought_re = (lt + r"(thought|thinking|think|reasoning|reflection|internal|antthinking|thought_process)(?:\s[^" + chr(62) + r"]*)?" + chr(62)
                  + r"[\s\S]*?" + lt + r"/\1\s*" + chr(62))
    text = re.sub(thought_re, "", text, flags=re.IGNORECASE)
    text = _cut_to_first_tag(text)
    text = re.sub(r"\s*__DONE__\s*$", "", text, flags=re.IGNORECASE)
    text = text.rstrip()
    lt, gt, sl = chr(60), chr(62), chr(47)
    rows = text.split(chr(10))
    for k in range(len(rows) - 1, max(len(rows) - 5, -1), -1):
        r = rows[k]
        if not r.startswith(lt):
            continue
        if r.startswith(lt + sl):
            cut = r.find(gt) + 1
        elif r.rfind(lt + sl) > 0:
            cut = r.find(gt, r.rfind(lt + sl)) + 1
        elif sl + gt in r:
            cut = r.find(sl + gt) + 2
        else:
            break
        if cut > 0:
            text = chr(10).join(rows[:k] + [r[:cut]])
        break
    cleaned = text.strip()
    if is_pure_thought_text(cleaned):
        return ""
    return cleaned


def _legacy_clean_claude_payload(text: str) -> str:
    """
    Trims Claude's response to genuine XML region, strips trailing noise after the
    last closing tag, and drops any stray __DONE__ from outside the XML region.
    """
    if not text:
        return ""
    text = text.replace('\x00', '')

    # Remove explicit thought blocks if present
    text = re.sub(
        r'<(?:thought|thinking|think|reasoning|reflection|internal|antthinking|thought_process)(?:\s+[^>]*)?>[\s\S]*?</(?:thought|thinking|think|reasoning|reflection|internal|antthinking|thought_process)>',
        '', text, flags=re.IGNORECASE
    )

    start_pos = find_genuine_response_start(text)
    if start_pos is not None:
        text = text[start_pos:]
    else:
        text = strip_model_thoughts(text)

    closing_tags = list(re.finditer(
        r'</(?:message|talk_to_user|msg|explanation|command|execute_tool|call_to_tool|tool_call|call|tool_tool|tool)>',
        text, re.IGNORECASE
    ))
    if closing_tags:
        last_close = closing_tags[-1]
        trailing_part = text[last_close.end():]
        if re.search(r'\b(?:__done__|done)\b', trailing_part, re.IGNORECASE) or len(trailing_part.strip()) > 0:
            text = text[:last_close.end()].strip()
    else:
        if '__done__' in text.lower():
            done_idx = text.lower().rfind('__done__')
            text = text[:done_idx].strip()
        elif re.search(r'\n\s*done\s*$', text, re.IGNORECASE):
            text = re.sub(r'\n\s*done\s*$', '', text, flags=re.IGNORECASE).strip()

    cleaned = text.strip()
    if is_pure_thought_text(cleaned):
        return ""
    return cleaned


# ---------------------------------------------------------------------------
# Hard-wrap reflow (Claude emits prose pre-wrapped at a fixed column width)
# ---------------------------------------------------------------------------
# Claude.ai streams assistant prose already wrapped to ~80-100 column lines,
# with single '\n' between them. Gemini/DeepSeek do not do this. If we pass
# those raw newlines into Rich Markdown, every wrapped line renders as its own
# hard break and the paragraph looks like an unreadable mid-word-cut slab.
#
# We rejoin ONLY runs of consecutive prose lines that appear to be hard-wrapped,
# while leaving code fences, lists, headings, tables, blockquotes and genuine
# single-line/paragraph breaks completely untouched.

_STRUCTURAL_LINE_RE = re.compile(
    r'^\s*(?:'
    r'#{1,6}\s'          # ATX headings
    r'|[-*+]\s'          # bullet lists
    r'|\d+[.)]\s'        # numbered lists
    r'|>\s?'             # blockquote
    r'|\|'               # table row
    r'|(?:[-*_]\s*){3,}$'  # horizontal rule
    r')'
)

# A prose line "reaches the wrap boundary" if it is at least this long. Claude's
# wrapping produces lines close to the composer width; anything shorter is most
# likely an intentional short line (a label, a one-word answer, etc.).
_WRAP_MIN_LEN = 50


def _looks_hard_wrapped(run):
    """Heuristic: is this run of consecutive non-blank prose lines hard-wrapped?"""
    if len(run) < 2:
        return False
    long_lines = sum(1 for ln in run if len(ln.strip()) >= _WRAP_MIN_LEN)
    # Require that the majority of lines actually reach the wrap boundary.
    return long_lines >= max(1, (len(run) + 1) // 2)


def _join_wrapped(run):
    """Join a wrapped prose run into a single logical line."""
    buf = run[0].strip()
    for nxt in run[1:]:
        nxt_s = nxt.strip()
        # Re-assemble hyphenated word breaks: "configu-" + "ration" -> "configuration"
        if (len(buf) >= 2 and buf.endswith('-')
                and buf[-2].isalnum() and nxt_s[:1].isalnum()):
            buf = buf[:-1] + nxt_s
        else:
            buf = buf + ' ' + nxt_s
    return buf


def _dedupe_ui(t):
    try:
        if not t:
            return t
        n = lambda s: chr(32).join(s.translate({8217: 39, 8216: 39, 8220: 34, 8221: 34}).split())
        ps = [x for x in t.strip().split(chr(10) * 2) if x.strip()]
        keep = [x for i, x in enumerate(ps) if not (len(n(x)) > 15 and any(n(y).startswith(n(x)) for y in ps[i + 1:]))]
        return (chr(10) * 2).join(keep)
    except Exception:
        return t

def reflow_wrapped_prose(text):
    """
    Rejoin Claude's fixed-width wrapped prose into natural paragraphs.

    - Code fences (``` ... ```) are copied verbatim.
    - Lines starting with Markdown structure (headings, lists, tables, quotes,
      rules) are preserved exactly.
    - Blank lines are preserved as paragraph separators.
    - Only contiguous runs of long prose lines are merged.
    """
    if not text:
        return text

    lines = text.split('\n')
    out = []
    run = []
    in_fence = False

    def flush():
        nonlocal run
        if not run:
            return
        if _looks_hard_wrapped(run):
            out.append(_join_wrapped(run))
        else:
            out.extend(run)
        run = []

    for line in lines:
        stripped = line.strip()

        if stripped.startswith('```'):
            flush()
            out.append(line)
            in_fence = not in_fence
            continue

        if in_fence:
            out.append(line)
            continue

        if not stripped:
            flush()
            out.append(line)
            continue

        if _STRUCTURAL_LINE_RE.match(line):
            flush()
            out.append(line)
            continue

        run.append(line)

    flush()
    return '\n'.join(out)


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------

class ClaudeWebAdapter(BaseWebAdapter):
    """
    Adapter for https://claude.ai (Anthropic Claude web chat).
    Single-model target: this adapter is the only active provider in bigfish-claud.
    """
    name = "claude"
    display_name = "Claude"
    default_url = "https://claude.ai/new"
    domain_keywords = ("claude.ai", "claude.com")

    # -- URL / session helpers ------------------------------------------------

    def extract_prompt_id(self, url: str) -> Optional[str]:
        # Claude conversation URLs: https://claude.ai/chat/<uuid>
        if url and "/chat/" in url:
            parts = url.split("/chat/")[-1].split("?")[0].split("/")
            return parts[0] if parts and parts[0] else None
        return None

    # -- Composer discovery ---------------------------------------------------

    _COMPOSER_SELECTORS = [
        'div[contenteditable="true"].ProseMirror',
        'div[contenteditable="true"][data-testid="chat-input"]',
        'fieldset div[contenteditable="true"]',
        'div[contenteditable="true"][role="textbox"]',
        'div[contenteditable="true"]',
        'textarea[placeholder*="Claude" i]',
        'textarea',
    ]

    def wait_for_chat_ready(self, page, timeout: int = 60000) -> bool:
        start = time.time()
        timeout_sec = timeout / 1000.0 if timeout > 1000 else timeout

        js_ready_check = """() => {
            const sels = [
              'div[contenteditable="true"].ProseMirror',
              'div[contenteditable="true"][data-testid="chat-input"]',
              'fieldset div[contenteditable="true"]',
              'div[contenteditable="true"][role="textbox"]',
              'div[contenteditable="true"]',
              'textarea[placeholder*="Claude" i]'
            ];
            for (const s of sels) {
              const el = document.querySelector(s);
              if (!el) continue;
              if (el.disabled || el.readOnly) continue;
              const r = el.getBoundingClientRect();
              if (r.width > 0 && r.height > 0) return true;
            }
            return false;
        }"""

        js_check_login = """() => {
            const text = (document.body && document.body.innerText) || '';
            return (
              text.includes('Sign in to Claude') ||
              text.includes('Continue with Google') ||
              text.includes('Log in to Claude') ||
              /\\bLog in\\b/.test(text) && /\\bSign up\\b/.test(text)
            );
        }"""

        while (time.time() - start) < timeout_sec:
            try:
                if page and not page.is_closed() and page.evaluate(js_ready_check):
                    return True
                if page and not page.is_closed() and page.evaluate(js_check_login):
                    print("[Claude] \u26a0\ufe0f Claude session requires login. Please log in to your account in Chrome.")
                    # Give the user time to log in
                    time.sleep(2)
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def get_chat_box(self, page):
        for sel in self._COMPOSER_SELECTORS:
            loc = page.locator(sel).last
            try:
                if loc.count() > 0:
                    return loc
            except Exception:
                pass
        return page.locator('div[contenteditable="true"]').last

    def scroll_chat_to_bottom(self, page) -> None:
        try:
            page.evaluate("""() => {
                const candidates = [
                  '[data-testid="chat-scroll-container"]',
                  'div.overflow-y-auto',
                  'main'
                ];
                for (const s of candidates) {
                  const el = document.querySelector(s);
                  if (el && el.scrollHeight > el.clientHeight) {
                    el.scrollTop = el.scrollHeight;
                  }
                }
                window.scrollTo(0, document.body.scrollHeight);
            }""")
        except Exception:
            pass

    # -- Prompt delivery ------------------------------------------------------

    def _set_clipboard(self, text: str):
        try:
            import pyperclip
            pyperclip.copy(text)
            return True
        except Exception:
            pass
        if os.name != 'nt':
            try:
                p = subprocess.Popen(['xclip', '-selection', 'clipboard'], stdin=subprocess.PIPE)
                p.communicate(text.encode('utf-8'))
                return True
            except FileNotFoundError:
                try:
                    p = subprocess.Popen(['xsel', '--clipboard', '--input'], stdin=subprocess.PIPE)
                    p.communicate(text.encode('utf-8'))
                    return True
                except FileNotFoundError:
                    pass
        return False


    # -- Paste helpers --------------------------------------------------------

    def _count_attachments(self, page) -> int:
        """Counts document/attachment chips currently attached to the composer."""
        js = """() => {
            const sels = [
              '[data-testid="file-thumbnail"]',
              '[data-testid="attachment"]',
              'div[data-testid*="attachment" i]',
              'div[class*="attachment" i]',
            ];
            let n = 0;
            for (const s of sels) {
              try { n += document.querySelectorAll(s).length; } catch (e) {}
            }
            return n;
        }"""
        try:
            return int(page.evaluate(js) or 0)
        except Exception:
            return 0

    def _clear_composer(self, page, chat_box) -> None:
        """
        Clears BOTH inline text and any document/attachment chips.

        Fast path: if the composer is already empty (no text, no chips) this is a
        no-op with a single cheap probe - the common case, so we don't pay ~0.5s
        of sleeps every turn. Only when content is present do we clear it.
        """
        # Cheap single probe first: is there anything to clear at all?
        try:
            has_text = bool((chat_box.inner_text() or "").strip())
        except Exception:
            has_text = True  # be conservative if probe fails
        # Only chips the CLI itself created (large-paste chips) are cleared; files the
        # user or the CLI attached on purpose are left alone.
        has_chips = bool(getattr(self, "_own_chip", False)) and self._count_attachments(page) > 0
        if not has_text and not has_chips:
            return

        try:
            chat_box.click(force=True)
        except Exception:
            pass
        time.sleep(0.08)
        try:
            page.keyboard.press("Control+a")
            page.keyboard.press("Delete")
        except Exception:
            pass

        # Remove any attachment chips via their remove buttons.
        for _ in range(6 if has_chips else 0):
            if self._count_attachments(page) == 0:
                break
            js_remove = """() => {
                const btns = Array.from(document.querySelectorAll(
                    'button[aria-label*="Remove" i], button[aria-label*="Delete" i], button[aria-label*="Close" i]'
                ));
                for (const b of btns) {
                    const r = b.getBoundingClientRect();
                    if (r.width > 0 && r.height > 0) { b.click(); return true; }
                }
                return false;
            }"""
            try:
                removed = bool(page.evaluate(js_remove))
            except Exception:
                removed = False
            if not removed:
                break
            time.sleep(0.1)

        self._own_chip = False
        if has_chips and self._count_attachments(page) > 0:
            try:
                page.keyboard.press("Control+z")
            except Exception:
                pass

    def _wait_for_paste_landed(self, page, chat_box, required_len: int, timeout: float = 6.0) -> bool:
        """
        Waits until the paste has visibly landed in EITHER form:
          - inline text in the composer (small payloads), OR
          - an attachment/"Pasted content" chip near the composer (large payloads).

        Claude natively converts large clipboard pastes into a document chip while
        leaving the textbox empty. That is a legitimate, expected success state
        (it looks exactly like a human pasting a file), so we treat it as success
        and NEVER paste again on top of it.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                inline_len = len((chat_box.inner_text() or "").strip())
                if inline_len >= required_len:
                    return True
            except Exception:
                pass
            try:
                if self._count_attachments(page) > 0:
                    return True
            except Exception:
                pass
            time.sleep(0.2)
        # Final check
        try:
            if len((chat_box.inner_text() or "").strip()) >= required_len:
                return True
        except Exception:
            pass
        try:
            return self._count_attachments(page) > 0
        except Exception:
            return False

    def _inject_inline(self, page, text: str) -> bool:
        """
        Fast inline injection into the ProseMirror composer (mirrors DeepSeek's
        DOM-injection approach). Sets the selection to the full composer contents
        so insertText REPLACES, then dispatches an input event so the editor's
        state syncs. Returns True if the DOM reports the text is present.
        """
        js = """(text) => {
            const el = document.querySelector('div[contenteditable="true"].ProseMirror') ||
                       document.querySelector('div[contenteditable="true"][data-testid="chat-input"]') ||
                       document.querySelector('div[contenteditable="true"]');
            if (!el) return false;
            el.focus({ preventScroll: true });
            const sel = window.getSelection();
            const range = document.createRange();
            range.selectNodeContents(el);
            sel.removeAllRanges();
            sel.addRange(range);
            let ok = false;
            try { ok = document.execCommand('insertText', false, text); } catch (e) { ok = false; }
            if (!ok) { el.innerText = text; }
            el.dispatchEvent(new InputEvent('input', { bubbles: true }));
            return (el.innerText || '').length > 0;
        }"""
        try:
            return bool(page.evaluate(js, text))
        except Exception:
            return False

    def _send_enabled(self, page) -> bool:
        """True if the send button looks enabled (i.e. Claude accepted the input)."""
        js = """() => {
            const sels = [
                'button[aria-label="Send message"]',
                'button[aria-label="Send Message"]',
                'button[data-testid="chat-input-send"]',
                'button[data-testid="send-button"]'
            ];
            for (const s of sels) {
                const b = document.querySelector(s);
                if (b && !b.classList.contains('sr-only') && b.offsetParent !== null) {
                    const ariaDisabled = b.getAttribute('aria-disabled') === 'true';
                    return !b.disabled && !ariaDisabled;
                }
            }
            return false;
        }"""
        try:
            return bool(page.evaluate(js))
        except Exception:
            return False

    def paste_prompt(self, page, prompt_text: str, turn_marker: Optional[str] = None) -> bool:
        """
        Injects the prompt into Claude's ProseMirror composer, optimized for speed.

        Strategy (fastest first):
          1. If the composer is already empty, skip clearing entirely.
          2. DOM-inject inline via execCommand('insertText') - instant, no clipboard,
             no sleeps (same approach DeepSeek uses, adapted for ProseMirror).
          3. Verify the injection registered (text present and, if visible, the send
             button enabled). If it did, return immediately.
          4. Fallback: single native clipboard paste (Ctrl+V). If Claude converts a
             large paste into a "Pasted content" chip, that is treated as success.

        We paste/inject exactly once per strategy and never append on existing content.
        """
        chat_box = self.get_chat_box(page)

        try:
            _tc = getattr(self, "_timeline_cap", None)
            if _tc is not None:
                _tc.mark()
        except Exception:
            pass
        # 1. Clear only if needed (no-op and no sleeps when already empty).
        self._clear_composer(page, chat_box)

        # 2. Fast DOM injection.
        if self._inject_inline(page, prompt_text):
            # Brief settle for the editor state to sync, then verify.
            time.sleep(0.05)
            try:
                has_text = len((chat_box.inner_text() or "").strip()) > 0
            except Exception:
                has_text = True
            if has_text and (self._send_enabled(page) or not self._is_send_button_present(page)):
                return True
            # Text present but send still disabled - give it one more short beat.
            time.sleep(0.15)
            if self._send_enabled(page):
                return True

        # 3. Fallback: one native paste.
        chips_before = self._count_attachments(page)
        if not self._set_clipboard(prompt_text):
            return False
        try:
            chat_box.click(force=True)
            page.keyboard.press("Control+v")
        except Exception:
            return False

        expected_len = len(prompt_text.strip())
        required_len = max(5, min(100, expected_len // 2))
        landed = self._wait_for_paste_landed(page, chat_box, required_len, timeout=4.0)
        if landed and self._count_attachments(page) > chips_before:
            self._own_chip = True
        return landed

    def _is_send_button_present(self, page) -> bool:
        js = """() => {
            const sels = [
                'button[aria-label="Send message"]',
                'button[aria-label="Send Message"]',
                'button[data-testid="chat-input-send"]',
                'button[data-testid="send-button"]'
            ];
            for (const s of sels) {
                const b = document.querySelector(s);
                if (b && !b.classList.contains('sr-only') && b.offsetParent !== null) return true;
            }
            return false;
        }"""
        try:
            return bool(page.evaluate(js))
        except Exception:
            return False

    def _wait_for_composer_text(self, chat_box, required_len: int, timeout: float = 5.0) -> bool:
        """
        Polls the composer until it holds at least `required_len` characters.

        Large inline inserts can take a moment to render into the DOM; a single
        instantaneous check was the original root cause of the double-paste bug.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if len((chat_box.inner_text() or "").strip()) >= required_len:
                    return True
            except Exception:
                pass
            time.sleep(0.25)
        try:
            return len((chat_box.inner_text() or "").strip()) >= required_len
        except Exception:
            return False

    def trigger_submit(self, page) -> bool:
        js_click_send = """() => {
            const selectors = [
              'button[data-testid="chat-input-send"]',
              'button[aria-label="Send message"]',
              'button[aria-label="Send Message"]',
              'button[data-testid="send-button"]',
              'button[type="submit"]'
            ];
            for (const s of selectors) {
              const btn = document.querySelector(s);
              if (btn && !btn.disabled && !btn.classList.contains('sr-only') && btn.offsetParent !== null) {
                const ariaDisabled = btn.getAttribute('aria-disabled') === 'true';
                if (!ariaDisabled) {
                  btn.click();
                  return true;
                }
              }
            }
            return false;
        }"""
        try:
            if page.evaluate(js_click_send):
                return True
        except Exception:
            pass

        # Fallback: keyboard submit
        try:
            chat_box = self.get_chat_box(page)
            chat_box.click(force=True)
            time.sleep(0.1)
            page.keyboard.press("Enter")
            return True
        except Exception:
            pass
        return False

    # -- Generation status ----------------------------------------------------

    def get_prompt_addendum(self) -> str:
        """
        Claude-only hardening. The generic SYSTEM_PROMPT is not enough: Claude.ai
        keeps trying to use its native tool/agent format (JSON function calls,
        antml:invoke, <function_calls>, DSML, its own sandbox). This addendum is
        appended ONLY for the Claude adapter; Gemini and DeepSeek prompts are
        untouched.
        """
        return (
            "\n\n"
            "══════════════════════\n"
            "CLAUDE FORMAT OVERRIDE — READ BEFORE ANSWERING\n"
            "══════════════════════\n"
            "You are driving a custom CLI harness. You have NO native tools, NO "
            "function-calling, NO sandbox, and NO built-in code execution here.\n"
            "- Do NOT emit JSON function calls or tool-call objects.\n"
            "- Do NOT emit antml:invoke, <function_calls>, <function_results>, or "
            "any proprietary tool block.\n"
            "- Do NOT use your own file/terminal capabilities or pretend to.\n"
            "The ONLY valid action format is the tag format defined earlier in this prompt: "
            "say text goes in say tags, and each action is one tool tag (sh, write, edit, read, "
            "ls, cd, rm, mv, grep, web, bg_start, bg_list, bg_stop, confirm). "
            "Every tag starts at the beginning of a line. Stop after your last tag.\n"
        )

    def is_generating(self, page) -> bool:
        js_check = """() => {
            const isVisible = (el) => {
                if (!el || el.disabled) return false;
                if (el.classList.contains('sr-only')) return false;
                const ariaLabel = (el.getAttribute('aria-label') || '').trim();
                if (ariaLabel.toLowerCase().startsWith('show message actions')) return false;
                const r = el.getBoundingClientRect();
                return r.width > 10 && r.height > 10;
            };

            // 1. Explicit stop button
            const stopSels = [
              'button[aria-label="Stop Response"]',
              'button[aria-label="Stop response"]',
              'button[aria-label="Stop generating"]',
              'button[aria-label="Stop Generating"]',
              'button[aria-label="Stop stream"]',
              'button[aria-label="Stop"]',
              'button[data-testid="stop-button"]',
              'button[data-testid="chat-input-stop"]'
            ];
            for (const s of stopSels) {
                const b = document.querySelector(s);
                if (isVisible(b)) return true;
            }

            // Also check for explicit stop label, excluding message-action accessibility buttons
            const allBtns = document.querySelectorAll('button[aria-label]');
            for (const b of allBtns) {
                const label = (b.getAttribute('aria-label') || '').trim();
                if (/^Stop(\\s+(Response|response|generating|Generating|stream|Stream))?$/i.test(label)) {
                    if (isVisible(b)) return true;
                }
            }

            // 2. Streaming markers on the message container
            if (document.querySelector('[data-is-streaming="true"]')) return true;
            if (document.querySelector('div.font-claude-message[data-is-streaming="true"]')) return true;
            if (document.querySelector('div[data-testid="assistant-message"][data-is-streaming="true"]')) return true;

            return false;
        }"""
        try:
            return bool(page.evaluate(js_check))
        except Exception:
            return False

    def stop_generation(self, page) -> bool:
        js_click = """() => {
            const isVisible = (el) => {
                if (!el || el.disabled) return false;
                if (el.classList.contains('sr-only')) return false;
                const ariaLabel = (el.getAttribute('aria-label') || '').trim();
                if (ariaLabel.toLowerCase().startsWith('show message actions')) return false;
                const r = el.getBoundingClientRect();
                return r.width > 10 && r.height > 10;
            };

            const sels = [
              'button[aria-label="Stop Response"]',
              'button[aria-label="Stop response"]',
              'button[aria-label="Stop generating"]',
              'button[aria-label="Stop Generating"]',
              'button[aria-label="Stop stream"]',
              'button[aria-label="Stop"]',
              'button[data-testid="stop-button"]',
              'button[data-testid="chat-input-stop"]'
            ];
            for (const s of sels) {
              const btn = document.querySelector(s);
              if (isVisible(btn)) {
                btn.click();
                return true;
              }
            }
            const allBtns = document.querySelectorAll('button[aria-label]');
            for (const b of allBtns) {
                const label = (b.getAttribute('aria-label') || '').trim();
                if (/^Stop(\\s+(Response|response|generating|Generating|stream|Stream))?$/i.test(label)) {
                    if (isVisible(b)) {
                        b.click();
                        return true;
                    }
                }
            }
            return false;
        }"""
        try:
            return bool(page.evaluate(js_click))
        except Exception:
            return False

    # -- Network sniffing -----------------------------------------------------

    # Faster poll cadence than the global default (0.5s). Claude's completion
    # can end abruptly, so a tighter loop notices it sooner. Read by browser.py
    # via getattr(self.adapter, "poll_interval", 0.5) - other providers are
    # unaffected and keep their existing cadence.
    poll_interval = 0.15
    # When a rate notice is seen but auto-transfer is disabled, keep
    # polling for the response instead of aborting the turn. Claude's
    # generation is often just slow, not throttled.
    prefers_wait_on_rate_limit = True

    def register_stream_listener(self, page, controller) -> None:
        """
        Attaches listeners to claude.ai's completion SSE endpoint.

        Mirrors the Gemini/DeepSeek listener contract: captures the streaming
        response AND flips `stream_finished` on requestfinished/requestfailed.
        Without the finished/failed handlers Claude never reported completion,
        so the monitor loop always burned its 3s grace window - the main source
        of perceived slowness.
        """
        controller.captured_responses = []
        controller.live_payloads = []
        controller.cdp_captured = False
        controller.rate_status = None
        controller.stream_finished = False

        # Only the actual completion SSE endpoint is the generation stream.
        # Previously this also matched "chat_conversations"/"chat_messages", which
        # swept up history GETs and non-stream JSON, corrupting parsing.
        CLAUDE_STREAM_HINTS = ("/completion",)

        def _is_generation_url(url: str) -> bool:
            url_lower = (url or "").lower()
            return all(h in url_lower for h in ("/chat_conversations/", "/completion"))

        def response_handler(response):
            try:
                if not _is_generation_url(response.url):
                    return
                if response.status not in (200, 206):
                    dlog.log("CLAUDE", f"completion non-OK status={response.status} url={response.url[:60]}")
                    return
                try:
                    if response.request.method != "POST":
                        return
                except Exception:
                    pass
                controller.captured_responses.append(response)
                controller.stream_finished = False
                dlog.log("CLAUDE", f"captured url={response.url[:60]} status={response.status}")
            except Exception:
                pass

        def request_finished_handler(request):
            try:
                if _is_generation_url(request.url):
                    controller.stream_finished = True
                    dlog.log("CLAUDE", f"request finished url={request.url[:60]}")
                    # Read the SSE body NOW, while Chrome still holds it. Reading it
                    # later in the poll loop fails with "No data found for resource",
                    # which forced the lossy innerText fallback.
                    try:
                        if request.method == "POST" and not getattr(controller, "cdp_captured", False):
                            dlog.log("CLAUDE", "BLOCKING request.response() start")
                            _resp = request.response()
                            dlog.log("CLAUDE", "BLOCKING request.response() done")
                            if _resp is not None and _resp.status in (200, 206):
                                dlog.log("CLAUDE", "BLOCKING response.text() start")
                                _body = _resp.text()
                                dlog.log("CLAUDE", "BLOCKING response.text() done")
                                if _body:
                                    if not hasattr(controller, "live_payloads"):
                                        controller.live_payloads = []
                                    controller.live_payloads.append(_body)
                                    dlog.log("CLAUDE", f"live body captured ({len(_body)} chars)")
                    except Exception as _e:
                        dlog.log("CLAUDE", f"live body read failed: {_e}")
            except Exception:
                pass

        def request_failed_handler(request):
            try:
                if _is_generation_url(request.url):
                    controller.stream_finished = True
                    dlog.log("CLAUDE", f"request FAILED url={request.url[:60]}")
            except Exception:
                pass

        # Raw packet capture via CDP: pushes every chunk while it streams, so the
        # body survives even when Chrome later flags the request as failed.
        def _cdp_payload(text, ok):
            if not hasattr(controller, "live_payloads"):
                controller.live_payloads = []
            controller.cdp_captured = True
            controller.live_payloads.append(text)
            dlog.log("CLAUDE", "cdp body captured (" + str(len(text)) + " chars, ok=" + str(ok) + ")")

        def _cdp_status(status):
            try:
                if status and int(status) >= 400:
                    controller.rate_status = int(status)
                    dlog.log("CLAUDE", "completion http status " + str(status))
            except Exception:
                pass

        try:
            old_cap = getattr(controller, "_cdp_capture", None)
            if old_cap is not None:
                old_cap.detach()
            from cdp_stream import CdpStreamCapture
            def _cdp_meta():
                try:
                    return {"provider": "claude", "page_url": page.url}
                except Exception:
                    return {"provider": "claude"}
            cap = CdpStreamCapture(page, _is_generation_url, _cdp_payload, _cdp_status, _cdp_meta)
            if cap.attach():
                controller._cdp_capture = cap
        except Exception as _ce:
            dlog.log("CLAUDE", "cdp attach failed: " + str(_ce))

        page.on("response", response_handler)
        page.on("requestfinished", request_finished_handler)
        page.on("requestfailed", request_failed_handler)
        dlog.log("CLAUDE", "stream listener attached (response+finished+failed)")
        try:
            _old_tap = getattr(controller, "_raw_tap", None)
            if _old_tap is not None:
                _old_tap.detach()
            # raw tap disabled: write-only debug tap whose blocking send() inside a listener failed every turn
            pass
        except Exception as _te:
            dlog.log("TAP", "hook failed: " + str(_te))
        try:
            _old_tl = getattr(self, "_timeline_cap", None)
            if _old_tl is not None:
                _old_tl.detach()
            from timeline_reader import TimelineCapture
            _tl = TimelineCapture(page, controller)
            if _tl.attach():
                self._timeline_cap = _tl
        except Exception as _tle:
            dlog.log("TL", "hook failed: " + str(_tle))

    def parse_stream_payload(self, raw_payload: str) -> str:
        try:
            from timeline_reader import SENTINEL
            if raw_payload == SENTINEL:
                _cap = getattr(self, "_timeline_cap", None)
                if _cap:
                    _cap.wait_quiet()
                return (_cap.reply() if _cap else "").strip()
        except Exception:
            pass
        return parse_claude_sse_payload(raw_payload)

    def clean_payload(self, text: str) -> str:
        return clean_claude_payload(text)

    def post_process_message(self, text: str) -> str:
        """Claude streams prose hard-wrapped to a fixed column width. Rejoin those
        wrapped runs so Rich Markdown renders real paragraphs instead of mid-word
        line breaks. Code fences and Markdown structure are preserved verbatim.
        Gemini/DeepSeek do not override this hook and are unaffected."""
        return reflow_wrapped_prose(text)

    def find_response_start(self, text: str) -> Optional[int]:
        return find_genuine_response_start(text)

    def is_pure_thought(self, text: str) -> bool:
        try:
            return is_pure_thought_text(text)
        except Exception:
            return False

    # -- UI fallback extraction ----------------------------------------------

    def extract_ui_response(self, page, turn_marker: str) -> str:
        """
        High-fidelity DOM fallback: reads the newest assistant message container.
        Claude's assistant messages render with `.font-claude-message` and/or
        `[data-testid="chat-message"]` blocks. We select the last one that contains
        the turn_marker OR the last assistant message overall.
        """
        js_extract = """(marker) => {
            // Gather all candidate assistant message nodes, newest last.
            const nodes = Array.from(document.querySelectorAll(
              '.font-claude-message, div[data-is-streaming], ' +
              'div[data-testid="chat-message"], div[data-testid="assistant-message"]'
            ));

            if (!nodes.length) {
                // Fallback: any prose block near bottom
                const prose = Array.from(document.querySelectorAll('.prose'));
                if (prose.length) {
                    return prose[prose.length - 1].innerText || "";
                }
                return "";
            }

            const getText = (node) => {
                if (!node) return "";
                const clone = node.cloneNode(true);
                clone.querySelectorAll('.sr-only, button').forEach(el => el.remove());
                return (clone.innerText || "").trim();
            };

            // If marker is present in one of them, prefer the LAST that contains it.
            if (marker) {
                for (let i = nodes.length - 1; i >= 0; i--) {
                    const t = getText(nodes[i]);
                    if (t.includes(marker)) return t;
                }
            }

            // Otherwise, last node's text
            return getText(nodes[nodes.length - 1]);
        }"""
        try:
            text = _dedupe_ui(page.evaluate(js_extract, turn_marker or ""))
            if text:
                return text
        except Exception as e:
            dlog.log("CLAUDE", f"UI extract failed: {e}")

        # Second-chance: grab whole conversation and slice after the marker
        try:
            body_text = page.evaluate("() => (document.body && document.body.innerText) || ''")
            if turn_marker and turn_marker in body_text:
                idx = body_text.rfind(turn_marker)
                return body_text[idx + len(turn_marker):]
            return body_text
        except Exception:
            return ""

    # -- Error / identity checks ---------------------------------------------

    def check_page_errors(self, page) -> Optional[str]:
        # Scoped detection: only real error banners / toasts count. A blind
        # body.innerText scan matched the word "rate limit" appearing inside a
        # normal chat reply, producing false RATE_LIMIT signals that triggered
        # auto-transfer mid-generation. We require an explicit error surface.
        js_check = """() => {
            // 1. Real error surfaces only: modal/dialog/toast/banner containers.
            const surfaces = document.querySelectorAll(
              '[role="alert"], [role="dialog"], [data-testid*="error" i], ' +
              '[class*="error" i], [class*="toast" i], [class*="banner" i]'
            );
            const RATE_PHRASES = [
              'you are out of free messages',
              'reached your message limit',
              'message limit reached',
              "you've reached your limit",
              'usage limit',
              'too many requests'
            ];
            const PERM_PHRASES = [
              'your session has expired',
              'please sign in again',
              'this conversation is no longer available'
            ];
            for (const el of surfaces) {
              // Skip anything inside the composer, chat message area, or code.
              if (el.closest('div[contenteditable="true"], textarea, pre, code, ' +
                             '[class*="font-claude-message" i], [data-testid*="message" i], [data-is-streaming]')) continue;
              if (!el.offsetParent && el.getClientRects().length === 0) continue;
              const t = (el.innerText || el.textContent || '').toLowerCase().trim();
              if (!t || t.length > 400) continue;   // banners are short
              for (const p of RATE_PHRASES) if (t.includes(p)) return 'RATE_LIMIT';
              for (const p of PERM_PHRASES) if (t.includes(p)) return 'PERMISSION_DENIED';
            }
            // 2. Container-independent scan: short, visible text that is not
            // inside the composer, code, or a chat message.
            const all = document.querySelectorAll('body *');
            for (const el of all) {
              if (el.closest('div[contenteditable="true"], textarea, pre, code, ' +
                             '[class*="font-claude-message" i], [data-testid*="message" i], [data-is-streaming]')) continue;
              if (!el.offsetParent && el.getClientRects().length === 0) continue;
              const t = (el.innerText || '').toLowerCase().trim();
              if (!t || t.length > 200) continue;
              if (!t.includes('out of free messages')) continue;
              let childHas = false;
              for (const ch of el.children) {
                if ((ch.innerText || '').toLowerCase().includes('out of free messages')) { childHas = true; break; }
              }
              if (childHas) continue;
              return 'RATE_LIMIT';
            }
            return null;
        }"""
        try:
            return page.evaluate(js_check)
        except Exception:
            return None

    def read_limit_reset_seconds(self, page):
        """Seconds until the reset time in 'out of free messages until H:MM AM/PM'.
        Returns None if it cannot be read or parsed sensibly."""
        js = """() => {
            const all = document.querySelectorAll('body *');
            for (const el of all) {
              if (el.closest('div[contenteditable="true"], textarea, pre, code, ' +
                             '[class*="font-claude-message" i], [data-testid*="message" i], [data-is-streaming]')) continue;
              if (!el.offsetParent && el.getClientRects().length === 0) continue;
              const t = (el.innerText || '').trim();
              if (!t || t.length > 200) continue;
              if (!t.toLowerCase().includes('out of free messages')) continue;
              let childHas = false;
              for (const ch of el.children) {
                if ((ch.innerText || '').toLowerCase().includes('out of free messages')) { childHas = true; break; }
              }
              if (childHas) continue;
              return t;
            }
            return null;
        }"""
        try:
            text = page.evaluate(js)
        except Exception:
            return None
        return self.parse_limit_reset_seconds(text)

    @staticmethod
    def parse_limit_reset_seconds(text, now=None):
        if not text:
            return None
        mt = re.search(r"until\s+(\d{1,2})(?::(\d{2}))?\s*([AaPp])\.?[Mm]", text)
        if not mt:
            return None
        import datetime
        hour = int(mt.group(1))
        minute = int(mt.group(2) or 0)
        if hour < 1 or hour > 12 or minute > 59:
            return None
        pm = mt.group(3).lower() == "p"
        hour = (hour % 12) + (12 if pm else 0)
        now_dt = now or datetime.datetime.now()
        target = now_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now_dt:
            target += datetime.timedelta(days=1)
        secs = int((target - now_dt).total_seconds())
        if secs < 60 or secs > 24 * 3600:
            return None
        return secs

    def get_current_profile_identity(self, page) -> str:
        """
        Best-effort identity read: Claude shows an account menu with an email.
        This is optional; returns "Unknown Profile" if it can't be determined.
        """
        js = """() => {
            // Account button with aria-label containing email
            const btn = document.querySelector('button[aria-label*="@"], button[data-testid="user-menu-button"]');
            if (btn) {
                const lbl = btn.getAttribute('aria-label') || '';
                const m = lbl.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}/);
                if (m) return m[0];
            }
            // Fallback: scan page text for an email
            const text = (document.body && document.body.innerText) || '';
            const m = text.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}/);
            return m ? m[0] : "Unknown Profile";
        }"""
        try:
            return page.evaluate(js) or "Unknown Profile"
        except Exception:
            return "Unknown Profile"

    # -- New chat shortcut ----------------------------------------------------

    def start_new_chat(self, page) -> bool:
        """Clicks 'New chat' in the Claude sidebar if available; else navigates."""
        js_click = """() => {
            const candidates = [
              'a[href="/new"]',
              'button[aria-label="New chat"]',
              'button[aria-label="New Chat"]',
              'a[aria-label="New chat"]'
            ];
            for (const s of candidates) {
              const el = document.querySelector(s);
              if (el && el.offsetParent !== null) {
                el.click();
                return true;
              }
            }
            return false;
        }"""
        try:
            if page.evaluate(js_click):
                return True
        except Exception:
            pass
        return False
