---
name: orchestrator
description: >
  Run a single-repo or connected multi-repo orchestrator in a regular Neon
  (Medium) session using invoke_subagent (with optional /swarm fallback). Each
  code change follows the feature skill. Invoke with "/orchestrator <workstream>"
  or "/orchestrator lead".
---

# Orchestrator

First, read `CORE.md` in this skill's directory. It holds the roles, delegation criteria, brief templates, escalation
ladder, peer protocol and escalation rules.

## Antigravity harness map
One unified mode covers both single-repo and connected multi-repo work:
- **Default (regular `Neon (Medium)` session + `invoke_subagent`):** this session runs on `Neon (Medium)` and spawns
  subagents directly via `invoke_subagent`. Running the main session on `Neon (Medium)` exposes all three tiers without
  `/swarm` overhead: `inherit` = `Neon (Medium)`, `flash` = `Hydrogen (Medium)`, `pro` = `Neon (High)`.
  - **Single repo (or independent repos, one chat per repo):** this session plans/orchestrates, spawns `self`
    (`inherit`) for code/docs, `Explore` (`flash` or `inherit`) for searches, `self` (`flash`) for independent gate
    re-runs, and fresh `diff-reviewer` (`pro`) for every review round.
  - **Connected multi-repo (`bxschema` -> `vision` / `mission` / `ml_detector`):** this session drives four stages
    directly (no middle `orc-*` layer):
    1. **Contract freeze:** sweep call sites with `Explore`, agree the cross-repo interface (`.fbs` fields, topics, job
       names, config keys), dependency order and per-repo `TESTS` invariants with the user (escalate hard architecture
       design to a `pro` subagent if needed), and write them into the owning `actions/` files.
    2. **Shared dependency first** (sequential, if touching `bxschema` / `bxmw`): code worker -> `flash` gate (rebuild
       `build/bxmw`) -> fresh `pro` `diff-reviewer` -> local merge. No downstream build runs while `build/bxmw` moves.
    3. **Downstream repos** (at most 2 active `inherit` workers at once, one per repo under `src/`): code worker ->
       `flash` gate -> fresh `pro` `diff-reviewer` -> local merge.
    4. **Cross-repo check:** one `flash` offline replay or parity check (or exact commands for the user), then update
       `actions/` and `handover/lead.md`.
- **Optional `/swarm`:** only use `swarm` tools when the user explicitly starts `/swarm`. Keep it collapsed (Coordinator
  on `Neon (Medium)` spawning leaf workers directly, no `orc-*` middle layer, no `swarm_monitor`, minimal `swarm_pane`,
  board posts under 100 words, max 2 active workers, `kill` once landed). Run `swarm(action="models")` first and pin
  exact model + thinking-level names. Never use `Carbon`.

| `CORE.md` term | Antigravity equivalent | How it's set |
|---|---|---|
| `global rules` | `GEMINI.md` and `~/.gemini/config/rules/` | auto-loaded |
| `lead` / `orchestrator` | Main session, Neon (Medium) | UI session model (in `/swarm`: Coordinator, `swarm` `model` on fallback) |
| `command-tier` | Hydrogen (Medium) | `invoke_subagent` `flash` (in `/swarm`: `swarm` `add` `model`) |
| `mid-tier` | Neon (Medium) | `invoke_subagent` `inherit` (in `/swarm`: `swarm` `add` `model`) |
| `top-tier` / escalation | Neon (High) | `invoke_subagent` `pro` (only for hard escalations or safety/concurrency tasks `Neon M` cannot hold) |
| `searcher` | `Explore`, Hydrogen (Medium) or Neon (Medium) | `invoke_subagent` `flash` / `inherit` (in `/swarm`: `explore-*`) |
| `reviewer` | `diff-reviewer`, Neon (High); escalated: Neon (XHigh) | `invoke_subagent` `pro` / user session (in `/swarm`: `review-*`) |
| `message peer` / `continue worker` | `send_message` by `conversationId` | in `/swarm`: `@<roster-name>` on the board (`swarm(action="status")`) |

## Harness notes
- **Lead start and handover (overrides `CORE.md` "Lead start"):** read `<ws>/src/md_files/handover/lead.md` first, then
  drive the workstreams from this single `Neon (Medium)` chat via `invoke_subagent`. Do not print ready-to-paste start
  prompts for separate chats. In the first reply, list what is ready for this chat to run from `lead.md`, ask any
  `blocks <session>` decisions, and list the open `before <step>` decisions; hold new work until the user says go. When
  updating or handing over `lead.md`, keep `CORE.md` §7's harness-neutral format (`## Sessions` with workstream,
  `actions/` or handover pointer, and next step; `blocks <session>` and `before <step>` tags) so the next
  `/orchestrator lead` works in either Antigravity or Claude Code.
- Quota fallback and `XHigh` rules: follow `gemini-model-routing.md`. In a regular session, notify the user to switch
  the chat model in the UI (`inherit` follows the session model); in `/swarm`, switch waiting workers via
  `swarm(action="model")`, never `kill` and `add`.
- For a reviewer spawned via `swarm add`, include the `diff-reviewer` prompt/output contract and pass only `feature` §4
  inputs (never the author's opinion).
- Workspaces: readers, searchers and reviewers use `workspace: "inherit"`. Don't use `workspace: "share"` or `"branch"`
  in shared workspaces whose build tooling expects `src/` and `build/`; only use them when the build accepts a separate
  working copy.
- **Land before `kill`:** `swarm(action="kill")` is permanent and deletes `share`/`branch` workspaces. Merge/land
  commits into the parent working copy first, then `kill`. Killing a worker does not kill its helpers; clean up helpers
  first.
