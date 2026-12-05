"""Implicit recall for the UserPromptSubmit hook: embed the prompt once, and surface the closest indexed
memory / note / doc only when the match is clearly close. Silent otherwise. Never blocks, never raises to the caller.

Kept light on purpose (numpy + one HTTP call, no BM25, meta.json is only parsed when something is injected):

  HINDSIGHT_IMPLICIT            "0" / "off" / "false" disables it (default: on when HINDSIGHT_EMBED_URL is set)
  HINDSIGHT_IMPLICIT_THRESHOLD  minimum cosine similarity of a match (default 0.85, tuned for embeddinggemma, whose
                                cosines are bunched: the median best match of a random prompt is 0.80)
  HINDSIGHT_IMPLICIT_MIN_SHARED the match must also share this many distinctive words with the prompt (default 2)
  HINDSIGHT_IMPLICIT_TIMEOUT    seconds to wait for the embeddings endpoint (default 0.8); on timeout nothing is added and the
                                model is warmed up in the background for the next prompt
  HINDSIGHT_IMPLICIT_KINDS      comma-separated document kinds to search (default: memory,note,doc)
  HINDSIGHT_IMPLICIT_MIN_WORDS  shorter prompts are ignored (default 5)
"""
import json, os, re, subprocess, sys, tempfile, time, unicodedata, urllib.request

from paths import DATA, private_dir
from signals import redact

INDEX_DIR = os.path.join(DATA, "index")
DEFAULT_THRESHOLD = 0.85
DEFAULT_SHARED = 2
DEFAULT_TIMEOUT = 0.8
DEFAULT_KINDS = "memory,note,doc"
MAX_HITS = 2
SNIPPET = 220


def enabled():
    if os.environ.get("HINDSIGHT_IMPLICIT", "").strip().lower() in ("0", "off", "false", "no"):
        return False
    return bool(os.environ.get("HINDSIGHT_EMBED_URL"))


def worth_embedding(prompt):
    """Not a slash command, not a bare 'ok' / 'go': a sentence with something to match."""
    p = prompt.strip()
    if p.startswith("/") or p.startswith("!") or p.startswith("<"):
        return False
    return len(re.findall(r"\w+", p)) >= int(os.environ.get("HINDSIGHT_IMPLICIT_MIN_WORDS", "5"))


def embed_query(text, timeout):
    import numpy as np
    body = {"input": [text]}
    if os.environ.get("HINDSIGHT_EMBED_MODEL"):
        body["model"] = os.environ["HINDSIGHT_EMBED_MODEL"]
    headers = {"Content-Type": "application/json"}
    if os.environ.get("HINDSIGHT_EMBED_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["HINDSIGHT_EMBED_KEY"]
    req = urllib.request.Request(os.environ["HINDSIGHT_EMBED_URL"], json.dumps(body).encode(), headers)
    v = np.array(json.load(urllib.request.urlopen(req, timeout=timeout))["data"][0]["embedding"], dtype=np.float32)
    return v / max(float(np.linalg.norm(v)), 1e-12)


def warm_up():
    """The endpoint did not answer in time (model not loaded yet): ask once more from a detached process with a long
    timeout, so the model is loaded for the next prompt. A client that gives up cancels the load, hence this.
    At most once a minute."""
    try:
        marker = os.path.join(private_dir(DATA), ".implicit-warm")
        if time.time() - os.path.getmtime(marker) < 60:
            return
    except OSError:
        pass
    try:
        open(marker, "w").close()
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import implicit; "
                "implicit.embed_query('warm up', 120)")
        subprocess.Popen([sys.executable, "-c", code, os.path.dirname(os.path.realpath(__file__))],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except Exception:
        pass


def kinds_list():
    """Kind of every row of the index, from a small cache (kinds.json) rebuilt when meta.json changes."""
    meta_p, cache_p = os.path.join(INDEX_DIR, "meta.json"), os.path.join(INDEX_DIR, "kinds.json")
    try:
        if os.path.getmtime(cache_p) >= os.path.getmtime(meta_p):
            return json.load(open(cache_p))
    except OSError:
        pass
    kinds = [m["kind"] for m in json.load(open(meta_p))]
    try:
        private_dir(INDEX_DIR)
        fd, tmp = tempfile.mkstemp(dir=INDEX_DIR, prefix=".tmp.")
        with os.fdopen(fd, "w") as f:
            json.dump(kinds, f)
        os.replace(tmp, cache_p)
    except OSError:
        pass
    return kinds


def best_matches(q, kinds_wanted):
    """[(row, cosine)] best first, restricted to the wanted kinds."""
    import numpy as np
    vec = np.load(os.path.join(INDEX_DIR, "vectors.npy"), mmap_mode="r")
    kinds = kinds_list()
    if len(kinds) != len(vec) or vec.shape[1] != len(q):
        return []
    rows = np.flatnonzero(np.isin(np.array(kinds), list(kinds_wanted)))
    if not len(rows):
        return []
    sims = np.asarray(vec[rows], dtype=np.float32) @ q
    top = np.argsort(-sims)[:MAX_HITS * 3]
    return [(int(rows[i]), float(sims[i])) for i in top]


def snippet(m):
    txt = m["text"].split(" | text: ", 1)[-1]
    txt = re.sub(r"^---.*?---\s*", "", txt, flags=re.S)       # memory front matter
    txt = re.sub(r"\s+", " ", re.sub(r"[#*|>`]+", " ", txt)).strip()
    return txt[:SNIPPET]


def where(m):
    return m.get("path") or m["id"].replace("mem:", "", 1)


COMMON = set("""alors apres assez aucun aussi autre autres avant avoir avons belle cette ceux chaque comme comment dans
depuis donc encore entre etait etre faire faut fais fait faudrait leur leurs mais meme moins notre nous otre pareil
parce pendant peut peux plus plutot pour pourquoi quand quelle quelles quels quoi sans sont sous suis tout toute toutes
tous tres trop votre vous about after again also because before being could does doing during each from have here
into just like make more most need other should some than that their them then there these they thing this those
through under until very want were what when where which while will with would your""".split())


def words(s):
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return {w for w in re.findall(r"[a-z0-9]{5,}", s) if w not in COMMON}


def select(q, prompt, wanted, threshold, min_shared, session_id=None, meta=None, hits=None):
    """[(meta entry, cosine)] to inject: close in meaning (>= threshold) and sharing words with the prompt."""
    hits = hits if hits is not None else best_matches(q, wanted)
    if not hits or hits[0][1] < threshold:
        return []
    if meta is None:
        meta = json.load(open(os.path.join(INDEX_DIR, "meta.json")))
    pw, out, seen = words(prompt), [], set()
    for row, sim in hits:
        if len(out) >= MAX_HITS or sim < threshold:
            break
        m = meta[row]
        if session_id and m.get("sid") == session_id:
            continue
        if len(pw & words(m["text"].split(" | text: ", 1)[-1])) < min_shared:
            continue
        key = m["path"].rsplit(":", 1)[0] if m.get("path") else m["id"]      # one section per file
        if key in seen:
            continue
        seen.add(key)
        out.append((m, sim))
    return out


def implicit_context(prompt, session_id=None):
    """The text to add to the context, or "" (nothing close enough, endpoint cold or down, anything wrong)."""
    try:
        if not enabled() or not worth_embedding(prompt):
            return ""
        threshold = float(os.environ.get("HINDSIGHT_IMPLICIT_THRESHOLD", DEFAULT_THRESHOLD))
        shared = int(os.environ.get("HINDSIGHT_IMPLICIT_MIN_SHARED", DEFAULT_SHARED))
        wanted = set(os.environ.get("HINDSIGHT_IMPLICIT_KINDS", DEFAULT_KINDS).replace(" ", "").split(","))
        try:
            q = embed_query(redact(prompt[:1000]), float(os.environ.get("HINDSIGHT_IMPLICIT_TIMEOUT", DEFAULT_TIMEOUT)))
        except OSError:                 # timeout, refused, unreachable (urllib's errors are OSErrors)
            warm_up()
            return ""
        out = [f"- {where(m)} ({m['kind']}, sim {sim:.2f}): {snippet(m)}"
               for m, sim in select(q, prompt, wanted, threshold, shared, session_id)]
        if not out:
            return ""
        return ("[hindsight] Closest saved notes to this message (implicit recall; ignore if unrelated, "
                "run the recall skill to dig):\n" + "\n".join(out))
    except Exception:
        return ""
