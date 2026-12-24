"""pi: <agent dir>/sessions/<project>/<time>_<id>.jsonl, the agent dir being $PI_CODING_AGENT_DIR or ~/.pi/agent.

Checked against pi 1.10 files: a `session` line with `cwd`, then `message` lines with role user, assistant (content
parts text, thinking, toolCall), toolResult or system. System messages, compactions and thinking are not read.
"""
import glob
import os

from . import common


def home():
    return os.environ.get("PI_CODING_AGENT_DIR") or os.path.expanduser("~/.pi/agent")


def read(path):
    s = common.Session()
    for row in common.jsonl(path):
        time = common.iso(row.get("timestamp"))
        s.seen(time)
        if row.get("type") == "session":
            s.meta["cwd"] = str(row.get("cwd") or "")
        elif row.get("type") == "session_info":
            s.title(row.get("name"))
        message = row.get("message")
        if row.get("type") != "message" or not isinstance(message, dict):
            continue
        content = message.get("content")
        if message.get("role") == "user":
            s.user(common.text_of(content), time)
        elif message.get("role") == "assistant":
            s.agent(common.text_of(content))
            for part in content if isinstance(content, list) else []:
                if isinstance(part, dict) and part.get("type") == "toolCall":
                    s.tool(part.get("name"), (part.get("arguments") or {}).get("command", ""))
            if message.get("stopReason") == "aborted":
                s.interrupted(time)
    return s.done()


def transcripts(make, machine):
    for f in glob.glob(os.path.join(home(), "sessions", "*", "*.jsonl")):
        yield make("pi", machine, f, "pi-" + os.path.basename(f)[:-6], os.path.dirname(f), f,
                   os.path.basename(os.path.dirname(f)), lambda f=f: os.path.getsize(f), lambda f=f: read(f))
