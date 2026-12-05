# tests/test_adapters.py - Unit tests for Web Agent Adapters and DeepSeek Integration
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import paths  # puts core/, web/, interface/ on sys.path (debuglog etc.)
import adapters
from adapters.deepseek import parse_deepseek_sse_payload, DeepSeekWebAdapter
from adapters.gemini import GeminiWebAdapter
from adapters.claude import ClaudeWebAdapter, parse_claude_sse_payload, clean_claude_payload
import parser
import session

class TestAdaptersRegistry(unittest.TestCase):
    def test_default_adapter_is_deepseek(self):
        adapter = adapters.get_adapter()
        self.assertEqual(adapter.name, "deepseek")
        self.assertEqual(adapter.default_url, "https://chat.deepseek.com")

    def test_get_gemini_adapter(self):
        adapter = adapters.get_adapter("gemini")
        self.assertEqual(adapter.name, "gemini")
        self.assertIn("aistudio.google.com", adapter.default_url)

    def test_adapter_aliases(self):
        self.assertEqual(adapters.get_adapter("ds").name, "deepseek")
        self.assertEqual(adapters.get_adapter("deep-seek").name, "deepseek")
        self.assertEqual(adapters.get_adapter("google").name, "gemini")
        self.assertEqual(adapters.get_adapter("ai_studio").name, "gemini")

    def test_list_available_adapters(self):
        available = adapters.list_available_adapters()
        self.assertIn("deepseek", available)
        self.assertIn("gemini", available)
        self.assertIn("claude", available)

    def test_get_claude_adapter(self):
        adapter = adapters.get_adapter("claude")
        self.assertEqual(adapter.name, "claude")
        self.assertIn("claude.ai", adapter.default_url)
        self.assertEqual(adapters.get_adapter("anthropic").name, "claude")
        self.assertEqual(adapters.get_adapter("claude-ai").name, "claude")

    def test_provider_cycle(self):
        self.assertEqual(adapters.get_next_provider("deepseek"), "gemini")
        self.assertEqual(adapters.get_next_provider("gemini"), "claude")
        self.assertEqual(adapters.get_next_provider("claude"), "deepseek")

    def test_detect_adapter_by_url(self):
        ds_url = "https://chat.deepseek.com/a/chat/s/12345-abcde"
        gem_url = "https://aistudio.google.com/app/prompts/123456"
        unknown_url = "https://example.com"

        self.assertEqual(adapters.detect_adapter_by_url(ds_url).name, "deepseek")
        self.assertEqual(adapters.detect_adapter_by_url(gem_url).name, "gemini")
        self.assertIsNone(adapters.detect_adapter_by_url(unknown_url))
    def test_detect_provider_from_url(self):
        self.assertEqual(
            adapters.detect_provider_from_url("https://claude.ai/chat/abc-123"), "claude"
        )
        self.assertEqual(
            adapters.detect_provider_from_url("https://chat.deepseek.com/a/chat/s/1"), "deepseek"
        )
        self.assertEqual(
            adapters.detect_provider_from_url("https://aistudio.google.com/app/prompts/1"), "gemini"
        )
        self.assertIsNone(adapters.detect_provider_from_url("https://example.com"))

    def test_infer_provider_prefers_explicit_field(self):
        # Explicit provider wins over URL sniffing
        self.assertEqual(
            adapters.infer_provider({"provider": "claude", "url": "https://aistudio.google.com/x"}),
            "claude",
        )

    def test_infer_provider_url_detection(self):
        # No explicit provider -> URL detection works for every registered adapter,
        # including Claude (the previous hardcoded deepseek-vs-gemini logic failed here).
        self.assertEqual(
            adapters.infer_provider({"url": "https://claude.ai/chat/abc"}), "claude"
        )
        self.assertEqual(
            adapters.infer_provider({"url": "https://chat.deepseek.com"}), "deepseek"
        )
        self.assertEqual(
            adapters.infer_provider({"url": "https://aistudio.google.com"}), "gemini"
        )

    def test_infer_provider_default_for_unknown(self):
        self.assertEqual(adapters.infer_provider({"url": None}, default="gemini"), "gemini")
        self.assertEqual(adapters.infer_provider("https://example.com", default="claude"), "claude")

    def test_every_registered_adapter_has_matching_default_url(self):
        # Guard: each adapter's default_url must resolve back to that same provider,
        # so session inference round-trips correctly for newly added models.
        for name in adapters.list_available_adapters():
            adapter = adapters.get_adapter(name)
            self.assertEqual(
                adapters.detect_provider_from_url(adapter.default_url), name,
                f"default_url of '{name}' did not round-trip via detect_provider_from_url",
            )

class TestDeepSeekWebAdapter(unittest.TestCase):
    def setUp(self):
        self.adapter = DeepSeekWebAdapter()

    def test_extract_prompt_id(self):
        url = "https://chat.deepseek.com/a/chat/s/sess-987-xyz?param=1"
        self.assertEqual(self.adapter.extract_prompt_id(url), "sess-987-xyz")
        self.assertIsNone(self.adapter.extract_prompt_id("https://chat.deepseek.com"))

    def test_parse_deepseek_sse_content(self):
        raw = (
            'data: {"choices":[{"delta":{"content":"<message>Hello "}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"DeepSeek!</message>\\n__DONE__"}}]}\n\n'
            'data: [DONE]'
        )
        content, reasoning = parse_deepseek_sse_payload(raw)
        self.assertEqual(content, "<message>Hello DeepSeek!</message>\n__DONE__")
        self.assertEqual(reasoning, "")

    def test_parse_deepseek_sse_reasoning(self):
        raw = (
            'data: {"choices":[{"delta":{"reasoning_content":"Step 1: analyze\\n"}}]}\n\n'
            'data: {"choices":[{"delta":{"reasoning_content":"Step 2: formulate code"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"<message>Complete</message>\\n__DONE__"}}]}\n\n'
            'data: [DONE]'
        )
        content, reasoning = parse_deepseek_sse_payload(raw)
        self.assertEqual(content, "<message>Complete</message>\n__DONE__")
        self.assertEqual(reasoning, "Step 1: analyze\nStep 2: formulate code")

    def test_clean_payload_with_done_marker(self):
        raw_text = "\x3csay\x3eI am ready.\x3c/say\x3e\n__DONE__"
        cleaned = self.adapter.clean_payload(raw_text)
        self.assertEqual(cleaned, "\x3csay\x3eI am ready.\x3c/say\x3e")

    def test_clean_payload_keeps_old_tag_lines_inside_bodies(self):
        raw_text = ("\x3cwrite path=\"a.xml\"\x3e\n\x3cmessage\x3ehi\x3c/message\x3e\nmore\n\x3c/write\x3e\n"
                    "\x3csh\x3e\necho done\n\x3c/sh\x3e")
        self.assertEqual(self.adapter.clean_payload(raw_text), raw_text)

    def test_is_pure_thought(self):
        # New format: only an empty reply is a pure thought; everything else goes to the parser.
        self.assertFalse(self.adapter.is_pure_thought("Just contemplating the meaning of code..."))
        self.assertFalse(self.adapter.is_pure_thought("\x3csay\x3eReal message\x3c/say\x3e"))
        self.assertFalse(self.adapter.is_pure_thought("\x3csh\x3e\nls\n\x3c/sh\x3e"))
        self.assertTrue(self.adapter.is_pure_thought(""))
        self.assertTrue(self.adapter.is_pure_thought(None))

class TestParserDeepSeekThinkTags(unittest.TestCase):
    def test_strip_deepseek_think_tags(self):
        raw_output = "<think>\nUser wants a web search.\nLet's consider query formulation.\n</think><message>Here is the answer.</message>\n__DONE__"
        cleaned = parser.strip_model_thoughts(raw_output)
        self.assertNotIn("User wants a web search", cleaned)
        self.assertIn("Here is the answer.", cleaned)


class TestSessionProviderPersistence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig_dir = session.SESSION_DIR
        session.SESSION_DIR = self.tmp.name

    def tearDown(self):
        session.SESSION_DIR = self._orig_dir
        self.tmp.cleanup()

    def test_save_and_load_deepseek_provider(self):
        fn = session.save_current_session(
            first_prompt="Build DeepSeek agent",
            current_url="https://chat.deepseek.com/a/chat/s/12345",
            chat_history=[{"role": "User", "content": "Build DeepSeek agent"}],
            current_cwd=os.getcwd(),
            profile_email="DeepSeek User",
            profile_dir="Default",
            provider="deepseek"
        )
        self.assertIsNotNone(fn)

        # Standard 7-tuple unpack works without error
        url, loaded_fn, preview, hist, cwd, email, pdir = session.load_session_by_filename(fn)
        self.assertEqual(url, "https://chat.deepseek.com/a/chat/s/12345")
        self.assertEqual(loaded_fn, fn)

        # Object attribute preserves provider
        res = session.load_session_by_filename(fn)
        self.assertEqual(res.provider, "deepseek")


class TestClaudeDocumentPaste(unittest.TestCase):
    """
    Verifies the "embrace native paste" behavior:
      - Claude may convert a large paste into a "Pasted content" document chip
        (textbox empty). That is a SUCCESS state, not a failure.
      - We paste exactly once and NEVER re-paste on top of existing content.
    """

    class _FakeKeyboard:
        def __init__(self, log):
            self.log = log
        def press(self, key):
            self.log.append(("press", key))

    class _FakeLocator:
        def __init__(self, text=""):
            self._text = text
        def click(self, force=False):
            return None
        def inner_text(self):
            return self._text

    class _FakePage:
        def __init__(self, attachment_counts=None, inline_text=""):
            self.log = []
            self.keyboard = TestClaudeDocumentPaste._FakeKeyboard(self.log)
            self._att = list(attachment_counts or [])
            self._inline = inline_text

        def evaluate(self, js, *args):
            # attachment-count probe: returns next queued value, then sticks at last/0
            if "file-thumbnail" in js or "attachment" in js:
                if self._att:
                    return self._att.pop(0)
                return 0
            # remove-button probe: nothing removable in the fake
            if "Remove" in js or "Delete" in js:
                return False
            return None

    def _adapter(self):
        return ClaudeWebAdapter()

    def test_chip_counts_as_success_single_paste(self):
        """Large paste becomes a chip (textbox empty) -> True, and only one Ctrl+V."""
        a = self._adapter()
        # No chips before; after paste a chip appears.
        page = self._FakePage(attachment_counts=[0, 0, 1, 1, 1])
        box = self._FakeLocator(text="")  # textbox stays empty (document paste)
        a.get_chat_box = lambda p: box
        a._set_clipboard = lambda text: True
        ok = a.paste_prompt(page, "x" * 8000)
        self.assertTrue(ok)
        pastes = [k for (t, k) in page.log if t == "press" and k == "Control+v"]
        self.assertEqual(len(pastes), 1, "must paste exactly once")

    def test_inline_text_counts_as_success(self):
        """Small inline paste -> True, exactly one Ctrl+V."""
        a = self._adapter()
        page = self._FakePage(attachment_counts=[0, 0, 0])
        box = self._FakeLocator(text="hello inline")
        a.get_chat_box = lambda p: box
        a._set_clipboard = lambda text: True
        ok = a.paste_prompt(page, "hello inline")
        self.assertTrue(ok)
        pastes = [k for (t, k) in page.log if t == "press" and k == "Control+v"]
        self.assertEqual(len(pastes), 1)

    def test_failed_paste_does_not_retry(self):
        """If neither text nor chip lands, report False and still paste only once."""
        a = self._adapter()
        page = self._FakePage(attachment_counts=[0, 0, 0, 0])
        box = self._FakeLocator(text="")
        a.get_chat_box = lambda p: box
        a._set_clipboard = lambda text: True
        a._wait_for_paste_landed = lambda pg, cb, rl, timeout=6.0: False
        ok = a.paste_prompt(page, "x" * 5000)
        self.assertFalse(ok)
        pastes = [k for (t, k) in page.log if t == "press" and k == "Control+v"]
        self.assertEqual(len(pastes), 1, "must never re-paste")


class TestClaudeStreamListener(unittest.TestCase):
    """
    Claude's stream listener must mirror Gemini/DeepSeek: capture responses AND
    flip stream_finished on requestfinished/requestfailed. Without the latter the
    monitor loop always burned its grace window (the slowness bug).
    """

    class _FakeController:
        def __init__(self):
            self.captured_responses = []
            self.stream_finished = False

    class _FakeRequest:
        def __init__(self, url, method="POST"):
            self.url = url
            self.method = method

    class _FakeResponse:
        def __init__(self, url, status=200):
            self.url = url
            self.status = status
            self.request = TestClaudeStreamListener._FakeRequest(url)

    class _FakePage:
        def __init__(self):
            self.handlers = {}
        def on(self, event, fn):
            self.handlers.setdefault(event, []).append(fn)

    def test_finished_and_failed_flip_stream_finished(self):
        a = ClaudeWebAdapter()
        page = self._FakePage()
        ctrl = self._FakeController()
        a.register_stream_listener(page, ctrl)

        # Handlers registered for all three events
        self.assertIn("response", page.handlers)
        self.assertIn("requestfinished", page.handlers)
        self.assertIn("requestfailed", page.handlers)

        # A captured generation response is stored and marks not-finished
        ctrl.stream_finished = True
        page.handlers["response"][0](
            self._FakeResponse("https://claude.ai/api/organizations/x/chat_conversations/y/completion")
        )
        self.assertEqual(len(ctrl.captured_responses), 1)
        self.assertFalse(ctrl.stream_finished)

        # requestfinished flips to True
        page.handlers["requestfinished"][0](
            self._FakeRequest("https://claude.ai/api/organizations/x/chat_conversations/y/completion")
        )
        self.assertTrue(ctrl.stream_finished)

        # requestfailed also flips to True
        ctrl.stream_finished = False
        page.handlers["requestfailed"][0](
            self._FakeRequest("https://claude.ai/api/organizations/x/chat_conversations/y/completion")
        )
        self.assertTrue(ctrl.stream_finished)

    def test_non_generation_urls_ignored(self):
        a = ClaudeWebAdapter()
        page = self._FakePage()
        ctrl = self._FakeController()
        a.register_stream_listener(page, ctrl)
        page.handlers["response"][0](self._FakeResponse("https://claude.ai/api/other/thing"))
        page.handlers["requestfinished"][0](self._FakeRequest("https://claude.ai/static/app.js"))
        self.assertEqual(len(ctrl.captured_responses), 0)
        self.assertFalse(ctrl.stream_finished)

    def test_poll_interval_override_only_on_claude(self):
        self.assertEqual(getattr(ClaudeWebAdapter, "poll_interval", None), 0.15)
        # Sibling adapters must NOT define it (they keep the 0.5s default).
        from adapters.gemini import GeminiWebAdapter
        from adapters.deepseek import DeepSeekWebAdapter
        self.assertFalse(hasattr(GeminiWebAdapter, "poll_interval"))
        self.assertFalse(hasattr(DeepSeekWebAdapter, "poll_interval"))


class TestClaudeFastPaste(unittest.TestCase):
    """
    Verifies the fast DOM-injection path: when injection registers (text present
    and send enabled), we return immediately WITHOUT using the clipboard, and we
    skip the clear entirely when the composer is already empty.
    """

    class _FakeLocator:
        def __init__(self, text=""):
            self._text = text
        def click(self, force=False):
            return None
        def inner_text(self):
            return self._text

    class _FakeKeyboard:
        def __init__(self):
            self.presses = []
        def press(self, key):
            self.presses.append(key)

    class _FakePage:
        def __init__(self, text_after_inject=""):
            self.keyboard = TestClaudeFastPaste._FakeKeyboard()
            self._text_after_inject = text_after_inject
            self.inject_calls = 0
        def evaluate(self, js, *args):
            if "insertText" in js:
                self.inject_calls += 1
                return bool(self._text_after_inject)
            if "file-thumbnail" in js or "attachment" in js:
                return 0  # composer has no chips
            if "Send" in js and "disabled" in js:
                return True  # send enabled
            if "Send" in js:
                return True  # send present
            return None

    def _adapter(self):
        return ClaudeWebAdapter()

    def test_dom_injection_fast_path_skips_clipboard(self):
        a = self._adapter()
        page = self._FakePage(text_after_inject="hello")
        box = self._FakeLocator(text="")  # empty before -> clear skipped
        a.get_chat_box = lambda p: box
        called = {"clip": False}
        a._set_clipboard = lambda t: called.__setitem__("clip", True) or True
        ok = a.paste_prompt(page, "hello")
        self.assertTrue(ok)
        self.assertEqual(page.inject_calls, 1)
        self.assertFalse(called["clip"], "must not touch clipboard on fast path")
        self.assertNotIn("Control+v", page.keyboard.presses)

    def test_empty_composer_skips_clear(self):
        a = self._adapter()
        page = self._FakePage(text_after_inject="hello")
        box = self._FakeLocator(text="")  # empty -> _clear_composer returns early
        a.get_chat_box = lambda p: box
        a._set_clipboard = lambda t: True
        a.paste_prompt(page, "hello")
        self.assertNotIn("Control+a", page.keyboard.presses)
        self.assertNotIn("Delete", page.keyboard.presses)


if __name__ == "__main__":
    unittest.main()


class TestClaudePromptAddendumAndCapture:
    """Claude-only native-tool override + tightened generation-URL filter."""

    def test_claude_addendum_present_and_explicit(self):
        from adapters.claude import ClaudeWebAdapter
        add = ClaudeWebAdapter().get_prompt_addendum()
        assert "CLAUDE FORMAT OVERRIDE" in add
        for banned in ("antml:invoke", "<function_calls>", "NO native tools"):
            assert banned in add
        assert "<command>" in add and "__DONE__" in add

    def test_other_providers_have_empty_addendum(self):
        from adapters.gemini import GeminiWebAdapter
        from adapters.deepseek import DeepSeekWebAdapter
        assert GeminiWebAdapter().get_prompt_addendum() == ""
        assert DeepSeekWebAdapter().get_prompt_addendum() == ""

    def test_claude_generation_url_only_matches_completion(self):
        from adapters.claude import ClaudeWebAdapter

        class _Req:
            def __init__(self, url, method="POST"):
                self.url = url
                self.method = method

        class _Resp:
            def __init__(self, url, method="POST"):
                self.url = url
                self.status = 200
                self.request = _Req(url, method)

        class _Page:
            def __init__(self):
                self._h = {}
            def on(self, evt, fn):
                self._h[evt] = fn
            def fire(self, evt, obj):
                self._h[evt](obj)

        class _Ctrl:
            captured_responses = []
            stream_finished = False

        ctrl = _Ctrl()
        page = _Page()
        ClaudeWebAdapter().register_stream_listener(page, ctrl)

        page.fire("response", _Resp("https://claude.ai/api/organizations/x/chat_conversations/y/chat_messages", "GET"))
        assert len(ctrl.captured_responses) == 0

        page.fire("response", _Resp("https://claude.ai/api/organizations/x/chat_conversations/y/completion", "GET"))
        assert len(ctrl.captured_responses) == 0

        page.fire("response", _Resp("https://claude.ai/api/organizations/x/chat_conversations/y/completion", "POST"))
        assert len(ctrl.captured_responses) == 1

        ctrl.stream_finished = False
        page.fire("requestfinished", _Req("https://claude.ai/api/organizations/x/chat_conversations/y/completion", "POST"))
        assert ctrl.stream_finished is True


class TestParserMessageBoundary:
    """Regression: a message body quoting inline tag examples must not be
    truncated, and must not fabricate tool calls from those examples."""

    def _tags(self):
        L, G = chr(60), chr(62)
        def t(n): return L + n + G
        def tc(n): return L + chr(47) + n + G
        return {
            "cmd_o": t("command"), "cmd_c": tc("command"),
            "msg_o": t("message"), "msg_c": tc("message"),
            "tn_o": t("tool_name"), "tn_c": tc("tool_name"),
            "p_o": t("path"), "p_c": tc("path"),
            "DONE": "__DO" + "NE__",
        }

    def test_inline_examples_do_not_truncate_or_fabricate(self):
        import parser
        T = self._tags()
        raw = (T["msg_o"] + "Fix 3: it matched " + T["cmd_o"] + "chat_conversations" + T["cmd_c"]
               + " and the contract is " + T["cmd_o"] + " / " + T["msg_o"] + " / " + T["DONE"]
               + ". Restart to pick it up." + T["msg_c"] + "\n"
               + T["cmd_o"] + "\n  " + T["tn_o"] + "list_dir" + T["tn_c"]
               + "\n  " + T["p_o"] + "/tmp" + T["p_c"] + "\n" + T["cmd_c"] + "\n" + T["DONE"])
        res = parser.smart_parse_ai_output(raw)
        msg = res[0]["message"]
        tools = [x["tool"] for x in res[0]["tools"]]
        assert msg.startswith("Fix 3:"), msg[:40]
        assert "Restart to pick it up." in msg, msg[-40:]
        assert tools == ["list_dir"], tools

    def test_simple_message_and_tool(self):
        import parser
        T = self._tags()
        raw = (T["msg_o"] + "ok" + T["msg_c"] + "\n" + T["cmd_o"] + T["tn_o"]
               + "list_dir" + T["tn_c"] + T["p_o"] + "/" + T["p_c"]
               + T["cmd_c"] + "\n" + T["DONE"])
        res = parser.smart_parse_ai_output(raw)
        assert res[0]["message"] == "ok"
        assert res[0]["tools"][0]["tool"] == "list_dir"

    def test_message_only(self):
        import parser
        T = self._tags()
        raw = T["msg_o"] + "hello world" + T["msg_c"] + "\n" + T["DONE"]
        res = parser.smart_parse_ai_output(raw)
        assert res[0]["message"] == "hello world"


class TestRateLimitGating:
    """Auto-transfer must be opt-in; a rate notice with auto OFF must never
    abort the turn or switch profiles."""

    def test_controller_default_auto_transfer_on(self):
        from browser import WebAgentController
        import inspect
        src = inspect.getsource(WebAgentController.__init__)
        assert "auto_transfer_on_rate_limit = True" in src

    def test_keep_waiting_when_auto_off(self):
        import inspect, browser
        src = inspect.getsource(browser.WebAgentController.monitor_active_response)
        # With auto OFF we must NOT return RATE_LIMIT_DETECTED
        assert "auto_transfer_on_rate_limit" in src
        idx = src.find('elif not getattr(self, "auto_transfer_on_rate_limit", False):')
        assert idx != -1, "keep-waiting branch missing"
        branch = src[idx:idx + 500]
        assert "RATE_LIMIT_DETECTED" not in branch.split("else:")[0]

    def test_claude_scoped_detection_ignores_chat_body(self):
        import inspect
        from adapters.claude import ClaudeWebAdapter
        src = inspect.getsource(ClaudeWebAdapter.check_page_errors)
        # Must not do a blind body.innerText scan
        assert "document.body && document.body.innerText" not in src
        # Must exclude chat/composer regions
        assert "font-claude-message" in src
        assert "contenteditable" in src

    def test_autotransfer_toggle_persisted(self):
        import inspect
        import main
        src = inspect.getsource(main)
        assert "auto_transfer_on_rate_limit" in src
        assert "/autotransfer" in src


class TestClaudeMessageReflow:
    """Claude streams prose hard-wrapped; the adapter rejoins those runs so Rich
    Markdown renders real paragraphs. Other providers must be untouched."""

    def test_reflow_joins_wrapped_prose(self):
        from adapters.claude import reflow_wrapped_prose
        wrapped = (
            "the app, and the role is baked into the token. The docs say sessions last 30 days, but\n"
            "the docs are out of date. Rate-limit and nonce state live in memory and reset on restart,\n"
            "concurrency story beyond atomic writes. The project root is cluttered with .bak files;\n"
        )
        out = reflow_wrapped_prose(wrapped)
        assert "\n" not in out.strip()
        assert "30 days, but the docs are out of date." in out

    def test_reflow_preserves_paragraph_breaks(self):
        from adapters.claude import reflow_wrapped_prose
        text = (
            "First paragraph is long enough that it would be wrapped by the model at a fixed column width here.\n"
            "and continues on the next line with more words that also reach the wrap boundary easily.\n"
            "\n"
            "Second paragraph also has a line long enough to trigger the wrap heuristic detection logic used.\n"
        )
        out = reflow_wrapped_prose(text)
        assert "\n\n" in out
        assert out.strip().count("\n") == 2

    def test_reflow_preserves_code_fences(self):
        from adapters.claude import reflow_wrapped_prose
        text = (
            "Here is the function you asked about in the codebase, described in a fairly long prose line here:\n"
            "```python\n"
            "def foo(a, b):\n"
            "    return a + b\n"
            "```\n"
            "That function simply adds two numbers together and returns their sum to the caller in all cases.\n"
        )
        out = reflow_wrapped_prose(text)
        assert "def foo(a, b):\n    return a + b" in out

    def test_reflow_preserves_bullet_lists(self):
        from adapters.claude import reflow_wrapped_prose
        text = (
            "- Controllers are split cleanly, and the README, docs and test suite are well organized.\n"
            "- Block unauthenticated /api/db access, stop serving the project root, gate the test bypass.\n"
        )
        out = reflow_wrapped_prose(text)
        assert out.count("- ") == 2
        assert "well organized.\n- Block" in out

    def test_claude_adapter_overrides_hook(self):
        from adapters.claude import ClaudeWebAdapter
        a = ClaudeWebAdapter()
        wrapped = (
            "This is a long prose line that the model wrapped at a fixed column width boundary here now.\n"
            "And this is the continuation line that also reaches the wrap boundary to be merged with above.\n"
        )
        out = a.post_process_message(wrapped)
        assert "\n" not in out.strip()

    def test_gemini_and_deepseek_are_identity(self):
        sample = (
            "This is a long prose line that the model wrapped at a fixed column width boundary here now.\n"
            "And this is the continuation line that also reaches the wrap boundary to be merged with above.\n"
        )
        assert GeminiWebAdapter().post_process_message(sample) == sample
        assert DeepSeekWebAdapter().post_process_message(sample) == sample


class TestClaudeSelectorHardening(unittest.TestCase):
    def test_is_generating_js_ignores_screen_reader_buttons(self):
        """is_generating JS must ignore .sr-only and 'Show message actions' buttons that mention 'stopped'."""
        import inspect
        src = inspect.getsource(ClaudeWebAdapter.is_generating)
        self.assertIn("sr-only", src)
        self.assertIn("show message actions", src.lower())
        self.assertNotIn('aria-label*="Stop"', src)

    def test_trigger_submit_js_targets_chat_input_send(self):
        """trigger_submit JS must target chat-input-send and Send message, not .sr-only."""
        import inspect
        src = inspect.getsource(ClaudeWebAdapter.trigger_submit)
        self.assertIn('data-testid="chat-input-send"', src)
        self.assertIn('aria-label="Send message"', src)
        self.assertIn("sr-only", src)

    def test_send_enabled_js_targets_chat_input_send(self):
        """_send_enabled JS must target chat-input-send and exclude .sr-only."""
        import inspect
        src = inspect.getsource(ClaudeWebAdapter._send_enabled)
        self.assertIn('data-testid="chat-input-send"', src)
        self.assertIn('aria-label="Send message"', src)
        self.assertIn("sr-only", src)
