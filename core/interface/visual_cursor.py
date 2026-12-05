"""Move the cursor one visual row up or down in a prompt whose text wraps at the terminal width.
Pure function so it can be tested. Returns the new cursor position, or None at the first/last row
(the caller then goes to history)."""


def _rows(text, width, prefix):
    rows, base = [], 0
    for i, line in enumerate(text.split("\n")):
        first = max(1, width - prefix) if i == 0 else max(1, width)
        start = 0
        cap = first
        while True:
            end = min(len(line), start + cap)
            rows.append((base + start, base + end, i == 0 and start == 0))
            if end >= len(line):
                break
            start = end
            cap = max(1, width)
        base += len(line) + 1
    return rows


def move_vertical(text, pos, width, prefix, direction):
    rows = _rows(text, width, prefix)
    cur = len(rows) - 1
    for n, (s, e, _f) in enumerate(rows):
        if s <= pos < e or (pos == e and (n == len(rows) - 1 or rows[n + 1][0] > e + 0 and text[e:e + 1] == "\n")):
            cur = n
            break
    s, e, first = rows[cur]
    vcol = (pos - s) + (prefix if first else 0)
    tgt = cur + direction
    if tgt < 0 or tgt >= len(rows):
        return None
    ts, te, tfirst = rows[tgt]
    col = max(0, vcol - (prefix if tfirst else 0))
    return ts + min(col, te - ts)
