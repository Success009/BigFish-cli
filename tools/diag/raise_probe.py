# raise_probe.py - practical test: which browser actions make the search Chrome window rise or take focus.
# Usage: python3 tools/diag/raise_probe.py [extra chrome flags...]
# Opens a real Chrome on a throwaway profile with the search browser's flags, then runs one action at a
# time. Before each action the window is pushed to the bottom of the stack; during and after it, the
# stacking order and active window are sampled. X11 only (wmctrl, xprop). Touches nothing else.
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

from playwright.sync_api import sync_playwright

PAGE = """<html><head><title>probe page</title></head><body>
<textarea id=t rows=4 cols=40></textarea><input id=i><button id=b onclick="document.title='clicked '+Date.now()">go</button>
</body></html>"""


def run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def active():
    m = re.search(r"0x[0-9a-fA-F]+", run(["xprop", "-root", "_NET_ACTIVE_WINDOW"]))
    return int(m.group(0), 16) if m else None


def stack():
    return [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", run(["xprop", "-root", "_NET_CLIENT_LIST_STACKING"]))]


def group_pids(pid):
    out = run(["pgrep", "-g", str(pid)])
    return {pid} | {int(x) for x in out.split() if x.isdigit()}


def find_wid(pid, wait=15.0):
    t0 = time.time()
    while time.time() - t0 < wait:
        pids = group_pids(pid)
        for line in run(["wmctrl", "-lp"]).splitlines():
            p = line.split(None, 3)
            if len(p) >= 3 and p[2].isdigit() and int(p[2]) in pids:
                return int(p[0], 16)
        time.sleep(0.2)
    return None


def lower(wid):
    run(["wmctrl", "-i", "-r", hex(wid), "-b", "add,below"])
    run(["wmctrl", "-i", "-r", hex(wid), "-b", "remove,below"])


class Sampler(threading.Thread):
    def __init__(self, wid):
        super().__init__(daemon=True)
        self.wid, self.stop_flag = wid, threading.Event()
        self.max_idx, self.got_focus, self.n = -1, False, 0

    def run(self):
        while not self.stop_flag.is_set():
            s = stack()
            if self.wid in s:
                self.max_idx = max(self.max_idx, s.index(self.wid))
                self.n = len(s)
            if active() == self.wid:
                self.got_focus = True
            time.sleep(0.03)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main():
    extra = sys.argv[1:]
    tmp = tempfile.mkdtemp(prefix="raise_probe_")
    page_path = os.path.join(tmp, "page.html")
    with open(page_path, "w") as f:
        f.write(PAGE)
    port = free_port()
    prev = active()
    args = ["google-chrome", "--user-data-dir=" + os.path.join(tmp, "prof"), "--remote-debugging-port=%d" % port,
            "--window-size=500,1040", "--window-position=0,0", "--no-first-run", "--no-default-browser-check"] + extra
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    print("chrome flags beyond baseline:", extra or "none", flush=True)
    try:
        wid = find_wid(proc.pid)
        if wid is None:
            print("no chrome window found")
            return
        print("window id %x" % wid, flush=True)
        time.sleep(1.5)
        with sync_playwright() as pw:
            br = None
            for _ in range(50):
                try:
                    br = pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % port, timeout=3000)
                    break
                except Exception:
                    time.sleep(0.2)
            ctx = br.contexts[0]
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            url = "file://" + page_path
            state = {"pg": pg}

            def newtab():
                p2 = ctx.new_page()
                time.sleep(0.5)
                p2.close()

            actions = [
                ("goto local page", lambda: state["pg"].goto(url)),
                ("click textarea (force)", lambda: state["pg"].locator("#t").click(force=True)),
                ("fill 800 chars", lambda: state["pg"].locator("#t").fill("x" * 800)),
                ("keyboard Control+a", lambda: state["pg"].keyboard.press("Control+a")),
                ("keyboard type text", lambda: state["pg"].keyboard.type("hello")),
                ("JS click button (title change)", lambda: state["pg"].evaluate("() => document.getElementById('b').click()")),
                ("page.evaluate only", lambda: state["pg"].evaluate("() => document.body.innerText.length")),
                ("JS window.focus()", lambda: state["pg"].evaluate("() => window.focus()")),
                ("JS textarea.focus()", lambda: state["pg"].evaluate("() => document.getElementById('t').focus()")),
                ("reload", lambda: state["pg"].reload()),
                ("goto https site", lambda: state["pg"].goto("https://example.com", timeout=15000)),
                ("new tab then close", newtab),
                ("CONTROL: page.bring_to_front", lambda: state["pg"].bring_to_front()),
            ]
            print("%-34s %-8s %-8s %s" % ("action", "rose", "focus", "stack idx (base->max of n)"), flush=True)
            for name, fn in actions:
                lower(wid)
                if prev:
                    run(["wmctrl", "-i", "-a", hex(prev)])
                time.sleep(0.5)
                s0 = stack()
                base = s0.index(wid) if wid in s0 else -1
                smp = Sampler(wid)
                smp.start()
                err = ""
                try:
                    fn()
                except Exception as e:
                    err = " ERR " + str(e)[:50]
                time.sleep(1.2)
                smp.stop_flag.set()
                smp.join(1)
                print("%-34s %-8s %-8s %d->%d of %d%s" % (
                    name, "YES" if smp.max_idx > base else "no", "YES" if smp.got_focus else "no",
                    base, smp.max_idx, smp.n, err), flush=True)
            try:
                br.close()
            except Exception:
                pass
    finally:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except Exception:
            pass
        time.sleep(1)
        shutil.rmtree(tmp, ignore_errors=True)
        if prev:
            run(["wmctrl", "-i", "-a", hex(prev)])


if __name__ == "__main__":
    main()
