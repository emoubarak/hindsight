"""Codex CLI: $CODEX_HOME/sessions/<year>/<month>/<day>/rollout-*.jsonl.

Checked against codex-cli 0.173.0 files: what you typed and what it answered are `event_msg` / `item_completed`
(UserMessage, AgentMessage, CommandExecution). `response_item` repeats them with injected context, so it is ignored.
The `user_message` / `agent_message` events of older versions are read too, but were not checked against real files.
"""
import glob
import os

from . import common


def home():
    return os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")


def read(path):
    s = common.Session()
    for row in common.jsonl(path):
        time, payload = common.iso(row.get("timestamp")), row.get("payload")
        if not isinstance(payload, dict):
            continue
        s.seen(time)
        kind = payload.get("type")
        if row.get("type") == "session_meta":
            s.meta["cwd"] = str(payload.get("cwd") or "")
            if payload.get("source") == "exec" or payload.get("thread_source") not in (None, "user"):
                s.meta["sdk"] = True        # scripted or a subagent: nobody was typing
        elif row.get("type") != "event_msg":
            continue
        elif kind == "item_completed":
            item = payload.get("item") or {}
            if item.get("type") == "UserMessage":
                s.user(common.text_of(item.get("content")), time)
            elif item.get("type") == "AgentMessage":
                s.agent(common.text_of(item.get("content")))
            elif item.get("type") == "CommandExecution":
                command = item.get("command") or []
                parsed = item.get("parsed_cmd") or [{}]
                s.tool("shell", parsed[0].get("cmd") or (command[-1] if command else ""))
            elif item.get("type") != "Reasoning":
                s.tool(str(item.get("kind") or item.get("type")))
        elif kind == "user_message":
            s.user(str(payload.get("message") or ""), time)
        elif kind == "agent_message":
            s.agent(str(payload.get("message") or ""))
        elif kind == "turn_aborted":
            s.interrupted(time)
    return s.done()


def transcripts(make, machine):
    for f in glob.glob(os.path.join(home(), "sessions", "**", "*.jsonl"), recursive=True):
        yield make("codex", machine, f, "codex-" + os.path.basename(f)[:-6], os.path.join(home(), "sessions"), f,
                   "codex", lambda f=f: os.path.getsize(f), lambda f=f: read(f))
