"""opencode: the SQLite database $XDG_DATA_HOME/opencode/opencode.db (or HINDSIGHT_OPENCODE_DB), opened read-only.

Checked against opencode 2.6.7: tables session_v2 and session_message (types user, assistant, ...; synthetic and system
rows are not yours and are skipped), tool and text parts inline or in session_part. The earlier session / message / part
tables are read for sessions absent from session_v2. Child sessions (subagents) are skipped.
"""
import json
import os
import sqlite3

from . import common


def database():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.environ.get("HINDSIGHT_OPENCODE_DB") or os.path.join(base, "opencode", "opencode.db")


def connect():
    db = sqlite3.connect(f"file:{database()}?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def tables(db):
    return {r[0] for r in db.execute("select name from sqlite_master where type = 'table'")}


def data(row):
    try:
        value = json.loads(row["data"])
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def add_reply(s, parts, time):
    text = common.text_of(parts, ("text",))
    s.agent(text)
    for part in parts:
        if part.get("type") == "tool":
            state = part.get("state") or {}
            asked = state.get("input")
            s.tool(part.get("name") or part.get("tool"), asked.get("command", "") if isinstance(asked, dict) else "")


def read(session, legacy):
    s = common.Session()
    db = connect()
    try:
        s.meta["cwd"] = session["directory"] or ""
        s.title(session["title"])
        key = session["id"]
        if legacy:
            query = "select id, data, time_created from message where session_id = ? order by time_created, id"
        else:
            query = "select id, type, data, time_created from session_message where session_id = ? order by seq"
        split = not legacy and "session_part" in tables(db)
        for row in db.execute(query, (key,)).fetchall():
            value, time = data(row), common.iso(row["time_created"])
            s.seen(time)
            kind = value.get("role") if legacy else row["type"]
            if legacy:
                parts = [data(p) for p in db.execute("select data from part where message_id = ? order by id", (row["id"],))]
            else:
                parts = value.get("content") or []
                if split and kind == "assistant" and not parts:
                    parts = [data(p) for p in db.execute(
                        "select data from session_part where message_id = ? order by ordinal", (row["id"],))]
            parts = [p for p in parts if isinstance(p, dict)]
            if kind == "user":
                s.user(common.text_of([p for p in parts if not p.get("synthetic")], ("text",)) if legacy
                       else str(value.get("text") or ""), time)
            elif kind == "assistant":
                add_reply(s, parts, time)
                if (value.get("error") or {}).get("type") == "aborted":
                    s.interrupted(time)
    finally:
        db.close()
    return s.done()


def transcripts(make, machine):
    if not os.path.isfile(database()):
        return
    db = connect()
    try:
        present, seen, rows = tables(db), set(), []
        for table, legacy in (("session_v2", False), ("session", True)):
            if table not in present:
                continue
            for r in db.execute(f"select id, parent_id, directory, title, time_updated from {table}"):
                if r["id"] not in seen:
                    seen.add(r["id"])
                    if not r["parent_id"]:
                        rows.append((dict(r), legacy))
    finally:
        db.close()
    for session, legacy in rows:
        key = session["id"]
        yield make("opencode", machine, "opencode:" + key, "opencode-" + key, database() + "/" + (session["directory"] or ""),
                   database(), "opencode", lambda session=session: session["time_updated"],
                   lambda session=session, legacy=legacy: read(session, legacy))
