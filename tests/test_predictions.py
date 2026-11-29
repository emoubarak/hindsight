"""Predictions: register a rule's expected effect, settle it three weeks later.
Run with: python3 -m unittest discover -s tests -v   (no dependency; everything happens in a temp HOME, invented data)."""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
sys.path.insert(0, os.path.join(ROOT, "scripts"))

ANNOY = "I told you not to touch the footer, you ignored it again"      # a correction about the footer
OTHER = "that's wrong, you broke the sidebar again, I already told you"  # a correction about something else
CALM = "please add a contact page to the demo site"                       # an ordinary message


def ago(days, hours=0):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Predictions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.data = os.path.join(self.home, "data")
        os.makedirs(os.path.join(self.data, "corpus", "laptop"))
        self.env = {"PATH": os.environ["PATH"], "HOME": self.home, "HINDSIGHT_DATA": self.data,
                    "HINDSIGHT_CONFIG": os.path.join(self.home, "cfg")}
        self.reg = os.path.join(self.data, "predictions.jsonl")
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, project, messages):
        """messages: [(text, days_ago)] -> one corpus file."""
        self.n += 1
        ev = [["U", text, ago(d)] for text, d in messages]
        with open(os.path.join(self.data, "corpus", "laptop", "s%d.json" % self.n), "w") as f:
            json.dump({"machine": "laptop", "project": project, "title": "demo", "first": ev[0][2], "last": ev[-1][2],
                       "events": ev}, f)

    def run_py(self, *args, ok=True):
        r = subprocess.run([PY, os.path.join(ROOT, "scripts", "predictions.py"), *args], capture_output=True, text=True,
                           env=self.env, timeout=60)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def records(self):
        with open(self.reg) as f:
            return [json.loads(l) for l in f]

    def put(self, **kw):
        rec = {"kind": "prediction", "id": "p-1", "at": ago(30), "file": "~/demo/CLAUDE.md", "rule": "Leave the footer alone",
               "pattern": "footer", "project": "", "source": "corpus", "anchor": "",
               "baseline": {"from": ago(58), "to": ago(30), "count": 8, "msgs": 400}, "measurable": True}
        rec.update(kw)
        with open(self.reg, "a") as f:
            f.write(json.dumps(rec) + "\n")

    def test_add_counts_the_baseline_itself_and_shows_the_matches(self):
        self.session("~/src/demo", [(ANNOY, 3), (ANNOY, 9), (OTHER, 5), (CALM, 4), (ANNOY, 40)])  # the 40 days old one is outside
        r = self.run_py("add", "--file", "~/demo/CLAUDE.md", "--rule", "Leave the footer alone", "--pattern", "footer")
        rec = [x for x in self.records() if x["kind"] == "prediction"][0]
        self.assertEqual(rec["baseline"]["count"], 2)
        self.assertEqual(rec["baseline"]["msgs"], 4)
        self.assertTrue(rec["measurable"])
        self.assertIn("footer", r.stdout)
        self.assertNotIn("sidebar", r.stdout)

    def test_project_filter_and_unmeasurable_pattern(self):
        self.session("~/src/alpha", [(ANNOY, 3)])
        self.session("~/src/beta", [(ANNOY, 4), (ANNOY, 6)])
        self.run_py("add", "--file", "f", "--rule", "r", "--pattern", "footer", "--project", "beta")
        self.assertEqual(self.records()[0]["baseline"]["count"], 2)
        r = self.run_py("add", "--file", "f", "--rule", "r", "--pattern", "no such topic")
        self.assertIn("matches nothing", r.stdout)
        self.assertFalse(self.records()[1]["measurable"])

    def test_invalid_pattern_writes_nothing(self):
        r = self.run_py("add", "--file", "f", "--rule", "r", "--pattern", "(", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.reg))

    def test_bet_younger_than_three_weeks_is_not_settled(self):
        self.put(at=ago(10))
        r = self.run_py("review")
        self.assertIn("Not due yet: 1", r.stdout)
        self.assertEqual([x["kind"] for x in self.records()], ["prediction"])

    def test_effective_rule(self):
        self.put()   # 8 / 400 messages before
        self.session("~/src/demo", [(CALM, 2)] * 100 + [(ANNOY, 1)])   # 1 / 101 since: rate fell from 20 to about 10 per 1000
        r = self.run_py("review", "--lang", "en")
        self.assertIn("worked", r.stdout)
        v = [x for x in self.records() if x["kind"] == "verdict"][0]
        self.assertEqual(v["verdict"], "efficace")

    def test_worse_rule_stays_proposed_but_is_not_settled_twice(self):
        self.put()
        self.session("~/src/demo", [(CALM, 2)] * 96 + [(ANNOY, 1)] * 4)   # 4 / 100: 40 per 1000, twice the old rate
        self.run_py("review")
        self.assertEqual([x for x in self.records() if x["kind"] == "verdict"][0]["verdict"], "pire")
        again = self.run_py("review")
        self.assertIn("Leave the footer alone", again.stdout)        # still in the removal proposals
        self.assertIn("No bet to settle yet", again.stdout)          # but not settled twice
        self.assertEqual(len([x for x in self.records() if x["kind"] == "verdict"]), 1)

    def test_same_rate_is_no_effect(self):
        self.put()
        self.session("~/src/demo", [(CALM, 2)] * 96 + [(ANNOY, 1)] * 2)   # 2 / 98 = about the 8 / 400 rate
        r = self.run_py("review", "--lang", "fr")
        self.assertIn("sans effet", r.stdout)
        self.assertIn("Proposées au retrait", r.stdout)
        self.assertEqual([x for x in self.records() if x["kind"] == "verdict"][0]["verdict"], "sans_effet")

    def test_rule_removed_from_its_file_closes_the_bet(self):
        path = os.path.join(self.home, "rules.md")
        with open(path, "w") as f:
            f.write("- Leave the footer alone, the client chose it\n")
        self.put(file=path, anchor="Leave the footer alone")
        self.session("~/src/demo", [(CALM, 2)] * 60 + [(ANNOY, 1)] * 6)
        self.assertIn("Leave the footer alone", self.run_py("review").stdout.split("Proposed for removal")[1])
        with open(path, "w") as f:
            f.write("nothing left\n")
        r = self.run_py("review")
        self.assertIn("Closed because the rule left its file: 1", r.stdout)
        self.assertNotIn("Leave the footer alone", r.stdout.split("Proposed for removal")[1])
        self.assertIn("closed", [x["kind"] for x in self.records()])

    def test_unmeasurable_bet_has_no_data_verdict(self):
        self.put(measurable=False, baseline={"from": ago(58), "to": ago(30), "count": 0, "msgs": 400})
        self.session("~/src/demo", [(ANNOY, 1)] * 5)
        self.run_py("review")
        self.assertEqual([x for x in self.records() if x["kind"] == "verdict"][0]["verdict"], "sans_donnees")

    def test_signals_source(self):
        with open(os.path.join(self.data, "signals.jsonl"), "w") as f:
            for d in (3, 8):
                f.write(json.dumps({"ts": ago(d), "cwd": os.path.join(self.home, "src", "demo"), "session": "x",
                                    "hits": ["again"], "prompt": ANNOY}) + "\n")
        self.session("~/src/demo", [(CALM, 2)] * 5)   # the corpus has no footer correction
        r = self.run_py("count", "--pattern", "footer", "--source", "signals")
        self.assertIn("2 correction(s)", r.stdout)
        self.assertIn("0 correction(s)", self.run_py("count", "--pattern", "footer").stdout)

    def test_judge_thresholds(self):
        import predictions
        self.assertEqual(predictions.judge((0, 100), (0, 100))[0], "sans_donnees")
        self.assertEqual(predictions.judge((10, 1000), (2, 1000))[0], "efficace")
        self.assertEqual(predictions.judge((10, 1000), (9, 1000))[0], "sans_effet")
        self.assertEqual(predictions.judge((10, 1000), (16, 1000))[0], "pire")
        self.assertEqual(predictions.judge((1, 1000), (2, 1000))[0], "sans_effet")   # one more correction is noise
        self.assertTrue(predictions.judge((3, 1000), (3, 1000))[2])                  # small baseline: weak evidence
        # busier after than before: 8 corrections is the same rate as 4 over half the messages
        self.assertEqual(predictions.judge((4, 500), (8, 1000))[0], "sans_effet")


if __name__ == "__main__":
    unittest.main()
