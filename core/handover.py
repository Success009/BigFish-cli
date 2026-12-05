"""Handover packet for account transfers (state version, 2026-11-23, about 5k tokens).

Keeps: the last 4 user prompts in full (the pending one up to 7000 chars, head and tail), the model
replies around them, a STATE block (jobs, log paths, hosts, saved output files), the files read and
edited, and the last tool results with their start and end kept (results are at the end).
Drops: old prompts, prompts that never got a reply (except the final pending one).
"""
import os, re, json
import session
from profiles import get_latest_session

# Tuning constants (measured values are in docs/HANDOVER_TUNING.md)
KEEP_PROMPTS = 4            # user prompts kept in full
PROMPT_CAP = 4000           # max chars of one kept prompt
PENDING_CAP = 7000          # max chars of the final pending prompt
OLDER_PROMPT_CAP = 300
OLDER_PROMPTS_MAX = 0       # no old prompts: project history lives in the markdown files
GOAL_CAP = 0                # no initial goal either
DIALOGUE_BUDGET = 11500     # chars for the dialogue part
REPLY_CAPS = (3000, 2200, 1600, 1100, 700, 400)   # tried in order until the dialogue fits
AFTER_PROMPT_REPLIES = 3    # model replies kept right after each kept prompt
TAIL_REPLIES = 4            # extra model replies kept at the very end
TOTAL_BUDGET = 19000        # chars for the whole packet (about 5k tokens)
MAX_TOOL_ACTIONS = 10       # tool results considered for the tool section
TOOL_CAP = 900              # chars of one tool result (start and end kept)
TOOL_BUDGET_MIN = 2500
TOOL_BUDGET_MAX = 7000
RECENT_ACTIONS = MAX_TOOL_ACTIONS
SNIPPET_ACTIONS = 3
SNIPPET_CHARS = 200

_ERR_RE = re.compile(r"Traceback|Error|ERROR|FAILED|No such file|Permission denied|exit code|not found|denied|refused")
_HDR_END_RE = re.compile(r"(?:'|\))\.?\s*Result:\s*\n?")


def load_session_by_filename(filename):
    """Loads and parses a session JSON file directly by filename."""
    session_dir = session.SESSION_DIR
    filepath = os.path.join(session_dir, filename)
    try:
        with open(filepath, 'r') as f:
            data = json.load(f)
        url = data.get("url")
        preview = data.get("preview", "")
        history = data.get("history", list())
        cwd = data.get("cwd", os.getcwd())
        email = data.get("email", "Unknown Profile")
        profile_dir = data.get("profile_dir", "Default")
        return url, filename, preview, history, cwd, email, profile_dir
    except Exception:
        return None, None, None, list(), os.getcwd(), "Unknown Profile", "Default"


def _trunc(s, n):
    s = (s or "").strip()
    if len(s) <= n:
        return s
    h = int(n * 0.65)
    return s[:h] + "\n... [middle cut] ...\n" + s[-(n - h):]


def _ht(s, n, head=0.4):
    """Keep the start and the end of a text; the end usually holds the result."""
    s = (s or "").strip()
    if len(s) <= n:
        return s
    h = int(n * head)
    return s[:h] + "\n... [cut] ...\n" + s[-(n - h):]


def _collapse(text):
    """Collapse runs of identical lines so repeated output does not use the budget."""
    out, prev, n = [], None, 0
    for ln in (text or "").split("\n"):
        if ln == prev:
            n += 1
            continue
        if n:
            out.append("   ... (x%d)" % (n + 1))
        out.append(ln)
        prev, n = ln, 0
    if n:
        out.append("   ... (x%d)" % (n + 1))
    return "\n".join(out)


def _parse_tool(content):
    """Split a stored tool turn into (tool, target, body). The target may contain quotes."""
    content = content or ""
    if not content.startswith("Ran '"):
        return "", "", content.strip()
    q = content.find("'", 5)
    if q < 0:
        return "", "", content.strip()
    tool = content[5:q].strip()
    rest = content[q + 1:]
    m = _HDR_END_RE.search(rest)
    if not m:
        return tool, "", rest.strip()
    head = rest[:m.start()]
    if head.startswith(" on '"):
        target = head[5:]
    elif head.strip().startswith("("):
        target = head.strip()[1:]
    else:
        target = head.strip()
    return tool, target.strip(), rest[m.end():].strip()


_BOX_RE = re.compile(r"[\u2500-\u257f]")
_BOILER = "Please review the transferred context blueprint"
_SKILL_RE = re.compile(r"=== ACTIVE SKILL: .*?=== END SKILL ===\s*", re.S)
_MARK_RE = re.compile(r"\s*\[SYS_MARKER_\d+\]\s*$")


def _clean_user(text):
    """Remove pasted terminal box frames and the harness marker from a user prompt."""
    text = _SKILL_RE.sub("", text or "")   # skill text is never kept in the packet; /transfer sends it once itself
    text = _MARK_RE.sub("", text)
    out = []
    for ln in text.split("\n"):
        if _BOX_RE.search(ln):
            ln = re.sub(r"\s{2,}", " ", _BOX_RE.sub("", ln)).strip()
            if not ln:
                continue
        out.append(ln)
    return "\n".join(out)


def _collect_turns(chat_history, cumulative_history, current_session_file):
    turns, seen = [], set()

    def add(t):
        if not isinstance(t, dict):
            return
        role, content = t.get("role"), t.get("content", "")
        if role not in ("User", "AI", "System") or not content:
            return
        if role == "User":
            content = _clean_user(content)
            if not content.strip() or content.lstrip().startswith(_BOILER):
                return
        sig = (role, content[:120], content[-120:], len(content))
        if sig not in seen:
            seen.add(sig)
            turns.append({"role": role, "content": content})

    target = current_session_file or get_latest_session()
    if target:
        try:
            saved = load_session_by_filename(target)[3]
            for item in saved or []:
                add(item)
        except Exception:
            pass
    for item in cumulative_history or []:
        add(item)
    for item in chat_history or []:
        add(item)
    return turns


def _drop_unanswered(turns):
    """A prompt with no model reply before the next prompt was cancelled: leave it out.
    The final prompt is kept even without a reply (it is the pending task)."""
    user_idx = [i for i, t in enumerate(turns) if t["role"] == "User"]
    keep = set(range(len(turns)))
    for n, i in enumerate(user_idx):
        if n == len(user_idx) - 1:
            break
        nxt = user_idx[n + 1]
        if not any(turns[j]["role"] == "AI" for j in range(i + 1, nxt)):
            keep.discard(i)
    return [t for i, t in enumerate(turns) if i in keep]


def _file_activity(turns):
    modified, reads = [], {}
    for t in turns:
        if t["role"] != "System":
            continue
        tool, target, body = _parse_tool(t["content"])
        m = re.search(r"Successfully (?:wrote \d+ characters to|edited(?: large block in)?) ([^\s\n]+)", body)
        if tool in ("write_file", "edit_file") or m:
            p = (m.group(1).rstrip(".") if m else target)
            if p and "\n" not in p and len(p) < 300 and p not in modified:
                modified.append(p)
        if tool in ("read_file", "search_text"):
            r = re.search(r"Reading lines (\d+) to (\d+)", body)
            p = target
            if not p:
                mp = re.search(r"\bin (/[^\s]+)", body[:300])
                p = mp.group(1) if mp else ""
            if p and "\n" not in p and len(p) < 300:
                rng = reads.setdefault(p, [])
                label = "%s-%s" % (r.group(1), r.group(2)) if r else "all"
                if label not in rng:
                    rng.append(label)
    return modified, reads


def _action_entry(t, with_snippet):
    tool, target, body = _parse_tool(t["content"])
    body = _collapse(body)
    first = body.split("\n")[0].strip()
    if tool == "run_command":
        lines = [l.strip() for l in body.split("\n") if l.strip()]
        outcome = " | ".join(lines[:3])[:SNIPPET_CHARS]
    elif tool == "read_file":
        outcome = "Read and inspected code in %s" % (target or "file")
    else:
        outcome = first[:200]
    entry = "[Action Executed by Previous Model]:\n- Tool: `%s`\n- Target / Command: `%s`\n- Outcome: %s" % (
        tool or "Action", target[:200] if target else "N/A", outcome)
    if with_snippet and body and len(body) > len(outcome):
        entry += "\n- Output Snippet:\n```\n%s\n```" % body[:SNIPPET_CHARS].strip()
    return entry


def _tool_entry(t, cap):
    """One tool result with its start and end kept, so counts, exit codes and paths survive."""
    tool, target, body = _parse_tool(t["content"])
    body = _collapse(body)
    tgt = (target or "N/A")
    tgt = tgt if len(tgt) <= 400 else tgt[:260] + " ... " + tgt[-120:]
    head = "[Action Executed by Previous Model]:\n- Tool: `%s`\n- Target / Command: `%s`" % (tool or "Action", tgt)
    if tool == "read_file":
        m = re.search(r"Reading lines (\d+) to (\d+) of (\d+)", body)
        out = "read lines %s-%s of %s (content not kept)" % m.groups() if m else "read (content not kept)"
        return head + "\n- Result: " + out
    if tool in ("write_file", "edit_file"):
        return head + "\n- Result: " + (body.split("\n")[0].strip()[:200] or "ok")
    if tool == "run_command" and re.match(r"\s*(dmesg|journalctl)\b", target or ""):
        return head + "\n- Result: " + (body.split("\n")[0].strip()[:120] or "(empty)")
    c = int(cap * 1.5) if _ERR_RE.search(body) else cap
    entry = head + "\n- Result:\n" + (_ht(body, c) or "(empty)")
    sv = re.search(r"saved to:\s*(\S+)", body)
    if sv:
        entry += "\n- Full output file: " + sv.group(1)
    return entry


def _tool_section(turns, budget):
    actions = [t for t in turns if t["role"] == "System"][-MAX_TOOL_ACTIONS:]
    entries, used = [], 0
    for t in reversed(actions):
        e = _tool_entry(t, TOOL_CAP)
        if entries and used + len(e) > budget:
            e = _tool_entry(t, 250)
            if used + len(e) > budget:
                break
        entries.append(e)
        used += len(e) + 2
    entries.reverse()
    return "\n\n".join(entries)


def _state_hints(turns):
    """Facts a model needs to continue tool-heavy work: jobs, log paths, hosts, saved outputs."""
    recent = turns[-40:]
    jobs, hosts, saved = {}, [], []
    for t in recent:
        text = t["content"]
        lg = re.search(r"(/[^\s'\"`]+\.log)", text)
        for m in re.finditer(r"\bjob_[0-9a-f]{4,}\b", text):
            jid = m.group(0)
            jobs[jid] = lg.group(1) if lg else jobs.get(jid, "")
        for m in re.finditer(r"saved to:\s*(\S+)", text):
            if m.group(1) not in saved:
                saved.append(m.group(1))
        if t["role"] == "System":
            tool, target, _ = _parse_tool(text)
            if tool == "run_command":
                mh = re.search(r"\bssh\s+(?:-\S+\s+)*([A-Za-z0-9_.@-]+)\s", target + " ")
                if mh and mh.group(1) not in hosts:
                    hosts.append(mh.group(1))
    lines = []
    if jobs:
        lines.append("- Background jobs seen: " + "; ".join(
            ("%s (log path seen nearby: %s)" % (j, l)) if l else j for j, l in list(jobs.items())[-5:]))
    if hosts:
        lines.append("- Remote hosts used with ssh: " + ", ".join(hosts[-3:]))
    if saved:
        lines.append("- Command output saved to files: " + "; ".join(saved[-2:]))
    return "\n".join(lines) if lines else "- None detected. Re-check running state with a command before relying on it."


def _dialogue(turns, cap):
    user_idx = [i for i, t in enumerate(turns) if t["role"] == "User"]
    if not user_idx:
        return ""
    last = user_idx[-KEEP_PROMPTS:]
    older = user_idx[:-KEEP_PROMPTS]
    out = []
    first_user = turns[user_idx[0]]["content"]
    if GOAL_CAP and user_idx[0] not in last:
        out.append("=== INITIAL PROJECT GOAL ===\n" + _trunc(first_user, GOAL_CAP))
    older = [i for i in older if i != user_idx[0]][-OLDER_PROMPTS_MAX:] if OLDER_PROMPTS_MAX else []
    if older:
        out.append("=== EARLIER USER PROMPTS (shortened) ===\n" + "\n".join(
            "- " + _trunc(turns[i]["content"], OLDER_PROMPT_CAP).replace("\n", " ") for i in older))
    start = last[0]
    prev_ai = next((turns[j] for j in range(start - 1, -1, -1) if turns[j]["role"] == "AI"), None)
    if prev_ai:
        out.append("[Model reply before these prompts]:\n" + _trunc(prev_ai["content"], cap))
    bounds = last + [len(turns)]
    ai_all = [j for j, t in enumerate(turns) if t["role"] == "AI" and j > start]
    tail = set(ai_all[-TAIL_REPLIES:])
    for n, ui in enumerate(last):
        pending = (n == len(last) - 1 and ui == user_idx[-1]
                   and not any(turns[j]["role"] == "AI" for j in range(ui + 1, len(turns))))
        label = "[User Request (pending, no reply yet)]" if pending else "[User Request]"
        if pending:
            ptxt = _ht(turns[ui]["content"], PENDING_CAP, 0.5)
        else:
            ptxt = _trunc(turns[ui]["content"], PROMPT_CAP)
        out.append("%s:\n%s" % (label, ptxt))
        ais = [j for j in range(ui + 1, bounds[n + 1]) if turns[j]["role"] == "AI"]
        ais = [j for j in ais if not any(turns[k]["role"] == "User" for k in range(ui + 1, j))]
        keep = set(ais[:AFTER_PROMPT_REPLIES]) | ({ais[-1]} if ais else set()) | (tail & set(ais))
        shown = False
        for j in ais:
            if j in keep:
                out.append("[Model reply]:\n" + _trunc(turns[j]["content"], cap))
                shown = True
            elif shown:
                shown = False
                out.append("... [intermediate model steps omitted] ...")
    return "\n\n".join(out)


_HEADER = """=== MODEL CONTEXT TRANSFER & HANDOVER BLUEPRINT ===

You are continuing work that a previous model started on another account. The user does not see this packet.
- First answer the last [User Request] below (marked pending if it has no reply). Earlier requests are context.
- Everything here is shortened. Tool results keep their start and end. If something the user refers to is not in this packet, do not guess and do not invent it: check on disk (logs, files, jobs named in STATE) or say plainly that you do not have it.
- Do not redo finished work. Re-check live state with a command before acting on it.
- YOU ARE THE AI AGENT, NOT THE SYSTEM HARNESS: the harness runs your tags and sends the real output next turn. Never write tool results yourself.
- OUTPUT SYNTAX (ONE TAG PER TOOL): follow the system prompt. Stop after your last tag.
- INSPECT RELEVANT CODE BEFORE CONTINUING: read files from disk before editing them.
- If IMMEDIATE_OBJECTIVES_AND_PROCESSES.md exists in the project folder, read its first 40 lines (the CURRENT TASK block). The rest of that file is long background.
"""


def compile_handover_packet(chat_history, available_profiles=None, current_active_profile_dir=None, current_session_file=None, cumulative_history=None):
    """About 5k tokens: last prompts and the replies around them, state, file activity, recent tool results."""
    turns = _drop_unanswered(_collect_turns(chat_history, cumulative_history, current_session_file))

    body = ""
    for cap in REPLY_CAPS:
        body = _dialogue(turns, cap)
        if len(body) <= DIALOGUE_BUDGET:
            break
    if len(body) > DIALOGUE_BUDGET:
        body = body[:DIALOGUE_BUDGET // 3] + "\n... [cut to fit] ...\n" + body[-(DIALOGUE_BUDGET * 2 // 3):]

    modified, reads = _file_activity(turns)
    cmds = []
    for t in turns:
        if t["role"] == "System":
            tool, target, _ = _parse_tool(t["content"])
            if tool == "run_command" and target:
                c = " ".join(target.split())[:120]
                if c not in cmds:
                    cmds.append(c)

    mod_str = ", ".join(modified[-10:]) if modified else "None"
    read_str = "; ".join("%s (lines %s)" % (p, ", ".join(r[-3:])) for p, r in list(reads.items())[-6:]) if reads else "None"
    cmd_str = " || ".join(cmds[-3:]) if cmds else "None"
    state = _state_hints(turns)

    front = """%s
=== STATE (detected from the last turns) ===
%s

=== FILE ACTIVITY ===
- Edited / written files: %s
- Files read (line ranges): %s
- Recent commands: %s

=== CONVERSATION (last prompts and nearby replies) ===
%s

=== RECENT TOOL ACTIONS ===
""" % (_HEADER, state, mod_str, read_str, cmd_str, body)
    tool_budget = min(TOOL_BUDGET_MAX, max(TOOL_BUDGET_MIN, TOTAL_BUDGET - len(front)))
    act_txt = _tool_section(turns, tool_budget)
    return front + (act_txt or "None") + "\n"
