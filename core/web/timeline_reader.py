# timeline_reader.py - decoder for claude.ai StreamTimeline (Connect envelopes + protobuf).
# Frames: 1 flag byte (bit0 = gzip) + 4-byte big-endian length + protobuf payload.
# Delta frame : f1.f2 = block { f1 = cblk id, f2 = reply text, f6 = thinking text }
# Snapshot    : f1.f5 = block { f1 = cblk id, f9 = full text } (only used to correct known blocks)
import gzip


def _rv(d, i):
 r = 0
 s = 0
 while True:
  b = d[i]
  i += 1
  r |= (b & 127) << s
  s += 7
  if b < 128:
   return r, i


def parse_fields(d):
 out = []
 i = 0
 try:
  while i < len(d):
   k, i = _rv(d, i)
   f = k >> 3
   w = k & 7
   if w == 0:
    v, i = _rv(d, i)
   elif w == 1:
    v = d[i:i + 8]
    i += 8
   elif w == 5:
    v = d[i:i + 4]
    i += 4
   elif w == 2:
    l, i = _rv(d, i)
    v = d[i:i + l]
    i += l
   else:
    break
   out.append((f, w, v))
 except IndexError:
  pass
 return out


def _sub(d, field):
 return [v for f, w, v in parse_fields(d) if f == field and w == 2]


def _s(b):
 try:
  return b.decode("utf-8")
 except Exception:
  return None


class TimelineDecoder:
 def __init__(self):
  self.buf = bytearray()
  self.blocks = {}
  self.order = []
  self.frames = 0

 def feed(self, data):
  self.buf.extend(data)
  while len(self.buf) >= 5:
   fl = self.buf[0]
   l = int.from_bytes(self.buf[1:5], "big")
   if len(self.buf) < 5 + l:
    break
   p = bytes(self.buf[5:5 + l])
   del self.buf[:5 + l]
   if fl & 1:
    try:
     p = gzip.decompress(p)
    except Exception:
     continue
   self.frames += 1
   self._frame(p)

 def _blk(self, cid):
  b = self.blocks.get(cid)
  if b is None:
   b = {"text": "", "thinking": False, "has_text": False}
   self.blocks[cid] = b
   self.order.append(cid)
  return b

 def _frame(self, p):
  for top in _sub(p, 1):
   for blk in _sub(top, 2):
    cid = None
    txt = None
    think = False
    for f, w, v in parse_fields(blk):
     if w != 2:
      continue
     if f == 1:
      cid = _s(v)
     elif f == 2:
      txt = _s(v)
     elif f == 6:
      think = True
    if not cid or not cid.startswith("cblk_"):
     continue
    b = self._blk(cid)
    if txt is not None:
     b["text"] += txt
     b["has_text"] = True
    elif think:
     b["thinking"] = True
    for snap in _sub(top, 5):
     sid = None
     stxt = None
     for f, w, v in parse_fields(snap):
      if w == 2 and f == 1:
       sid = _s(v)
      elif w == 2 and f == 9:
       stxt = _s(v)
     if sid in self.blocks and stxt and len(stxt) >= len(self.blocks[sid]["text"]):
      self.blocks[sid]["text"] = stxt
      self.blocks[sid]["has_text"] = True

 def reply(self):
  return "".join(self.blocks[c]["text"] for c in self.order if self.blocks[c]["has_text"] and not self.blocks[c]["thinking"])


def decode_stream(data):
 d = TimelineDecoder()
 d.feed(data)
 return d.reply()


import base64
import threading
import time

import debuglog as dlog

SENTINEL = "\x00TIMELINE\x00"


class TimelineCapture:
 """CDP tap on the StreamTimeline stream. Binary-safe, feeds chunks live."""

 def __init__(self, page, controller):
  self.page = page
  self.controller = controller
  self.session = None
  self.shared = TimelineDecoder()
  self.decoders = {}
  self.lock = threading.Lock()
  self.mark_at = 0
  self.last_growth = 0.0

 def attach(self):
  try:
   ctx = self.page.context
   self.session = ctx.new_cdp_session(self.page)
   self.session.on("Network.responseReceived", self._on_resp)
   self.session.on("Network.dataReceived", self._on_data)
   self.session.on("Network.loadingFinished", self._on_end)
   self.session.on("Network.loadingFailed", self._on_end)
   self.session.send("Network.enable")
   dlog.log("TL", "timeline capture attached")
   return True
  except Exception as e:
   dlog.log("TL", "attach failed: " + str(e))
   return False

 def detach(self):
  try:
   if self.session is not None:
    self.session.detach()
  except Exception:
   pass
  self.session = None

 def mark(self):
  with self.lock:
   self.mark_at = len(self.shared.order)
   self.last_growth = time.time()

 def reply(self):
  with self.lock:
   sh = self.shared
   return "".join(sh.blocks[c]["text"] for c in sh.order[self.mark_at:] if sh.blocks[c]["has_text"] and not sh.blocks[c]["thinking"])

 def _tot(self):
  return sum(len(b["text"]) for b in self.shared.blocks.values())

 def wait_quiet(self, quiet=0.8, max_wait=4.0):
  t0 = time.time()
  while time.time() - t0 < max_wait:
   with self.lock:
    lg = self.last_growth
   if lg and time.time() - lg >= quiet:
    return True
   time.sleep(0.1)
  dlog.log("TL", "wait_quiet hit max_wait")
  return False

 def _new_decoder(self):
  d = TimelineDecoder()
  d.blocks = self.shared.blocks
  d.order = self.shared.order
  return d

 def _on_resp(self, p):
  try:
   url = (p.get("response", {}) or {}).get("url", "")
   if "StreamTimeline" not in url:
    return
   rid = p.get("requestId")
   with self.lock:
    self.decoders[rid] = self._new_decoder()
   dlog.log("TL", "BLOCKING streamResourceContent start")
   res = self.session.send("Network.streamResourceContent", {"requestId": rid})
   dlog.log("TL", "BLOCKING streamResourceContent done")
   head = (res or {}).get("bufferedData") if isinstance(res, dict) else None
   if head:
    self._feed(rid, base64.b64decode(head))
   dlog.log("TL", "timeline stream started")
  except Exception as e:
   dlog.log("TL", "resp error: " + str(e))

 def _on_data(self, p):
  try:
   rid = p.get("requestId")
   if rid in self.decoders and p.get("data"):
    self._feed(rid, base64.b64decode(p["data"]))
  except Exception as e:
   dlog.log("TL", "data error: " + str(e))

 def _feed(self, rid, data):
  with self.lock:
   d = self.decoders.get(rid)
   if d is None:
    return
   n0 = self._tot()
   d.feed(data)
   if self._tot() != n0:
    self.last_growth = time.time()
  c = self.controller
  try:
   c.cdp_captured = True
   lp = getattr(c, "live_payloads", None)
   if lp is None:
    c.live_payloads = lp = []
   if SENTINEL not in lp:
    lp.append(SENTINEL)
  except Exception:
   pass

 def _on_end(self, p):
  with self.lock:
   self.decoders.pop(p.get("requestId"), None)
