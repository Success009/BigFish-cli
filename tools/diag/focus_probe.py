# focus_probe.py - logs the active window and the stacking order every 0.1s for N seconds. Read-only.
# Usage: python3 tools/diag/focus_probe.py SECONDS
# Start it, then trigger a multi-search reply. Each line shows when the active window changed
# and where the search browser windows (Chrome windows other than yours) sit in the stack.
import re
import subprocess
import sys
import time


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return ""


def active():
    m = re.search(r"0x[0-9a-fA-F]+", run(["xprop", "-root", "_NET_ACTIVE_WINDOW"]))
    return int(m.group(0), 16) if m else None


def stack():
    m = re.findall(r"0x[0-9a-fA-F]+", run(["xprop", "-root", "_NET_CLIENT_LIST_STACKING"]))
    return [int(x, 16) for x in m]


def names():
    res = {}
    for line in run(["wmctrl", "-lp"]).splitlines():
        p = line.split(None, 4)
        if len(p) >= 4:
            res[int(p[0], 16)] = (p[2], p[4][:40] if len(p) > 4 else "")
    return res


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    t0 = time.time()
    last = None
    while time.time() - t0 < secs:
        a = active()
        s = stack()
        key = (a, tuple(s))
        if key != last:
            n = names()
            top = [("%x" % w, n.get(w, ("?", ""))[1]) for w in s[-3:]]
            print("%6.2fs active=%s top3_of_stack(bottom->top)=%s" % (
                time.time() - t0, ("%x" % a) if a else None, top), flush=True)
            last = key
        time.sleep(0.1)


if __name__ == "__main__":
    main()
