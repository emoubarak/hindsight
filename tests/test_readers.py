"""Each harness reader on a synthetic store of its real shape, then through mine and recall."""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = "2026-09-01T10:00:0{}.000Z"


def lines(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))


def codex_store(home, source="cli"):
    def item(kind, **more):
        return {"type": "event_msg", "timestamp": T.format(1),
                "payload": {"type": "item_completed", "item": {"type": kind, **more}}}
    lines(os.path.join(home, ".codex/sessions/2026/09/01/rollout-a.jsonl"), [
        {"type": "session_meta", "timestamp": T.format(0),
         "payload": {"cwd": "/tmp/demo", "source": source, "thread_source": "user"}},
        {"type": "response_item", "timestamp": T.format(0),
         "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "injected"}]}},
        item("UserMessage", content=[{"type": "text", "text": "rename the zebra module"}]),
        item("CommandExecution", command=["bash", "-lc", "ls"], parsed_cmd=[{"cmd": "ls"}]),
        item("AgentMessage", content=[{"type": "Text", "text": "zebra renamed"}])])


def pi_store(home):
    def message(**m):
        return {"type": "message", "timestamp": T.format(2), "message": m}
    lines(os.path.join(home, ".pi/agent/sessions/--tmp-demo--/1_b.jsonl"), [
        {"type": "session", "timestamp": T.format(0), "cwd": "/tmp/demo"},
        message(role="system", content="you are an agent"),
        message(role="user", content=[{"type": "text", "text": "paint the giraffe"}]),
        message(role="assistant", stopReason="aborted", content=[
            {"type": "text", "text": "painting"}, {"type": "toolCall", "name": "bash", "arguments": {"command": "ls"}}])])


def opencode_store(home):
    folder = os.path.join(home, ".local/share/opencode")
    os.makedirs(folder)
    db = sqlite3.connect(os.path.join(folder, "opencode.db"))
    db.executescript("""
        create table session_v2 (id text, parent_id text, directory text, title text, time_updated integer);
        create table session_message (id text, session_id text, type text, seq integer, time_created integer, data text);
        create table session_part (message_id text, session_id text, ordinal integer, data text);
    """)
    db.executemany("insert into session_v2 values (?,?,?,?,?)",
                   [("s1", None, "/tmp/demo", "Otter", 1), ("child", "s1", "/tmp/demo", "sub", 1)])
    rows = [("m1", "s1", "user", 1, {"text": "feed the otter"}), ("m2", "s1", "synthetic", 2, {"text": "injected"}),
            ("m3", "s1", "assistant", 3, {}), ("m4", "child", "user", 1, {"text": "subagent brief"})]
    db.executemany("insert into session_message values (?,?,?,?,1756720800000,?)",
                   [(a, b, c, d, json.dumps(e)) for a, b, c, d, e in rows])
    db.execute("insert into session_part values ('m3','s1',0,?)", (json.dumps({"type": "text", "text": "otter fed"}),))
    db.commit()
    db.close()


class Readers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = self.tmp.name
        self.env = {"PATH": os.environ["PATH"], "HOME": self.home, "HINDSIGHT_DATA": os.path.join(self.home, "data")}

    def run_py(self, script, *args, **env):
        done = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script), *args], capture_output=True,
                              text=True, env={**self.env, **env}, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def corpus(self):
        found = {}
        for folder, _, names in os.walk(os.path.join(self.home, "data", "corpus")):
            for name in names:
                with open(os.path.join(folder, name)) as f:
                    found[name] = json.load(f)
        return found

    def test_only_claude_code_is_read_by_default(self):
        codex_store(self.home)
        pi_store(self.home)
        self.run_py("mine.py", "mine")
        self.assertEqual(self.corpus(), {})

    def test_the_three_other_harnesses(self):
        codex_store(self.home)
        pi_store(self.home)
        opencode_store(self.home)
        out = self.run_py("mine.py", "mine", HINDSIGHT_SOURCES="codex,opencode,pi")
        self.assertIn("3 session(s)", out)
        found = self.corpus()
        said = {name.split("-")[0]: [e[1] for e in s["events"] if e[0] in "UAX"] for name, s in found.items()}
        self.assertEqual(said, {"codex": ["rename the zebra module", "zebra renamed"],
                                "opencode": ["feed the otter", "otter fed"],
                                "pi": ["paint the giraffe", "interrupted", "painting"]})
        self.assertTrue(all(s["project"] == "/tmp/demo" for s in found.values()))
        self.assertIn("0 session(s)", self.run_py("mine.py", "mine", HINDSIGHT_SOURCES="codex,opencode,pi"))
        hit = self.run_py("recall.py", "zebra module", HINDSIGHT_SOURCES="codex,opencode,pi")
        self.assertIn("Codex: zebra renamed", hit)

    def test_the_id_recall_prints_opens_that_session(self):
        pi_store(self.home)
        opencode_store(self.home)
        sources = {"HINDSIGHT_SOURCES": "opencode,pi"}
        self.run_py("mine.py", "mine", **sources)
        hit = self.run_py("recall.py", "giraffe", **sources)
        sid = re.search(r"\(msg, \w[\w.-]*/(\S+) #", hit)[1]
        self.assertIn("paint the giraffe", self.run_py("recall.py", "--session", sid, **sources))

    @unittest.skipIf(sys.version_info < (3, 11), "config.toml needs tomllib")
    def test_data_dir_from_config_toml_expands_the_home(self):
        pi_store(self.home)
        folder = os.path.join(self.home, "instance")
        os.makedirs(folder)
        with open(os.path.join(folder, "config.toml"), "w") as f:
            f.write('sources = ["pi"]\ndata_dir = "~/private"\n')
        del self.env["HINDSIGHT_DATA"]
        self.run_py("mine.py", "mine", HINDSIGHT_HOME=folder)
        self.assertTrue(os.path.isdir(os.path.join(self.home, "private", "corpus")))

    def test_scripted_codex_runs_are_left_out(self):
        codex_store(self.home, source="exec")
        self.run_py("mine.py", "mine", HINDSIGHT_SOURCES="codex")
        self.assertEqual(self.corpus(), {})

    @unittest.skipIf(sys.version_info < (3, 11), "config.toml needs tomllib")
    def test_sources_from_config_toml_and_the_old_config_folder(self):
        pi_store(self.home)
        folder = os.path.join(self.home, "instance")
        os.makedirs(folder)
        with open(os.path.join(folder, "config.toml"), "w") as f:
            f.write('sources = ["pi"]\n')
        for variables in ({"HINDSIGHT_HOME": folder}, {"HINDSIGHT_CONFIG": folder},
                          {"HINDSIGHT_CONFIG": os.path.join(folder, "config.toml"), "HINDSIGHT_DATA": folder + "/d"}):
            self.assertIn("1 session(s)", self.run_py("mine.py", "mine", **variables))
            self.env["HINDSIGHT_DATA"] += "-next"


if __name__ == "__main__":
    unittest.main()
