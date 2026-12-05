# profile_probe.py - open ONE profile with ONE chat URL in a private Chrome (profile copy, own port),
# wait for load, time the steps the CLI uses, take one screenshot. Sends nothing to the chat.
# Usage: python3 tools/diag/profile_probe.py "Profile 11" CHAT_URL
import os
import shutil
import signal
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import paths  # noqa: E402,F401
from subagents import browserpool as BP  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

LIMIT = 20
WORK = "/tmp/bf_probe"


class StepTimeout(Exception):
    pass


def _alarm(signum, frame):
    raise StepTimeout()


signal.signal(signal.SIGALRM, _alarm)


def timed(name, fn):
    t0 = time.time()
    signal.alarm(LIMIT)
    try:
        v = fn()
        signal.alarm(0)
        print("RESULT %-24s ok     %.2fs  %s" % (name, time.time() - t0, str(v)[:70]), flush=True)
        return v
    except StepTimeout:
        print("RESULT %-24s HANG   no answer after %ds" % (name, LIMIT), flush=True)
    except Exception as e:
        signal.alarm(0)
        print("RESULT %-24s ERROR  %.2fs  %s" % (name, time.time() - t0, str(e)[:110]), flush=True)
    return None


def main():
    profile, url = sys.argv[1], sys.argv[2]
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    src = os.path.dirname(paths.CHROME_SANDBOX_DIR) if False else paths.CHROME_SANDBOX_DIR
    slot = BP.BrowserSlot(src, profile, WORK, "probe", start_url=url, ready_timeout=60)
    t0 = time.time()
    try:
        print("RESULT chrome start %s" % slot.start(), "%.1fs" % (time.time() - t0), flush=True)
        time.sleep(10)
        with sync_playwright() as pw:
            br = pw.chromium.connect_over_cdp(slot.cdp_url, timeout=5000)
            pages = [p for c in br.contexts for p in c.pages]
            print("RESULT open pages:", [p.url[:60] for p in pages], flush=True)
            page = next((p for p in pages if "claude.ai" in p.url), None)
            if page is None:
                print("RESULT no claude.ai page open", flush=True)
                return
            ctx = page.context
            timed("page.url", lambda: page.url)
            timed("title", lambda: page.title())
            timed("ready check", lambda: page.evaluate("() => !!document.querySelector('div[contenteditable=true]')"))
            timed("body text length", lambda: page.evaluate("() => document.body.innerText.length"))
            timed("dom node count", lambda: page.evaluate("() => document.getElementsByTagName('*').length"))
            timed("locator count", lambda: page.locator('div[contenteditable="true"]').last.count())
            timed("scroll to bottom", lambda: page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)"))
            sess = timed("new_cdp_session", lambda: ctx.new_cdp_session(page))
            if sess is not None:
                timed("Network.enable", lambda: sess.send("Network.enable"))
                timed("cdp detach", lambda: sess.detach())
            timed("page.on x3", lambda: [page.on(ev, lambda *a: None) for ev in ("response", "requestfinished", "requestfailed")] and "ok")
            out = "/tmp/bf_probe_shot.png"
            timed("screenshot", lambda: page.screenshot(path=out, timeout=15000))
    finally:
        signal.alarm(0)
        try:
            slot.close()
        except Exception as e:
            print("RESULT close error", e, flush=True)
        shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    main()
