"""Multi-instance registry: several `bf` can run at once without clashing.

Each running instance writes data/instances/<pid>.json with its slot, its Chrome debug port and
the one account (Chrome profile folder) it currently holds. All instances read the same folder,
so they can see each other. Stale files (dead pids) are removed on every read.

  * slot 0 = the first instance: port 9222 and the main Chrome folder (old behaviour).
  * slot N = later instances: own free port (9400 and up) and an overlay Chrome folder whose
    profile folders are symlinks to the main ones (one Chrome process per data folder).
  * An account is held by one instance at a time (claim_profile). Transfers skip held accounts.

Unregistered process (tests, scripts): port 9222, main folder, every claim succeeds.
Standard library only. Linux and macOS; on Windows no other instance is ever detected.
"""
import os
import json
import time
import socket
import atexit
import shutil

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

import paths  # noqa: E402

DIR = os.path.join(paths.DATA_DIR, "instances")
MAIN_PORT = 9222
BASE_PORT = 9400
LAST_PORT = 9999
_me = {"pid": None, "slot": 0, "port": MAIN_PORT, "profile": None, "provider": None, "started": 0, "extra": []}
SKIP_DIRS = ("Cache", "Code Cache", "GPUCache", "Service Worker")


def _alive(pid):
    if os.name == "nt":
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False
    return True


class _Lock:
    """Exclusive lock on the registry folder, held only for a short read-modify-write."""

    def __enter__(self):
        os.makedirs(DIR, exist_ok=True)
        self.f = open(os.path.join(DIR, ".lock"), "a+")
        if fcntl:
            fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        try:
            if fcntl:
                fcntl.flock(self.f, fcntl.LOCK_UN)
        finally:
            self.f.close()


def _read_live():
    """Records of all live instances (this one included). Removes files of dead ones."""
    out = []
    try:
        names = os.listdir(DIR)
    except OSError:
        return out
    for n in names:
        if not n.endswith(".json"):
            continue
        p = os.path.join(DIR, n)
        try:
            with open(p, "r", encoding="utf-8") as f:
                rec = json.load(f)
            if not _alive(rec.get("pid")):
                os.remove(p)
                continue
            out.append(rec)
        except Exception:
            continue
    return out


def _write_mine():
    rec = {k: _me[k] for k in ("pid", "slot", "port", "profile", "provider", "started", "extra")}
    rec["updated"] = time.time()
    path = os.path.join(DIR, "%d.json" % _me["pid"])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f)
    os.replace(tmp, path)


def _port_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _pick_port(taken):
    for p in range(BASE_PORT, LAST_PORT + 1):
        if p not in taken and _port_free(p):
            return p
    raise RuntimeError("no free Chrome debug port in %d-%d" % (BASE_PORT, LAST_PORT))


def register():
    """Claim a slot and a port for this process. Safe to call twice."""
    if _me["pid"] == os.getpid():
        return dict(_me)
    with _Lock():
        live = _read_live()
        used = {r.get("slot") for r in live}
        slot = 0
        while slot in used:
            slot += 1
        port = MAIN_PORT if slot == 0 else _pick_port({r.get("port") for r in live})
        _me.update(pid=os.getpid(), slot=slot, port=port, profile=None, provider=None, started=time.time(), extra=[])
        if slot:
            shutil.rmtree(os.path.join(DIR, "chrome_%d" % slot), ignore_errors=True)  # stale copy of a dead instance
        _write_mine()
    return dict(_me)


def release():
    """Remove this instance's record (also runs at exit)."""
    if _me["pid"] == os.getpid():
        try:
            os.remove(os.path.join(DIR, "%d.json" % _me["pid"]))
        except OSError:
            pass
        if _me["slot"]:
            shutil.rmtree(os.path.join(DIR, "chrome_%d" % _me["slot"]), ignore_errors=True)


atexit.register(release)


def slot():
    return _me["slot"]


def port():
    return _me["port"]


def others():
    """Records of the other live instances."""
    if _me["pid"] is None:
        return []
    return [r for r in _read_live() if r.get("pid") != _me["pid"]]


def claimed_by_others():
    """{profile_folder: slot} for accounts another live instance holds right now."""
    out = {}
    for r in others():
        for p in [r.get("profile")] + list(r.get("extra") or []):
            if p:
                out[p] = r.get("slot")
    return out


def hold_extra(profile):
    """Hold an account for a sub-agent of this instance. False if another instance holds it."""
    if _me["pid"] != os.getpid():
        return True
    with _Lock():
        for r in _read_live():
            if r.get("pid") != _me["pid"] and (r.get("profile") == profile or profile in (r.get("extra") or [])):
                return False
        if profile not in _me["extra"]:
            _me["extra"].append(profile)
        _write_mine()
    return True


def drop_extra(profile):
    if _me["pid"] != os.getpid():
        return
    with _Lock():
        if profile in _me["extra"]:
            _me["extra"].remove(profile)
            _write_mine()


def claim_profile(profile, provider=None):
    """Hold `profile` for this instance (dropping the previous one). False if another instance holds it."""
    if _me["pid"] != os.getpid():
        return True
    with _Lock():
        for r in _read_live():
            if r.get("pid") != _me["pid"] and (r.get("profile") == profile or profile in (r.get("extra") or [])):
                return False
        _me["profile"] = profile
        _me["provider"] = provider
        _write_mine()
    return True


def chrome_dir(main_dir, profile=None):
    """Chrome data folder this instance launches with. Slot 0 uses the main folder.
    Other slots get a small folder of shortcuts (symlinks) to the real profile folders,
    so no account data is copied and all logins stay in the main folder."""
    if _me["pid"] is None or _me["slot"] == 0:
        return main_dir
    dest = os.path.join(DIR, "chrome_%d" % _me["slot"])
    try:
        os.makedirs(dest, exist_ok=True)
        for name in os.listdir(main_dir):
            if name == "Default" or name.startswith("Profile "):
                link = os.path.join(dest, name)
                if not os.path.lexists(link):
                    os.symlink(os.path.join(main_dir, name), link)
        ls = os.path.join(main_dir, "Local State")
        if os.path.isfile(ls):
            shutil.copy2(ls, os.path.join(dest, "Local State"))
    except OSError:
        pass
    return dest
