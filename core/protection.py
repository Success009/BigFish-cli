"""Guards that keep a failure from crashing the CLI: the error is reported, the CLI carries on."""


def safe_call(fn, *args, default=None, report=None, label="", **kwargs):
    """Run fn. On any error call report(message) and return default."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        if report:
            try:
                report("%s failed: %s" % (label or getattr(fn, "__name__", "action"), e))
            except Exception:
                pass
        return default
