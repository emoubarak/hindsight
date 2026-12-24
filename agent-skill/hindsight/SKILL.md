---
name: hindsight
description: Search what the user already said, decided or wrote in past agent sessions, memories and docs. Use before asking them to repeat anything, or when they say "do you remember" or "I told you". Not needed in Claude Code with the hindsight plugin, which has its own skills.
---

`hindsight --help` lists every verb.

- `hindsight recall "<your own query: subject, project, exact words>"` then `hindsight recall --session <sid>`.
- Narrow with `--project <path fragment>`, `--before YYYY-MM-DD`, `--type msg,session,memory,doc,rule,note`.
- Secrets appear as `[secret]`; never display one found in a raw transcript.
- Nothing convincing: say so, with the queries you tried.
- Missing sessions of a harness: `hindsight doctor`, then ask the user before adding it to `sources`.
