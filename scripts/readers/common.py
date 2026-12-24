"""What the readers share: redaction, truncation and the order of events."""
import collections
import datetime as dt
import json
import re

from signals import redact


def iso(value):
    """ISO UTC text from ISO text or epoch milliseconds, else None."""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return dt.datetime.fromtimestamp(value / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:23] + "Z"
    return None


def text_of(content, kinds=("text", "Text", "input_text", "output_text")):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict) and x.get("type") in kinds)


def jsonl(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


class Session:
    def __init__(self):
        self.events, self.last, self.tools = [], "", collections.Counter()
        self.meta = {"first": None, "last": None, "title": "", "cwd": ""}

    def seen(self, time):
        if time:
            self.meta["first"] = self.meta["first"] or time
            self.meta["last"] = time

    def title(self, text):
        if isinstance(text, str) and not self.meta["title"]:
            self.meta["title"] = redact(text)[:200]

    def agent(self, text):
        if text and text.strip():
            self.last = text

    def tool(self, name, command=""):
        name = name or "?"
        if name.lower() == "bash" or name in ("shell", "exec"):
            word = str(command).split()
            name += ":" + (word[0] if word and re.fullmatch(r"[\w./-]{1,30}", word[0]) else "...")
        self.tools[name] += 1

    def _flush(self):
        if self.last:
            self.events.append(("A", redact(self.last.strip())[-600:]))
        if self.tools:
            self.events.append(("T", ", ".join(f"{k}x{v}" for k, v in self.tools.most_common(8))))
        self.last = ""
        self.tools.clear()

    def user(self, text, time):
        if text and text.strip():
            self._flush()
            self.events.append(("U", redact(text.strip())[:2500], time))

    def interrupted(self, time):
        self.events.append(("X", "interrupted", time))

    def done(self):
        self._flush()
        return self.events, self.meta
