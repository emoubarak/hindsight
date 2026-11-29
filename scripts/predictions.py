#!/usr/bin/env python3
"""Every rule /hindsight:learn writes is a bet: "this kind of correction will drop". This file keeps the bets and
settles them, so a rule that changed nothing shows up instead of piling up.

  predictions.py add --file F --rule TEXT --pattern REGEX [--project SUBSTR] [--anchor TEXT] [--source corpus|signals]
        register a rule you just wrote or reinforced. REGEX describes the corrections it should reduce (matched, case
        insensitive, against the text of the user's message); --project keeps only projects whose path contains
        SUBSTR; --anchor is a phrase of the rule as written in F (when it disappears from F, the bet is closed).
        The script counts the matching corrections of the previous 28 days itself and prints some of them: read
        them, and register again with a tighter pattern if they are not what the rule is about.
  predictions.py count --pattern REGEX [--project SUBSTR] [--days 28] [--source ...]
        the same count without registering anything (to try a pattern)
  predictions.py review [--min-days 21] [--lang en|fr]
        settle every open bet registered at least 21 days ago: the corrections of the same kind since then are
        compared with the 28 days before, per 1000 of the user's messages (activity varies from week to week).
        Prints the report: new verdicts, then the rules proposed for removal. Nothing is ever removed or edited.
  predictions.py list     the registry, one line per bet

Verdicts: efficace (the rate fell by half or more), sans_effet (about the same), pire (it rose by half or more and
by at least two corrections), sans_donnees (nothing to compare: no matching correction before nor after). A small
baseline (under 4 corrections) is flagged as weak evidence. A verdict is written once to the registry, so the
next review does not list the same bet again; a "sans_effet" or "pire" rule stays in the removal proposals until the
rule leaves its file (the bet is then closed by itself) or `predictions.py close ID` says it was kept.

Registry: $HINDSIGHT_PREDICTIONS, default <data dir>/predictions.jsonl, one JSON object per line (append only):
kind "prediction", "verdict" or "closed". "Corrections" are the ones `mine.py` detects (the corpus, all machines) or,
with --source signals, the lines of signals.jsonl written by the hook (this machine and the pulled peers).
"""
import argparse, datetime as dt, glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from paths import DATA, HOME, PEERS  # noqa: E402

BASE_DAYS = 28
OPEN_VERDICTS = ("sans_effet", "pire")
TEXT = {
    "en": {
        "title": "## Predictions review", "none": "No bet to settle yet.", "new": "Settled now",
        "line": "{id} · {file} · {rule}\n  before: {b} corrections / {mb} messages ({rb}/1000) · since: {a} / {ma} ({ra}/1000), "
                "{e} expected at the old rate · **{verdict}**{weak}",
        "weak": " (weak evidence: baseline under 4)", "unmeasurable": " (the pattern matched nothing when it was registered)",
        "remove": "Proposed for removal or rewording (nothing is removed automatically)",
        "remove_none": "No rule is waiting for a decision.", "pending": "Not due yet: {n}, next on {d}.",
        "closed": "Closed because the rule left its file: {n}.", "summary": "Settled: {s}.",
        "efficace": "worked", "sans_effet": "no effect", "pire": "worse", "sans_donnees": "no data",
    },
    "fr": {
        "title": "## Bilan des prédictions", "none": "Aucun pari à solder pour l'instant.", "new": "Soldées maintenant",
        "line": "{id} · {file} · {rule}\n  avant : {b} corrections / {mb} messages ({rb}/1000) · depuis : {a} / {ma} ({ra}/1000), "
                "{e} attendues au rythme d'avant · **{verdict}**{weak}",
        "weak": " (preuve faible : moins de 4 avant)", "unmeasurable": " (le motif ne trouvait rien à l'enregistrement)",
        "remove": "Proposées au retrait ou à la réécriture (rien n'est retiré automatiquement)",
        "remove_none": "Aucune règle n'attend de décision.", "pending": "Pas encore échues : {n}, la prochaine le {d}.",
        "closed": "Closes parce que la règle a quitté son fichier : {n}.", "summary": "Bilan : {s}.",
        "efficace": "efficace", "sans_effet": "sans effet", "pire": "pire", "sans_donnees": "sans données",
    },
}


def registry():
    return os.environ.get("HINDSIGHT_PREDICTIONS") or os.path.join(DATA, "predictions.jsonl")


def now():
    return dt.datetime.now(dt.timezone.utc)


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def read_registry():
    out = []
    try:
        for line in open(registry(), encoding="utf-8"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("kind"):
                out.append(d)
    except OSError:
        pass
    return out


def append(rec):
    os.makedirs(os.path.dirname(registry()) or ".", mode=0o700, exist_ok=True)
    with open(registry(), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


_CACHE = {}


def load():
    """(corrections, messages, signals): corrections = (ts, project, text); messages = timestamps of the user's
    messages (the denominator); signals = (ts, project, text) from the hook files. Read once per process."""
    if "all" in _CACHE:
        return _CACHE["all"]
    import mine  # the miner owns the corpus format and the detector, no second copy
    corr, msgs, sigs = [], [], []
    for f, s, e, _hits, _ctx in mine.corrections_with_files(None):
        if len(e) > 2 and e[2]:
            corr.append((e[2], s.get("project", ""), e[1]))
    for f in glob.glob(os.path.join(mine.CORPUS, "*", "*.json")):
        try:
            events = json.load(open(f, encoding="utf-8"))["events"]
        except (OSError, ValueError, KeyError):
            continue
        msgs.extend(e[2] for e in events if e[0] in "UQ" and len(e) > 2 and e[2])
    for f in [os.path.join(DATA, "signals.jsonl")] + sorted(glob.glob(os.path.join(PEERS, "*", "signals.jsonl"))):
        try:
            for line in open(f, encoding="utf-8"):
                try:
                    j = json.loads(line)
                    sigs.append((j["ts"], str(j.get("cwd", "")).replace(HOME, "~"), j.get("prompt", "")))
                except (ValueError, KeyError, TypeError):
                    continue
        except OSError:
            continue
    _CACHE["all"] = (corr, sorted(msgs), sigs)
    return _CACHE["all"]


def measure(pattern, project, source, start, end):
    """(count, messages, samples) of the corrections matching `pattern` in [start, end[ (ISO timestamps)."""
    rx = re.compile(pattern, re.I | re.S)
    corr, msgs, sigs = load()
    pool = sigs if source == "signals" else corr
    hits = [(ts, p, t) for ts, p, t in pool if start <= ts < end and (not project or project in p) and rx.search(t)]
    n_msgs = sum(1 for ts in msgs if start <= ts < end)
    return len(hits), n_msgs, sorted(hits)[-5:]


def rate(count, msgs):
    return round(1000.0 * count / msgs, 1) if msgs else 0.0


def judge(before, after):
    """Verdict from two (count, messages) pairs: compare per 1000 messages, count what the old rate predicts."""
    (b, mb), (a, ma) = before, after
    if b == 0 and a == 0:
        return "sans_donnees", 0.0, False
    expected = b / mb * ma if mb else float(b)
    weak = b < 4
    if a <= expected / 2.0:
        return "efficace", round(expected, 1), weak
    if a >= expected * 1.5 and a - expected >= 2:
        return "pire", round(expected, 1), weak
    return "sans_effet", round(expected, 1), weak


def show(samples):
    for ts, p, t in samples:
        print("    - %s %s : %s" % (ts[:10], p, " ".join(t.split())[:160]))


def cmd_count(a):
    n = now()
    c, m, samples = measure(a.pattern, a.project, a.source, stamp(n - dt.timedelta(days=a.days)), stamp(n + dt.timedelta(seconds=1)))
    print("%d correction(s) over %d messages in the last %d days (%s/1000)" % (c, m, a.days, rate(c, m)))
    show(samples)


def next_id(recs, day):
    k = sum(1 for r in recs if r["kind"] == "prediction" and r.get("id", "").startswith("p-" + day))
    return "p-%s-%d" % (day, k + 1)


def cmd_add(a):
    try:
        re.compile(a.pattern)
    except re.error as ex:
        sys.exit("invalid pattern: %s" % ex)
    n = now()
    c, m, samples = measure(a.pattern, a.project, a.source, stamp(n - dt.timedelta(days=BASE_DAYS)), stamp(n + dt.timedelta(seconds=1)))
    recs = read_registry()
    pid = next_id(recs, n.strftime("%Y%m%d"))
    append({"kind": "prediction", "id": pid, "at": stamp(n), "file": a.file, "rule": a.rule, "pattern": a.pattern,
            "project": a.project, "source": a.source, "anchor": a.anchor,
            "baseline": {"from": stamp(n - dt.timedelta(days=BASE_DAYS)), "to": stamp(n), "count": c, "msgs": m},
            "measurable": c > 0})
    print("%s registered: %d matching correction(s) in the 28 days before, %d messages (%s/1000)" % (pid, c, m, rate(c, m)))
    show(samples)
    if not c:
        print("  warning: the pattern matches nothing, so this rule cannot be judged later. Try `count` with another one "
              "and register again; this entry will be reported as unmeasurable.")


def anchor_gone(p):
    if not p.get("anchor"):
        return False
    try:
        return p["anchor"] not in open(os.path.expanduser(p["file"]), encoding="utf-8", errors="replace").read()
    except OSError:
        return True


def cmd_review(a):
    t = TEXT[a.lang]
    n = now()
    recs = read_registry()
    verdicts = {r["id"]: r for r in recs if r["kind"] == "verdict"}
    closed = {r["id"] for r in recs if r["kind"] == "closed"}
    preds = [r for r in recs if r["kind"] == "prediction"]
    fresh, not_due, auto_closed = [], [], 0
    for p in preds:
        if p["id"] in verdicts or p["id"] in closed:
            continue
        added = dt.datetime.strptime(p["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        if (n - added).days < a.min_days:
            not_due.append(added + dt.timedelta(days=a.min_days))
            continue
        c, m, _ = measure(p["pattern"], p.get("project", ""), p.get("source", "corpus"), p["at"], stamp(n + dt.timedelta(seconds=1)))
        b = p["baseline"]
        verdict, expected, weak = judge((b["count"], b["msgs"]), (c, m))
        if not p.get("measurable", True):
            verdict, weak = "sans_donnees", False
        v = {"kind": "verdict", "id": p["id"], "at": stamp(n), "verdict": verdict, "weak": weak, "expected": expected,
             "after": {"from": p["at"], "to": stamp(n), "count": c, "msgs": m}}
        append(v)
        verdicts[p["id"]] = v
        fresh.append(p)
    pending = []
    for p in preds:
        v = verdicts.get(p["id"])
        if v and v["verdict"] in OPEN_VERDICTS and p["id"] not in closed:
            if anchor_gone(p):
                append({"kind": "closed", "id": p["id"], "at": stamp(n), "why": "rule no longer in its file"})
                closed.add(p["id"])
                auto_closed += 1
            else:
                pending.append(p)

    def line(p):
        v, b = verdicts[p["id"]], p["baseline"]
        return "- " + t["line"].format(
            id=p["id"], file=p["file"], rule=p["rule"], b=b["count"], mb=b["msgs"], rb=rate(b["count"], b["msgs"]),
            a=v["after"]["count"], ma=v["after"]["msgs"], ra=rate(v["after"]["count"], v["after"]["msgs"]), e=v["expected"],
            verdict=t[v["verdict"]], weak=t["weak"] if v["weak"] else "") + (
            t["unmeasurable"] if not p.get("measurable", True) else "")

    print(t["title"] + "\n")
    if fresh:
        tally = {}
        for p in fresh:
            v = verdicts[p["id"]]["verdict"]
            tally[v] = tally.get(v, 0) + 1
        print(t["summary"].format(s=", ".join("%d %s" % (k, t[v]) for v, k in sorted(tally.items()))) + "\n")
        print("### " + t["new"] + "\n")
        print("\n".join(line(p) for p in fresh) + "\n")
    else:
        print(t["none"] + "\n")
    print("### " + t["remove"] + "\n")
    print(("\n".join(line(p) for p in pending) if pending else t["remove_none"]) + "\n")
    if not_due:
        print(t["pending"].format(n=len(not_due), d=min(not_due).strftime("%Y-%m-%d")))
    if auto_closed:
        print(t["closed"].format(n=auto_closed))


def cmd_close(a):
    append({"kind": "closed", "id": a.id, "at": stamp(now()), "why": a.why})
    print("%s closed" % a.id)


def cmd_list(_a):
    verdicts = {r["id"]: r["verdict"] for r in read_registry() if r["kind"] == "verdict"}
    closed = {r["id"] for r in read_registry() if r["kind"] == "closed"}
    for p in (r for r in read_registry() if r["kind"] == "prediction"):
        state = "closed" if p["id"] in closed else verdicts.get(p["id"], "open")
        print("%s %s %s %s [%s] /%s/" % (p["id"], p["at"][:10], state, p["file"], p["rule"][:70], p["pattern"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add")
    add.add_argument("--file", required=True)
    add.add_argument("--rule", required=True)
    add.add_argument("--pattern", required=True)
    add.add_argument("--project", default="")
    add.add_argument("--anchor", default="")
    add.add_argument("--source", choices=("corpus", "signals"), default="corpus")
    cnt = sub.add_parser("count")
    cnt.add_argument("--pattern", required=True)
    cnt.add_argument("--project", default="")
    cnt.add_argument("--days", type=int, default=BASE_DAYS)
    cnt.add_argument("--source", choices=("corpus", "signals"), default="corpus")
    rev = sub.add_parser("review")
    rev.add_argument("--min-days", type=int, default=21)
    rev.add_argument("--lang", choices=sorted(TEXT), default="en")
    cl = sub.add_parser("close")
    cl.add_argument("id")
    cl.add_argument("--why", default="kept")
    sub.add_parser("list")
    a = ap.parse_args()
    {"add": cmd_add, "count": cmd_count, "review": cmd_review, "close": cmd_close, "list": cmd_list}[a.cmd](a)


if __name__ == "__main__":
    main()
