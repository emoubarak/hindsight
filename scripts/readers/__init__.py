"""One reader per harness. A reader turns a session into (events, meta):

  events  ["A", agent's last words] ["T", tools] ["U", user text, time] ["R", rejection, time] ["X", "interrupted", time]
  meta    {"first", "last", "title", "cwd", "sdk"}; times are ISO UTC text; "sdk" means no human was typing

Which harnesses are read is your choice (`sources` in config.toml, HINDSIGHT_SOURCES); Claude Code alone by default.
"""
import glob
import os
from dataclasses import dataclass
from typing import Callable

from . import claude, codex, opencode, pi

READERS = {"claude": claude, "codex": codex, "opencode": opencode, "pi": pi}
LABELS = {"codex": "Codex", "opencode": "opencode", "pi": "pi"}


@dataclass
class Transcript:
    harness: str
    machine: str
    key: str                    # identifies it in state.json
    name: str                   # corpus file name, without .json
    directory: str              # groups sessions of one project
    source: str                 # where the raw transcript is
    fallback_project: str
    stamp: Callable             # changes when the transcript does
    read: Callable              # () -> (events, meta)


def enabled():
    wanted = os.environ.get("HINDSIGHT_SOURCES", "claude")
    return [name for name in (w.strip() for w in wanted.split(",")) if name in READERS]


def transcripts(claude_roots, machine):
    """Every transcript of the enabled harnesses. `claude_roots`: (machine, projects dir) pairs."""
    for name in enabled():
        if name == "claude":
            for label, root in claude_roots:
                for f in glob.glob(os.path.join(root, "*", "*.jsonl")):
                    yield Transcript("claude", label, f, os.path.basename(f)[:-6], os.path.dirname(f), f,
                                     os.path.basename(os.path.dirname(f)), lambda f=f: os.path.getsize(f),
                                     lambda f=f: claude.distill(f))
        else:
            try:
                yield from READERS[name].transcripts(Transcript, machine)
            except Exception:       # a harness whose store changed must not stop the others
                continue
