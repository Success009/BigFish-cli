# debuglog.py - Compact rolling debug log (max 1000 lines, single file, per-instance)
import os, time, threading

import paths  # noqa: E402
_LOG_PATH = os.path.join(paths.DATA_DIR, ".bigfish_debug.log")
_MAX_LINES = 1000
_lock = threading.Lock()
_line_count = [None]  # in-memory count; None = not yet counted
_session_id = f"S{int(time.time())}"

def _ensure_dir():
    os.makedirs(os.path.dirname(_LOG_PATH), exist_ok=True)

def init():
    """Keep the previous log as .prev, then start fresh for this instance."""
    global _LOG_PATH
    try:
        import instance
        if instance.slot():
            # other running instances get their own log so they never overwrite each other's
            _LOG_PATH = os.path.join(paths.DATA_DIR, ".bigfish_debug.%d.log" % instance.slot())
    except Exception:
        pass
    _ensure_dir()
    with _lock:
        try:
            if os.path.exists(_LOG_PATH):
                os.replace(_LOG_PATH, _LOG_PATH + ".prev")
        except Exception:
            pass
        with open(_LOG_PATH, 'w') as f:
            f.write(f"[{_ts()}] === BigFish Debug Log (session {_session_id}) ===\n")

def _ts():
    return time.strftime("%H:%M:%S")

def log(tag, msg):
    """Append one compact line. Auto-truncate if > MAX_LINES."""
    line = f"[{_ts()}][{tag}] {msg}\n"
    with _lock:
        try:
            _ensure_dir()
            with open(_LOG_PATH, 'a') as f:
                f.write(line)
            # Truncate if too big. Counted in memory; the file is only read
            # when the count passes the limit by a margin (self-correcting).
            _line_count[0] = (_line_count[0] or 0) + 1
            if _line_count[0] > _MAX_LINES + 50:
                with open(_LOG_PATH, 'r') as f:
                    lines = f.readlines()
                lines = lines[-_MAX_LINES:]
                with open(_LOG_PATH, 'w') as f:
                    f.writelines(lines)
                _line_count[0] = len(lines)
        except Exception:
            pass

def path():
    return _LOG_PATH

# ---- Freeze diagnostics: heartbeat + watchdog + SIGUSR1 stack dump ----
DUMP_PATH = os.path.join(paths.DATA_DIR, "freeze_dump.txt")
_hb = [time.time()]
_prompt_open = [False]
_wd_started = [False]
_dump_f = [None]

def heartbeat():
    _hb[0] = time.time()

def set_prompt_open(value):
    _prompt_open[0] = bool(value)
    _hb[0] = time.time()

def start_watchdog(limit=6.0):
    """While the prompt is open, dump all thread stacks if it stops redrawing.
    Also dumps on demand: kill -USR1 <pid>. Output: freeze_dump.txt."""
    if _wd_started[0]:
        return
    _wd_started[0] = True
    import faulthandler, signal
    try:
        _ensure_dir()
        _dump_f[0] = open(DUMP_PATH, 'a')
        if hasattr(signal, 'SIGUSR1'):
            faulthandler.register(signal.SIGUSR1, file=_dump_f[0], all_threads=True)
    except Exception:
        return

    def _run():
        last = 0.0
        while True:
            time.sleep(2)
            try:
                now = time.time()
                if _prompt_open[0] and now - _hb[0] > limit and now - last > 60:
                    last = now
                    log("WATCHDOG", "prompt not redrawn for %.0fs, dumping stacks to freeze_dump.txt" % (now - _hb[0]))
                    _dump_f[0].write("\n=== %s prompt frozen %.0fs ===\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), now - _hb[0]))
                    _dump_f[0].flush()
                    faulthandler.dump_traceback(file=_dump_f[0], all_threads=True)
                    _dump_f[0].flush()
                    try:
                        import shutil
                        shutil.copyfile(_LOG_PATH, os.path.join(os.path.dirname(DUMP_PATH), "freeze_log_%s.log" % time.strftime("%Y%m%d_%H%M%S")))
                    except Exception:
                        pass
            except Exception:
                pass

    threading.Thread(target=_run, daemon=True, name="bf-watchdog").start()
