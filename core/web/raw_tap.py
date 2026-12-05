# raw_tap.py - read-only raw byte tap for reply-carrying network requests.
# Saves exact bytes (no text decoding) so replies can be decoded offline.
import base64
import os
import threading
import time

import debuglog as dlog

import paths  # noqa: E402
TAP_DIR = os.path.join(paths.DATA_DIR, "raw_tap")
MAX_FILES = 60
_netlog = lambda t: open(os.path.join(TAP_DIR, "_all.log"), "a").write(time.strftime("%H:%M:%S ") + t[:200] + chr(10))
WATCH = ("claudeai-rpc", "/completion")


def _watched(url):
    u = (url or "").lower()
    return ("claudeai-rpc" in u) or ("/chat_conversations/" in u and "/completion" in u)


class RawTap:
    def __init__(self, page):
        self.page = page
        self.session = None
        self._lock = threading.Lock()
        self._reqs = {}
        self._seq = 0

    def attach(self):
        try:
            ctx = self.page.context
            self.session = ctx.new_cdp_session(self.page)
            self.session.on("Network.requestWillBeSent", self._on_req)
            self.session.on("Network.responseReceived", self._on_resp)
            self.session.on("Network.dataReceived", self._on_data)
            self.session.on("Network.loadingFinished", self._on_end)
            self.session.on("Network.loadingFailed", self._on_end)
            self.session.on("Network.webSocketCreated", lambda q: _netlog("WS " + str(q.get("url")))); self.session.send("Network.enable")
            os.makedirs(TAP_DIR, exist_ok=True)
            dlog.log("TAP", "raw tap attached")
            return True
        except Exception as e:
            dlog.log("TAP", "attach failed: " + str(e))
            return False

    def detach(self):
        try:
            if self.session is not None:
                self.session.detach()
        except Exception:
            pass
        self.session = None

    def _on_req(self, p):
        try:
            r = p.get("request", {}); _netlog(str(r.get("method","")) + " " + str(r.get("url","")))
            if not _watched(r.get("url")):
                return
            raw = b""
            for e in r.get("postDataEntries") or []:
                if e.get("bytes"):
                    raw += base64.b64decode(e["bytes"])
            with self._lock:
                self._seq += 1
                name = time.strftime("%H%M%S") + "_" + str(self._seq).zfill(4) + "_" + r["url"].split("/")[-1].split("?")[0]
                self._reqs[p["requestId"]] = {"name": name, "buf": bytearray()}
            with open(os.path.join(TAP_DIR, name + ".req"), "wb") as f:
                f.write(raw)
        except Exception as e:
            dlog.log("TAP", "req error: " + str(e))

    def _on_resp(self, p):
        try:
            rid = p.get("requestId")
            if rid not in self._reqs:
                return
            res = self.session.send("Network.streamResourceContent", {"requestId": rid})
            b = (res or {}).get("bufferedData") if isinstance(res, dict) else None
            if b:
                with self._lock:
                    self._reqs[rid]["buf"].extend(base64.b64decode(b))
        except Exception as e:
            dlog.log("TAP", "resp error: " + str(e))

    def _on_data(self, p):
        try:
            rid = p.get("requestId")
            if rid in self._reqs and p.get("data"):
                with self._lock:
                    self._reqs[rid]["buf"].extend(base64.b64decode(p["data"]))
        except Exception as e:
            dlog.log("TAP", "data error: " + str(e))

    def _on_end(self, p):
        try:
            rid = p.get("requestId")
            with self._lock:
                st = self._reqs.pop(rid, None)
            if st is None:
                return
            with open(os.path.join(TAP_DIR, st["name"] + ".resp"), "wb") as f:
                f.write(bytes(st["buf"]))
            files = sorted(os.listdir(TAP_DIR), key=lambda _n: os.path.getmtime(os.path.join(TAP_DIR, _n)))
            for old in files[:-MAX_FILES]:
                try:
                    os.remove(os.path.join(TAP_DIR, old))
                except Exception:
                    pass
        except Exception as e:
            dlog.log("TAP", "end error: " + str(e))
