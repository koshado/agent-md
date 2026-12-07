---
name: orchestrator
description: >
  Run a workstream orchestrator or multi-workstream Lead using Antigravity's
  /swarm (Lead = coordinator, orchestrators = swarm workers with their own
  helpers) or a single-workstream session. Each code change follows the feature
  skill. Invoke with "/swarm ... follow orchestrator" or "run as orchestrator
  <workstream>".
---

# Orchestrator

First, read `CORE.md` in this skill's directory. It holds the roles, delegation criteria, brief templates, escalation
ladder, peer protocol and escalation rules.

## Antigravity harness map
Two modes:
- **Multi-workstream (`/swarm`):** coordinator = `lead`; named swarm workers (`orc-<workstream>`) = `orchestrator`,
  spawning helpers via `swarm add`. Only use `swarm` tools when `/swarm` is active. The Lead sets the swarm title and
  loads `swarm_pane` before adding the first workers.
- **Single-workstream (regular session):** this session = `orchestrator`, spawning subagents via `invoke_subagent`.

In `/swarm`, run `swarm(action="models")` first and pin exact model + thinking-level names. Never use `Carbon`.

| `CORE.md` term | Antigravity equivalent | How it's set |
|---|---|---|
| `global rules` | `GEMINI.md` and `~/.gemini/config/rules/` | auto-loaded |
| `lead` | Coordinator, Neon (High) | session model (`swarm` `model` on fallback) |
| `orchestrator` | `orc-<name>`, Neon (High) | `swarm` `add` `model` |
| `command-tier` | Hydrogen (Medium) | `swarm` `add` `model` (or `invoke_subagent` `flash`) |
| `mid-tier` | Neon (Medium) | `swarm` `add` `model` (outside `/swarm`, `invoke_subagent` `inherit`) |
| `top-tier` | Neon (High) | `swarm` `add` `model` (or `invoke_subagent` `pro` / `inherit`) |
| `searcher` | `explore-*` / `Explore`, Neon (Medium) or Hydrogen (Medium) | `swarm` `add` `model` (or `invoke_subagent` `inherit` / `flash`) |
| `reviewer` | `review-*` / `diff-reviewer`, Neon (High); escalated: Neon (XHigh) | `swarm` `add` `model` (or `invoke_subagent` `pro` / user session) |
| `message peer` / `continue worker` | `@<roster-name>` on the board (`@coordinator` = Lead; check `swarm(action="status")`) | `send_message` outside `/swarm` |

## Harness notes
- Quota fallback and `XHigh` rules: follow `gemini-model-routing.md` (switch waiting workers via `swarm(action="model")`,
  never `kill` and `add`). Outside `/swarm`, `invoke_subagent` only accepts coarse tiers (`pro`, `inherit`, `flash`,
  `flash_lite`); use `/swarm` when exact routing or quota fallback is needed.
- For a reviewer spawned via `swarm add`, include the `diff-reviewer` prompt/output contract and pass only `feature` §4
  inputs (never the author's opinion).
- Workspaces: readers, searchers and reviewers use `workspace: "inherit"`. Don't use `workspace: "share"` or `"branch"`
  in shared workspaces whose build tooling expects `src/` and `build/`; only use them when the build accepts a separate
  working copy.
- **Land before `kill`:** `swarm(action="kill")` is permanent and deletes `share`/`branch` workspaces. Merge/land
  commits into the parent working copy first, then `kill`. Killing an orchestrator does not kill its helpers; clean up
  helpers first.
