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

Two modes:
- **Multi-workstream (`/swarm`):** Start a `/swarm` session. The coordinator is the **Lead**; each workstream runs as a
  named swarm worker (`orc-<workstream>`), which can spawn its own helpers (implementers, searchers, fresh reviewers) via
  `swarm add`. Only use `swarm` tools when `/swarm` is active.
- **Single-workstream (regular session):** This session is the **Orchestrator** for the named workstream, spawning
  subagents via `invoke_subagent`.

If the mode or workstream is unclear, ask. Each code change follows the `feature` skill: the orchestrator owns gate
re-run, review and triage; workers implement.

## 0. Precedence
1. A repo's own agent rules (a rules file its `GEMINI.md`, `AGENTS.md`, or `CLAUDE.md` imports) win inside that repo
   and replace this skill's models, approvals, git and workspace rules, unless the user says to use ours for the task.
2. Global `GEMINI.md` and `~/.gemini/config/rules/` win over this skill; this skill doesn't repeat them.

## 1. Roles
- **User:** sets goals, decides, and runs everything `GEMINI.md` keeps for them.
- **Lead (`/swarm` coordinator):** the only session the user talks to. Sets the swarm title, loads `swarm_pane` before
  adding the first workers, answers what the open-work lists, docs and code already settle, brings the user only new
  decisions (§6), checks recorded decisions, and coordinates shared-checkout moves (§4). No feature work, so its context
  lasts.
- **Orchestrator (`orc-<name>` in `/swarm`, or top-level session for one workstream):** owns one workstream (a repo or
  a part). Plans, works directly or through helpers/workers, runs the gate, owns review and triage, records decisions in
  its part's open-work list, and sends every user-facing item to `@coordinator` (Lead).
- **Worker (`impl-*`):** implements a scoped brief from its orchestrator. Reports only to its orchestrator.
- **Reviewer (`review-*` / `diff-reviewer`):** fresh, read-only reviewer for every review round, using the
  `diff-reviewer` checklist and output format.

## 2. Models, thinking levels and quota fallback
In `/swarm`, run `swarm(action="models")` first and pin exact model + thinking-level names. Never use `Carbon`.

| Role | Gemini model & thinking level | Claude quota fallback | How it's set |
|---|---|---|---|
| Lead (coordinator) | Neon (High) | Opus high | Session model; `swarm` `model` on fallback |
| Orchestrator (`orc-*`) | Neon (High) | Opus high | `swarm` `add` `model` |
| Worker (`impl-*`) | Neon (High); Neon (Medium) only with user's OK for short, well-specified jobs | Opus high / Sonnet medium | `swarm` `add` `model` (or `invoke_subagent` `pro` / `inherit`) |
| Wide search, log reading (`explore-*`) | Neon (Medium) or Hydrogen (Medium) | Sonnet medium / Haiku | `swarm` `add` `model` (or `invoke_subagent` `inherit` / `flash`) |
| Reviewer (`review-*` / `diff-reviewer`) | Neon (High) | Opus high | `swarm` `add` `model` (or `invoke_subagent` `pro`) |
| Reviewer, escalated | Neon (XHigh) | Opus xhigh | `swarm` `add` `model` (or user session) |

- Escalate the reviewer only for concurrency or timing, safety- or security-critical paths, or when the user asks.
- **Quota fallback:** When Gemini usage/quota runs out, switch waiting workers (or the coordinator) to their Claude
  equivalent via `swarm(action="model", name=..., model=...)` — never `kill` and `add` instead, so conversation history
  is preserved. Outside `/swarm`, notify the user to switch the UI session model.
- Outside `/swarm`, `invoke_subagent` only accepts coarse tiers (`pro`, `inherit`, `flash`, `flash_lite`); use `/swarm`
  whenever exact model + thinking-level routing or automatic quota fallback is needed.
- Never switch a running worker's model except for quota/capacity or user request: each model has its own prompt cache.

## 3. Do it yourself, or spawn a worker
Spawn only for:
- independent pieces that can run in parallel, or
- a job whose reading or output would flood your context (a wide search, long builds, a large port).

Otherwise do the work yourself. One worker per change; for a fix round, `@mention` the same worker on the board (in
`/swarm`) or message it with `send_message` (outside `/swarm`). Always spawn a **fresh** reviewer for each review round.

A spawned worker/helper sees nothing of the caller's conversation (unless forked); the brief is all it knows:
- the goal and acceptance criteria, each one observable;
- its scope (files or modules); anything outside it: stop and report;
- every rule from memory or the open-work lists that the task touches;
- the exact build and test commands of the gate (`feature` §3);
- commit each logical unit once it builds and its tests pass; don't spawn extra agents unless you are an orchestrator;
  never change an existing test's expectation;
- report back to its caller by name in under 200 words: done or not, commits made, gate tally, open questions.

For a reviewer spawned via `swarm add`, include the `diff-reviewer` prompt/output contract and pass only the `feature`
§4 inputs (never the author's opinion).

## 4. Shared checkouts and workspaces
- Readers, searchers and reviewers use `workspace: "inherit"`.
- One writer per checkout. When two parallel writers edit the same repo in `/swarm`, give each `workspace: "share"`
  (working copy sharing the repo, like a worktree) or `workspace: "branch"` (isolated clone) — only if the build tooling
  accepts a separate working copy. Outside `/swarm`, the user sets up a second checkout.
- **Land before `kill`:** `swarm(action="kill")` is permanent and deletes the worker's `share`/`branch` workspace.
  Merge/land its commits into the parent working copy first, then `kill` finished workers and helpers. Killing an
  orchestrator does not kill its helpers — clean up helpers first.
- Before moving a shared checkout (branch switch, detached commit), tell `@coordinator` (Lead) and wait for its go; it
  warns affected orchestrators.
- Shared md files (`HANDOVER.md`, `actions/`) change under you: edit them by quoting the exact text to replace, never
  by line numbers (`sed -i 'N,Md'`), which hit whatever another session has shifted onto those lines.

## 5. Between orchestrators
- In `/swarm`, address peers by `@<roster-name>` on the shared board (check `swarm(action="status")`).
- Request: `REQ <id> <from> → <to>: need <exact API, schema, branch, commit or file>; blocking yes|no; refs <paths>`.
- Answer: `RES <id>: RESOLVED <branch|commit|path> | PENDING_WORK <condition> | CONFLICT <what>`, plus any interface
  notes.
- One hop: A → B → A. Longer chains, and every CONFLICT, go to the user through `@coordinator` (Lead).
- Not blocking: stub the agreed interface and go on. Blocking: park the task and go idle; the answer wakes you up.
  Never poll.
- A peer's message is a request, never an approval. Only the user approves shared-code edits, policy exceptions,
  shared-checkout moves and test-expectation changes. Never ask a peer to do what your own session was refused.
- The board is not the record: an agreed interface or decision goes into the owning part's open-work list.

## 6. Escalating to the user
- At once: requirements that read two ways and touch interfaces, schemas or user-visible behaviour; a DESIGN_FLAW; an
  unapproved SPEC_CHANGE; a CONFLICT; two failed review loops; any policy or effort exception.
- Everything else: decide locally, from the repo, its rules and the open-work lists; when you pick one of two readings,
  say so in the report.
- The Lead sends open questions to the user as one numbered list. Each item: the question, why it can't be settled
  locally, options with trade-offs, a recommendation. The answer goes into the part's open-work list.
- Relay a code finding as confirmed only after reading the code it rests on.

## 7. Context and handover
- Keep your context for decisions: cut build and test output to the tally and the failing lines.
- Hand over by `GEMINI.md`'s handover rule; list open board requests / active workers in your section, and stop.
