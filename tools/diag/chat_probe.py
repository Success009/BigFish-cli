# chat_probe.py - times each browser step the CLI uses on one chat URL. Read-only.
# Usage: python3 tools/diag/chat_probe.py CHAT_URL
# Opens the URL in a NEW tab on the Chrome at port 9222 and closes only that tab.
# Every step runs in the main thread (Playwright sync is not thread safe).
# A SIGALRM timeout reports a hang instead of blocking the script.
import signal
import sys
import time

from playwright.sync_api import sync_playwright

LIMIT = 20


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
        print("RESULT %-26s ok     %.2fs  %s" % (name, time.time() - t0, str(v)[:60]), flush=True)
        return v
    except StepTimeout:
        print("RESULT %-26s HANG   no answer after %ds" % (name, LIMIT), flush=True)
    except Exception as e:
        signal.alarm(0)
        print("RESULT %-26s ERROR  %.2fs  %s" % (name, time.time() - t0, str(e)[:100]), flush=True)
    return None


def main():
    url = sys.argv[1]
    with sync_playwright() as pw:
        br = pw.chromium.connect_over_cdp("http://127.0.0.1:9222", timeout=5000)
        ctx = br.contexts[0]
        page = ctx.new_page()
        try:
            timed("goto domcontentloaded", lambda: page.goto(url, wait_until="domcontentloaded", timeout=15000).status)
            timed("page.url", lambda: page.url)
            timed("is_closed", lambda: page.is_closed())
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
            timed("evaluate again", lambda: page.evaluate("() => 1+1"))
        finally:
            signal.alarm(0)
            try:
                page.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
