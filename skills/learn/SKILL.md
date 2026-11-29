---
name: learn
description: Digest the user's corrections collected from their Claude Code sessions and turn them into durable rules in the right place, reinforcing the ones that did not hold. Run with /hindsight:learn.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mine.py" *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/freshness.py" *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/recall.py" *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/predictions.py" *), Read, Grep
argument-hint: "[topic or project to focus on]"
---

# Learn from corrections

Goal: the user should never have to say the same thing twice. Fewer rules, and rules that hold, not a list that
keeps growing. Nothing is written before they agree: you propose, they decide. Focus for this pass: $ARGUMENTS

## Material (collected before you read this)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mine.py" collect`

Read the digest whose path is printed above. It contains, since the last pass: (1) messages that look like
corrections, with what Claude had just said (`A:`), including tool calls the user rejected (`R`) and
interruptions (`X`); (2) project memories written since; (3) signals captured live by the hook. The filter is
broad: expect noise. If the digest is over ~150 KB, have sub-agents triage it per project and return only the
lessons, with quotes.

## Your own policy (optional)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mine.py" policy`

If a policy is shown above, it comes from the user and wins over the defaults below wherever they differ: language
of the rules, where each kind of lesson goes, size budgets, an unattended `auto` mode, extra steps to finish. The
digest may also carry extra sections added by the user's `digest.d` extensions: treat them like the others.

## Settle earlier predictions (before triage)

Every rule written by a previous pass was registered with the kind of correction it should reduce. Run
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/predictions.py" review`: the bets registered at least 3 weeks ago are settled
(the matching corrections since then against the 28 days before, per 1000 messages) and the report lists the rules
that did not help. Put that report at the top of yours. A rule that had no effect, or made things worse, is only
**proposed** for removal or rewording (with the correction it failed to prevent): nothing is removed by this step. A
rule that failed twice is the strongest "ignored rule" signal of the pass. No registry yet: the command says so, go on.

## Triage each item

- **Noise** (not a correction) or a **one-off tweak** ("move it 2px") -> nothing.
- **Project lesson** -> that project's `CLAUDE.md` (or its memory when it is a fact more than an instruction).
- **Global lesson**: seen in **two different projects** (two distinct paths, on either machine), or stated as
  universal ("always", "whatever the project", "every time"). Two corrections in the same project, even in two
  sessions, are a project lesson: the digest shows `scope: same` for those and `scope: cross` for the ones that
  travel. When in doubt, write it in the project; it can move up later, the reverse never happens.
- **Ignored rule**: the correction is about a point already written somewhere (a memory marked "rule ignored",
  or one you find: for each retained correction run
  `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/recall.py" "<the lesson in one sentence>" --type rule,memory -k 5`).
  This is the most important signal: the rule failed. Do not copy it again. Make it more concrete, put it at the
  moment the mistake happens (a step in a skill), or make it automatic (a hook).

## Where to write: the narrowest place that works

1. **Automatic** if a machine can check it: a hook in your settings that denies or warns. A hook must fail open
   (any error means silence) and stay fast; test it with a sample input before relying on it.
2. **A skill** if it only concerns one kind of task: add the step or the trap at the right place. A task type that
   came back three times without a skill -> create the skill.
3. **Global `~/.claude/CLAUDE.md`** only if true in every session. Keep it short; merge or shorten before adding.
4. **Project**: its `CLAUDE.md` or memory.

A global lesson found in a project memory moves up, and the project copy is deleted or cut down to what is
specific to the project. Two contradicting instructions: the most recent and explicit wins; fix the stale one.

## Writing a rule

The expected behaviour, its limit and why, in one or two lines, with a concrete example from their own words if
it helps. No shouting, no "CRITICAL": the reason does the work. Never copy a secret.

## Finish

1. Propose, do not write. One line per lesson kept, with their sentence and where it would go; then the list of
   what you dropped and why. Wait for their yes; on a partial yes, write only what they accepted.
2. Write the accepted ones, show the diff, and remove anything that is not crisp.
3. Register every rule or memory you wrote or reinforced, one call each:
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/predictions.py" add --file <where> --rule "<the rule in one line>" --pattern "<regex of the corrections it should reduce>" [--project <path part>] [--anchor "<phrase of the rule as written>"]`.
   The command counts the matching corrections of the previous 4 weeks itself and prints some of them: read them. If
   they are not what the rule is about, or none match, find a better pattern with `predictions.py count --pattern ...`
   and register again. Use the words the user uses in those corrections, not your summary of them.
4. `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mine.py" done`
5. Report in a few lines: each lesson kept (with their sentence), where it is written, what was reinforced or
   automated, what was ignored and why. Then the trend from
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mine.py" stats` (share of messages that correct Claude, per week).
   It is approximate: watch the direction, not the number.
6. Then offer `/hindsight:refresh` if `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/freshness.py" short` lists skills to
   check.
