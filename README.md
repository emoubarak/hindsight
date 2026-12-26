<div align="center">

# hindsight

**Local session memory and self-improving rules for coding agents. Search past sessions and stop repeating corrections.**

[![CI](https://github.com/emoubarak/hindsight/actions/workflows/ci.yml/badge.svg)](https://github.com/emoubarak/hindsight/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-3a9bff)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3a9bff)
![Zero Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-30d158)
![Agents](https://img.shields.io/badge/agents-OpenCode%20%C2%B7%20Codex%20%C2%B7%20Pi%20%C2%B7%20Claude%20Code-7c5cff)

<p>
  <a href="#install">Quick Start</a> ·
  <a href="#use">Usage</a> ·
  <a href="#other-harnesses-and-the-command-line">Multi-Harness CLI</a>
</p>

</div>

---

**Your coding agent starts every session blank. Hindsight lets it recall what you already decided, built, or corrected.**

Works from the command line and via open `SKILL.md` across **OpenCode, Codex, Pi, and Claude Code** (with optional automatic hooks and `/hindsight:learn` plugin support).

- **Cross-session recall:** search past transcripts, memories, and notes by keyword or optional local embeddings.
- **Turn repeated corrections into rules:** mine your correction history, propose concrete rules/hooks/skills, and measure 3 weeks later whether those corrections actually dropped.
- **Keep skills fresh:** compare your installed skills against upstream changelogs and repos before they go stale.

## Install

```
/plugin marketplace add emoubarak/hindsight
/plugin install hindsight@hindsight
```

Then restart Claude Code. The first search distills your existing transcripts (a few seconds for hundreds of
sessions) and indexes them.

To try it, ask about something from an earlier session: "do you remember how we deploy to staging?"

```text
> do you remember how we deploy the api to staging?

  UserPromptSubmit hook · hindsight
  1. 2026-09-01 ~/work/api · Staging deploy
     User: how do we deploy the api to staging?
     Claude: Run `make deploy ENV=staging`.

● Yes, from the session of September 1st:
  make deploy ENV=staging
```

No server, no account, no required dependency: Python 3.9+ on macOS or Linux, and your own transcripts. Meaning-based search is
optional and works with any OpenAI-compatible embeddings endpoint, including a local one.

## Use

| You do | What happens |
|---|---|
| Say "do you remember how we set up X?" | A hook searches your past sessions and memories and adds the top 3 hits to Claude's context. |
| Write a message close to something you saved (a project memory, a note, a README) | The same hook embeds your message and, only when a saved note is clearly close (similarity above a threshold and shared words), adds the one or two closest to Claude's context. Needs the embeddings endpoint; `HINDSIGHT_IMPLICIT=0` turns it off. |
| Let Claude search the web or brief a research subagent | A `PreToolUse` hook on WebSearch, Firecrawl search and agent, and Agent embeds the query and, when a saved study, memory or doc is clearly close, shows it to Claude before the search runs (for Agent, studies and memories only: a coding brief always resembles its repo's README). Each file at most once per session; `HINDSIGHT_RESEARCH=0` turns it off, `HINDSIGHT_RESEARCH_THRESHOLD` sets the threshold. |
| Ask Claude to use the `recall` skill, or Claude decides to | Claude writes its own query (subject, project, exact words), filters by type, project or date, and opens the right session. |
| Correct Claude ("I told you not to...", "that's wrong") | A hook logs it (secrets redacted) and reminds Claude to save a `feedback` memory if it is a habit and not a one-off. |
| Run `/hindsight:learn` | Claude reads the digest of your corrections, checks which ones were already rules, and proposes each new rule with its destination (hook, skill, `CLAUDE.md`, memory). By default nothing is written before you say yes. |
| Run `/hindsight:learn` again three weeks later | Each rule it wrote was registered with the kind of correction it should reduce and the count of the 4 weeks before. Those bets are settled first: per 1000 messages, did the corrections of that kind fall? A rule with no effect is proposed for removal or rewording, never removed on its own. |
| Run `/hindsight:refresh` | The skills you used since their last check are compared with what came out since: one sub-agent per skill reads changelogs and docs first, then Reddit and X; copied skills are compared with their source repository. Each finding comes with its official link and the edit; by default nothing is written before you say yes. |
| Start a session after a while | One line tells you if corrections are waiting for a digest. |

Run the search yourself, too. The scripts live in the plugin cache (`~/.claude/plugins/cache/hindsight/hindsight/<version>/scripts/`,
or `scripts/` in a clone); they all read and write the same data directory:

```bash
H=$(ls -d ~/.claude/plugins/cache/hindsight/hindsight/*/scripts | sort -V | tail -1)
python3 $H/recall.py "staging deploy password" --type msg,memory
python3 $H/recall.py "how did we handle rate limits" --project api --before 2026-09-01
python3 $H/recall.py --session 3f2a9c1e      # one session in full
python3 $H/mine.py stats                     # share of your messages that correct Claude, per week
python3 $H/predictions.py review             # settle the rules written 3+ weeks ago: did their corrections drop?
python3 $H/predictions.py count --pattern "footer" --days 28   # try a pattern before registering a rule with `add`
python3 $H/freshness.py init                 # cards file: what to watch in each skill, and where
python3 $H/freshness.py due                  # skills used since their last check, whose interval has passed
python3 $H/freshness.py upstream             # copied skills whose source moved (needs the GitHub CLI, `gh`)
```

## Other harnesses and the command line

`./hindsight` runs the same scripts from any shell (`ln -s "$PWD/hindsight" ~/.local/bin/`), and
[agent-skill/hindsight](agent-skill/hindsight/SKILL.md) tells any agent how to use it. It reads the sessions of the
harnesses you list, Claude Code alone by default:

```toml
# ~/.config/hindsight/config.toml   (hindsight install writes a commented one)
sources = ["claude", "codex", "opencode", "pi"]
```

| Source | Read from | Checked against |
|---|---|---|
| `claude` | `~/.claude/projects/*/*.jsonl` | current |
| `codex` | `~/.codex/sessions/**/*.jsonl` | codex-cli 0.173.0; `codex exec` runs are left out |
| `opencode` | `~/.local/share/opencode/opencode.db`, read-only | opencode 2.6.7; subagent sessions are left out |
| `pi` | `~/.pi/agent/sessions/*/*.jsonl` | pi 1.10 |

The hooks, `/hindsight:learn` and `/hindsight:refresh` belong to the Claude Code plugin. Non-interactive runs of pi and
opencode cannot be told apart from yours and are read.

## Works with

Nothing required. Works with an OpenAI-compatible embeddings endpoint if you name one; without it, search uses keywords.
`freshness upstream` works with the `gh` command if present.

## How it works

1. **Mine.** `scripts/mine.py` distills each Claude Code, Codex, opencode and pi transcript into a small JSON file: your messages,
   the last words of each Claude reply, tool names, rejected tool calls, interruptions. The corpus outlives Claude
   Code's own transcript cleanup (`cleanupPeriodDays`). Secrets are redacted before anything is written.
2. **Index.** `scripts/recall.py` builds one document per user message (with the two previous messages of the day,
   because "do the same for the footer" means nothing alone), one per session, one per project memory, one per section of each rule file.
   Ranking is BM25 over keywords; with an embeddings endpoint configured it is fused with cosine similarity
   (reciprocal rank fusion), which rescues paraphrases.
3. **Detect.** `signals.py` scores each prompt with a small list of correction patterns (strong ones count 2, weak ones 1,
   two or more is a correction). It is deliberately broad: a false positive costs one log line, a miss loses a lesson.
4. **Digest.** `/hindsight:learn` reads corrections since the last pass, together with what Claude had just said, and
   decides per item: noise, project lesson, or global lesson. A lesson only goes global when it shows up in two
   different projects, or the user says it is universal; two corrections in the same project stay there. Claude
   proposes each one with its destination and writes nothing until you agree.
5. **Refresh.** `scripts/freshness.py` reads which skills each session used (Skill tool calls, `/skill` commands,
   scripts of `~/.claude/skills/<name>/` run from Bash; reading a skill's file does not count) and keeps one card
   per skill in your data directory: what can go stale, where to look, how often, when it was last checked. A skill
   is due once it was used after its last check and its interval has passed; at most 8 per pass, the rest stay due.
   `/hindsight:refresh` checks them in parallel and sorts each finding: mature (out for three weeks or announced
   stable, two independent sources including the official one), worth watching, or nothing.

The recall hook also answers to phrases such as "I told you" and "where were we". `/hindsight:learn` flags a rule that was
already written and still got ignored: that is the one to make automatic.

Every hook fails open: any error means silence, never a blocked prompt.

**Implicit recall** (`scripts/implicit.py`) covers the messages that do not say "do you remember": one embedding of the
message (about 20 ms warm), a dot product against the saved memories, notes and docs, and an injection of at most two
lines only when the best match passes the threshold and shares words with the message. With a cold embeddings model it gives up
after `HINDSIGHT_IMPLICIT_TIMEOUT` and adds nothing. It never blocks and never asks for anything.

## Semantic search (optional)

Keyword search needs nothing. For search by meaning, install numpy for the `python3` that runs the hooks
(`apt install python3-numpy`, `dnf install python3-numpy`, `brew install numpy`, or `pip install --user numpy`;
recent distributions refuse a plain `pip install` outside a virtualenv) and point Hindsight at an embeddings endpoint:

```bash
# Ollama
export HINDSIGHT_EMBED_URL=http://localhost:11434/v1/embeddings
export HINDSIGHT_EMBED_MODEL=nomic-embed-text
# llama.cpp:  llama-server -m embeddinggemma-300m-Q8_0.gguf --embeddings --port 8080
export HINDSIGHT_EMBED_URL=http://localhost:8080/v1/embeddings
# a hosted API
export HINDSIGHT_EMBED_URL=https://api.openai.com/v1/embeddings HINDSIGHT_EMBED_MODEL=text-embedding-3-small HINDSIGHT_EMBED_KEY=...
```

If the endpoint stops answering (or takes longer than `HINDSIGHT_QUERY_TIMEOUT`, 6 s), search falls back to keywords and
says so; documents without a vector are retried on the next search. Changing the model re-embeds everything.

> With a hosted endpoint, the text of your messages (already redacted) is sent to that provider. Use a local endpoint
> if your sessions are sensitive.

## Configuration

| Variable | Default | What it does |
|---|---|---|
| `HINDSIGHT_EMBED_URL`, `HINDSIGHT_EMBED_MODEL`, `HINDSIGHT_EMBED_KEY` | unset | Embeddings endpoint (see above). |
| `HINDSIGHT_LANGS` | `en` | Languages of the correction and recall patterns: `en`, `fr`, or `en,fr`. Patterns live in `scripts/signals.py`; adding a language is one dict entry. |
| `HINDSIGHT_DOC_DIRS` | unset | Colon-separated directories whose `README.md`, `CLAUDE.md`, `AGENTS.md`, `docs/**/*.md` are indexed too (up to 4 levels deep; `SKILL.md` files included). |
| `HINDSIGHT_NOTE_DIRS` | unset | Colon-separated directories whose every `.md` file is indexed (type `note`: research notes, a wiki; hidden directories are skipped). |
| `HINDSIGHT_NOTE_SKIP` | unset | Regex: note paths that match are not indexed (raw archives, generated copies). |
| `HINDSIGHT_IMPLICIT` | on when `HINDSIGHT_EMBED_URL` is set | `0`, `off` or `false` disables implicit recall (see below). |
| `HINDSIGHT_IMPLICIT_THRESHOLD` | `0.85` | Minimum cosine similarity between your message and a saved note. The default was tuned on one model (embeddinggemma, whose cosines are bunched: a random message already scores about 0.80 against its best match); measure yours before trusting it. |
| `HINDSIGHT_IMPLICIT_MIN_SHARED` | `2` | The note must also share this many distinctive words (5 letters or more) with your message. |
| `HINDSIGHT_IMPLICIT_TIMEOUT` | `0.8` | Seconds to wait for the embeddings endpoint. On timeout nothing is added (and the model is warmed up in the background). |
| `HINDSIGHT_IMPLICIT_KINDS` | `memory,note,doc` | Document kinds searched (`msg`, `session`, `rule` are available but noisier). |
| `HINDSIGHT_IMPLICIT_MIN_WORDS` | `5` | Shorter messages, and messages starting with `/`, `!` or `<`, are ignored. |
| `HINDSIGHT_EXTRA_PROJECT_DIRS` | unset | Colon-separated extra `projects` directories (e.g. another machine's `~/.claude/projects`, synced). |
| `HINDSIGHT_DATA` | `~/.local/share/hindsight` | Where the corpus, index and signals live (one directory, mode 700, whichever process asks). |
| `HINDSIGHT_CONFIG` | `~/.config/hindsight` | Your own setup, all optional: `nudge.txt` (the reminder Claude gets when you correct it, instead of the default), `patterns.txt` (your own correction patterns, one regex per line, each counts as a strong marker), `policy.md` (your rules for `/hindsight:learn`: language, where each lesson goes, budgets, an unattended mode), `peers` (`name user@host` per line: `mine.py pull` copies those machines' sessions and memories so one search covers them all), `digest.d/` (executables whose output is appended to the digest, with `HINDSIGHT_SINCE` set), `secret-hashes` (SHA-256 of secrets to erase from the corpus, added by `mine.py secret`). |
| `HINDSIGHT_PREDICTIONS` | `<data dir>/predictions.jsonl` | The registry of rules and their expected effect (append only, one JSON object per line). |
| `HINDSIGHT_QUERY_TIMEOUT` | `6` | Seconds to wait for the embeddings endpoint when searching. |
| `HINDSIGHT_FRESHNESS` | `<data dir>/freshness.md` | The skill cards used by `/hindsight:refresh` (`freshness.py init` writes them). |

## Scope

- Owns the corpus and index of your past sessions, the correction log, the rule predictions and the skill freshness cards.
- Does not replace Claude Code's memory, and by default `/hindsight:learn` and `/hindsight:refresh` write nothing before you say yes.
- The hooks and `/hindsight:*` skills are for Claude Code; search and mining also read Codex, opencode and pi.
- Works with an embeddings endpoint if set. Without it, search is keywords only and implicit recall is off.
- Works with `gh` if present (copied skills). Without it, that comparison does not run.
- Works with other machines over `ssh` and `rsync` if listed in `peers`. Without them, search covers this machine.

## Data sources

Links checked 2026-12-24.

- Sessions, project memories, rules and docs: local files (opencode: its local SQLite database, read-only).
- Embeddings: the OpenAI-compatible endpoint you set, local or hosted.
- Upstream of copied skills: official GitHub API through [`gh`](https://cli.github.com/manual/).
- Changelogs and docs during `/hindsight:refresh`: Claude's web tools.
- Reddit and X during `/hindsight:refresh`: a browser tool, if Claude has one, to read without API access (X API reads are [paid per use](https://docs.x.com/x-api/getting-started/pricing)). Reddit and X may restrict an account that automates their sites; their terms were not verified (pages refused the check).

## Privacy

Everything stays on your machine, in a directory only your user can read (everything the plugin writes is created with umask 077),
unless you configure a remote embeddings endpoint.
Redaction runs when a transcript is distilled and again when a document is indexed, always before anything is truncated.
It masks passwords written in prose ("password is ...", "the db password: ..."), `KEY=value` / `key: value` / JSON / quoted
forms whose name carries a secret word (`DB_PASS`, `PGPASSWORD`, `accessToken`...), `--token`/`--password` flags, `mysql -p`,
`sshpass -p`, `curl -u`, URLs with credentials, `Bearer`/`Basic` headers, Slack and Discord webhooks, well-known vendor
token shapes (`sk-`, `ghp_`, `AKIA`, `AIza`, `GOCSPX-`, `xox*`, `hf_`, `glpat-`, bot tokens, JWTs...), private keys
(even cut off), and long hex strings (git hashes included). Session titles, hook logs and search queries sent to an
embeddings endpoint are redacted too. The test suite checks each of these forms. It is a safety net, not a guarantee: do not rely on it to make a shared machine safe.

## Limits

- Claude's replies are kept only as their last 600 characters. For the rest, `recall.py --session` points to the raw
  transcript, until Claude Code deletes it.
- The correction detector is regex-based. It has no idea about sarcasm, and it only knows the languages you enable.
- Search quality with keywords alone depends on you using the same words. The recall skill tells Claude to
  reformulate for that reason; semantic search helps further.
- Transcripts of sessions run through the SDK or `claude -p` are skipped on purpose.
- `/hindsight:refresh` counts a skill as used when it is loaded, typed as `/skill`, or when one of its scripts is
  run with its path in command position; a script run as `cd <skill dir> && python3 run.py`, or only inside a
  sub-agent, is not counted.
- `/hindsight:refresh` reads Reddit and X only if Claude has a browser tool that can open them; without one it says
  what it could not reach and works from official sources. Comparing copied skills needs `gh`, logged in.

## Related work

- [Claude Code's built-in memory](https://code.claude.com/docs/en/memory) (`CLAUDE.md` and auto memory) stores what
  Claude decides to write down. Hindsight is the layer around it: it searches everything that was said, and it
  works on the rules themselves.
- [nicknisi/sessions](https://github.com/nicknisi/sessions) is a CLI that searches and mines sessions across several
  coding agents. Hindsight lives inside Claude Code instead (hooks inject results, skills drive the learning loop).

## Tests

```sh
python3 -m unittest discover -s tests
```

## License

MIT, see [LICENSE](LICENSE).

## Develop

```bash
python3 -m unittest discover -s tests -v          # no dependency
uv run --with numpy python -m unittest discover -s tests -v   # also runs the embeddings tests (fake endpoint)
claude plugin validate .
claude --plugin-dir .                              # try it without installing
```

GitHub Actions runs both test commands on Python 3.9 and 3.12. The tests use temporary directories and a fake embeddings endpoint.

Contributions welcome, especially pattern lists for more languages.
