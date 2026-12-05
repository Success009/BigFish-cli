"""Lets the read tool show an image to the model: validate, shrink, compress, attach.

The compressed copy is queued on controller.pending_attachments and goes out with the
next prompt (the tool results). At most MAX_PER_TURN images per user turn.
"""
import os
import shutil
import tempfile

MAX_PER_TURN = 3
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 100_000_000
LONG_SIDE = 1024
QUALITY = 60

_state = {"count": 0, "dir": None}

_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"BM", "bmp"),
)


def sniff(path):
    """Image type from the file header, or None."""
    try:
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return None
    for magic, kind in _MAGIC:
        if head.startswith(magic):
            return kind
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def looks_like_image(path):
    return bool(path) and os.path.isfile(path) and sniff(path) is not None


def reset():
    """Start of a user turn: forget the count and delete old compressed copies."""
    _state["count"] = 0
    d, _state["dir"] = _state["dir"], None
    if d:
        shutil.rmtree(d, ignore_errors=True)


def compress(path, out_dir):
    """Returns (out_path, info dict). Raises ValueError with a plain message."""
    try:
        from PIL import Image
    except ImportError:
        raise ValueError("Pillow is not installed, so images cannot be read.")
    size = os.path.getsize(path)
    if size > MAX_BYTES:
        raise ValueError("Image is too large (%d MB, limit %d MB)." % (size // 1048576, MAX_BYTES // 1048576))
    try:
        with Image.open(path) as im:
            w, h = im.size
            if w * h > MAX_PIXELS:
                raise ValueError("Image has too many pixels (%dx%d)." % (w, h))
            im.seek(0)
            im = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
            if im.mode == "RGBA":
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[3])
                im = bg
            im.thumbnail((LONG_SIDE, LONG_SIDE))
            out = os.path.join(out_dir, "img_%d.jpg" % (_state["count"] + 1))
            im.save(out, "JPEG", quality=QUALITY, optimize=True)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("Image could not be read (corrupt or unsupported): %s" % e)
    return out, {"orig": (w, h), "sent": im.size, "kb": os.path.getsize(out) // 1024, "orig_kb": size // 1024}


def attach(path, controller):
    """Compress an image and queue it for the model. Returns the tool result text."""
    if _state["count"] >= MAX_PER_TURN:
        return "ERROR: Image limit reached (%d per turn). Read the rest next turn." % MAX_PER_TURN
    if controller is None:
        return "ERROR: No browser session is connected, so the image cannot be sent."
    try:
        if not _state["dir"]:
            _state["dir"] = tempfile.mkdtemp(prefix="bf_img_")
        out, info = compress(path, _state["dir"])
    except ValueError as e:
        return "ERROR: %s" % e
    except Exception as e:
        return "ERROR: Image could not be prepared: %s" % e
    _state["count"] += 1
    pend = list(getattr(controller, "pending_attachments", None) or [])
    pend.append(out)
    controller.pending_attachments = pend
    return ("Image attached: %s %dx%d -> %dx%d, %d KB. %d/%d."
            % (os.path.basename(path), info["orig"][0], info["orig"][1],
               info["sent"][0], info["sent"][1], info["kb"], _state["count"], MAX_PER_TURN))
