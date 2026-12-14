---
name: orchestrator
description: >
  Run a single-repo or connected multi-repo orchestrator in a regular Neon
  (Medium) session using invoke_subagent (with optional /swarm fallback). Each
  code change follows the feature skill. Invoke with "/orchestrator <workstream>"
  or "/orchestrator lead".
---

# Orchestrator

Read `CORE.md` in this skill's directory first for roles, delegation criteria, brief templates, escalation ladder and peer protocol.

## Antigravity harness map
- **Default (regular `Neon (Medium)` session + `invoke_subagent`):** exposes all three tiers without `/swarm` overhead (`inherit` = `Neon (Medium)`, `flash` = `Hydrogen (Medium)`, `pro` = `Neon (High)`).
  - **Single repo:** plan/orchestrate directly; spawn `self` (`inherit`) for scoped code/docs beyond the direct-edit cap, `Explore` (`flash` or `inherit`) for wide searches, `self` (`flash`) for noisy/long independent gate re-runs (run fast, short-output gates directly), and fresh `diff-reviewer` (`pro`) when `feature` §4 requires review.
  - **Connected multi-repo (`bxschema` → `vision` / `mission` / `ml_detector`):** drive four stages directly (no middle `orc-*` layer):
    1. **Contract freeze:** sweep call sites with `Explore`, agree interfaces (`.fbs`, topics, job names, config keys), order and `TESTS` invariants with the user (escalate hard design to `pro` if needed), and write them into the owning `actions/` files.
    2. **Shared dependency first** (sequential for `bxschema` / `bxmw`): code worker → gate (`build/bxmw`) → fresh `pro` `diff-reviewer` → local merge. No downstream build while `build/bxmw` moves.
    3. **Downstream repos** (at most 2 active `inherit` workers at once, one per repo under `src/`): code worker → gate → fresh `pro` `diff-reviewer` → local merge.
    4. **Cross-repo check:** offline replay or parity check (or exact commands for the user), then update `actions/` and `handover/lead.md`.
- **Optional `/swarm`:** only when the user explicitly invokes `/swarm`. Keep it collapsed (Coordinator on `Neon (Medium)` spawning leaf workers directly, no `orc-*` layer, no `swarm_monitor`, minimal `swarm_pane`, board posts <100 words, max 2 active workers, `kill` once landed). Run `swarm(action="models")` first and pin exact names. Never use `Carbon`.

| `CORE.md` term | Antigravity equivalent | How it's set |
|---|---|---|
| `global rules` | `GEMINI.md` and `~/.gemini/config/rules/` | auto-loaded |
| `lead` / `orchestrator` | Main session, Neon (Medium) | UI model (`/swarm`: Coordinator, `swarm` `model`) |
| `command-tier` | Hydrogen (Medium) | `invoke_subagent` `flash` (`/swarm`: `swarm` `add`) |
| `mid-tier` | Neon (Medium) | `invoke_subagent` `inherit` (`/swarm`: `swarm` `add`) |
| `top-tier` / escalation | Neon (High) | `invoke_subagent` `pro` (hard escalations / safety / concurrency) |
| `searcher` | `Explore`, Hydrogen (M) or Neon (M) | `invoke_subagent` `flash` / `inherit` (`/swarm`: `explore-*`) |
| `reviewer` | `diff-reviewer`, Neon (High); escalated: Neon (XHigh) | `invoke_subagent` `pro` (`/swarm`: `review-*`) |
| `message peer` / `continue worker` | `send_message` by `conversationId` | `/swarm`: `@<roster-name>` (`swarm(action="status")`) |

## Harness notes
- **Lead start and handover (overrides `CORE.md` "Lead start"):** read `<ws>/src/md_files/handover/lead.md` first, then drive workstreams from this single `Neon (Medium)` chat via `invoke_subagent` (no separate-chat start prompts). In the first reply, list what is ready, ask `blocks <session>` decisions, and list `before <step>` decisions; hold new work until go. Keep `lead.md` in `CORE.md` §7's harness-neutral format so the next `/orchestrator lead` works in AGY or Claude Code.
- **Quota fallback and `XHigh`:** follow `gemini-model-routing.md`. In `/swarm`, switch waiting workers via `swarm(action="model")`, never `kill` and `add`.
- **Swarm reviewer:** include `diff-reviewer`'s output contract and pass only `feature` §4 inputs (never the author's opinion).
- **Workspaces:** readers, searchers and reviewers use `workspace: "inherit"`. Don't use `share`/`branch` when the build expects `src/` and `build/`.
- **Land before `kill`:** `swarm(action="kill")` is permanent and deletes `share`/`branch` workspaces. Merge commits into the parent working copy and clean up helpers first.
