#!/usr/bin/env python3
"""PreToolUse on web searches and research subagents: before Claude searches the web (WebSearch, a Firecrawl search
or agent) or hands research to a subagent (Agent), one embedding of the query, and the closest saved notes, memories
and docs are added to the context when the match is clearly close: "you already know this, read it first".

Same selection as implicit recall (scripts/implicit.py: similarity threshold + shared distinctive words), each file at
most once per session. For Agent, project docs (README...) are left out: a coding subagent's brief always resembles
its repo's README, which is noise; studies and memories are what a research brief tends to redo.

Adds context only, never blocks or delays the tool beyond the embedding timeout. HINDSIGHT_RESEARCH=0 turns it off.
"""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import _common  # noqa: E402,F401  (puts scripts/ on the path)

SEEN_DIR = os.path.expanduser("~/.cache/hindsight/research-seen")


def query_of(tool, inp):
    if tool == "Agent":
        return (inp.get("description") or "") + ". " + (inp.get("prompt") or "")[:600], {"memory", "note"}
    q = inp.get("query") or inp.get("prompt") or ""
    return q, {"memory", "note", "doc"}


def seen_file(session_id):
    return os.path.join(SEEN_DIR, re.sub(r"[^\w-]", "", session_id or "no-session"))


def main():
    if os.environ.get("HINDSIGHT_RESEARCH", "").strip().lower() in ("0", "off", "false", "no"):
        return
    try:
        d = json.load(sys.stdin)
    except Exception:
        return
    tool = d.get("tool_name") or ""
    query, kinds = query_of(tool, d.get("tool_input") or {})
    if len(re.findall(r"\w+", query)) < 3:
        return
    import implicit as I
    if not I.enabled():
        return
    try:
        q = I.embed_query(I.redact(query[:1000]), float(os.environ.get("HINDSIGHT_IMPLICIT_TIMEOUT", I.DEFAULT_TIMEOUT)))
    except OSError:
        I.warm_up()
        return
    threshold = float(os.environ.get("HINDSIGHT_RESEARCH_THRESHOLD", I.DEFAULT_THRESHOLD))
    shared = int(os.environ.get("HINDSIGHT_IMPLICIT_MIN_SHARED", I.DEFAULT_SHARED))
    picked = I.select(q, query, kinds, threshold, shared, d.get("session_id"))
    if not picked:
        return
    f = seen_file(d.get("session_id"))
    try:
        seen = set(open(f).read().split("\n"))
    except OSError:
        seen = set()
    fresh = [(m, s) for m, s in picked if I.where(m).rsplit(":", 1)[0] not in seen]
    if not fresh:
        return
    try:
        os.makedirs(SEEN_DIR, exist_ok=True)
        with open(f, "a") as fh:
            fh.write("".join(I.where(m).rsplit(":", 1)[0] + "\n" for m, _ in fresh))
    except OSError:
        pass
    lines = [f"- {I.where(m)} ({m['kind']}, sim {s:.2f}): {I.snippet(m)}" for m, s in fresh]
    what = "this research brief" if tool == "Agent" else "this web search"
    ctx = (f"[hindsight] Already known, close to {what}: read these first and search only for what they do not "
           "cover (if the subagent should use them, put their paths in its brief):\n" + "\n".join(lines))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": ctx}},
                     ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
