"""Claude Code: one transcript per session, <config>/projects/<project>/<session>.jsonl (other agents that write the
same format, listed in HINDSIGHT_EXTRA_PROJECT_DIRS, are read too)."""
import collections
import json
import re

from signals import redact

SYS = ("<task-notification", "<system-reminder", "<local-command-stdout", "<local-command-caveat", "Caveat:",
       "<bash-stdout", "<bash-stderr", "[Image", "Base directory for this skill")
REJECT = re.compile(r"the user said:\s*(.*)", re.S)


def _text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(x.get("text", "") if x.get("type") == "text" else "[image]"
                     for x in content or [] if isinstance(x, dict) and x.get("type") in ("text", "image"))


def distill(path):
    """Ordered events of one session: A (Claude's last words), T (tools), U/Q (user), R (rejection), X (interrupt)."""
    ev, last, tools, meta = [], "", collections.Counter(), {"first": None, "last": None, "title": "", "cwd": ""}

    def flush():
        if last:
            ev.append(("A", redact(last.strip())[-600:]))
        if tools:
            ev.append(("T", ", ".join(f"{k}x{v}" for k, v in tools.most_common(8))))

    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        t, ts = d.get("type"), d.get("timestamp")
        if not isinstance(ts, str):          # everything downstream compares and slices timestamps as text
            ts = None
        if not isinstance(d.get("message"), dict):
            d["message"] = {}
        if ts:
            meta["first"] = meta["first"] or ts
            meta["last"] = ts
        if t == "ai-title" and not meta["title"]:
            title = d.get("title") or d.get("aiTitle") or ""
            meta["title"] = redact(title)[:200] if isinstance(title, str) else ""
        if isinstance(d.get("cwd"), str) and d["cwd"] and not meta["cwd"]:
            meta["cwd"] = d["cwd"]
        if t == "user" and str(d.get("entrypoint", "")).startswith("sdk"):
            meta["sdk"] = True
        if d.get("isSidechain"):
            continue
        if t == "assistant":
            for x in d["message"].get("content") if isinstance(d["message"].get("content"), list) else []:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text" and x.get("text", "").strip():
                    last = x["text"]
                elif x.get("type") == "tool_use":
                    n = x.get("name", "?")
                    if n == "Bash":
                        c = ((x.get("input") or {}).get("command") or "").split()
                        n = "Bash:" + (c[0] if c and re.fullmatch(r"[\w./-]{1,30}", c[0]) else "...")
                    tools[n] += 1
        elif t == "user":
            c = d["message"].get("content")
            if isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                for x in c:
                    if not isinstance(x, dict) or x.get("type") != "tool_result":
                        continue
                    body = x.get("content")
                    body = body if isinstance(body, str) else _text(body) if body else ""
                    if "doesn't want to proceed" in body or "tool use was rejected" in body:
                        m = REJECT.search(body)
                        flush(); last = ""; tools.clear()
                        ev.append(("R", redact((m.group(1) if m else "(rejected, no reason given)").strip())[:1500], ts))
                continue
            if d.get("isMeta") or d.get("isCompactSummary"):
                continue
            txt = _text(c).strip()
            if not txt:
                continue
            if "[Request interrupted by user" in txt:
                ev.append(("X", "interrupted", ts))
                continue
            if txt.startswith(SYS) and "<command-name>" not in txt:
                continue
            m = re.search(r"<command-name>(.*?)</command-name>", txt, re.S)
            if m:
                a = re.search(r"<command-args>(.*?)</command-args>", txt, re.S)
                txt = f"{m.group(1).strip()} {a.group(1).strip() if a else ''}".strip()
            flush(); last = ""; tools.clear()
            ev.append(("U", redact(txt)[:2500], ts))
        elif t == "attachment" and (d.get("attachment") or {}).get("type") == "queued_command":
            p = d["attachment"].get("prompt")
            p = p if isinstance(p, str) else _text(p)
            if p and not p.lstrip().startswith(SYS):
                ev.append(("Q", redact(p)[:1500], ts))
    return ev, meta
