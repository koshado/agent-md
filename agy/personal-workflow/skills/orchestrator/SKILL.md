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
  adding the first workers, sets the dependency order at kickoff on multi-workstream work (which interface or schema
  freezes first, what runs in parallel against a stub, what waits), answers what the open-work lists, docs and code
  already settle, brings the user only new decisions (§6), checks recorded decisions, and coordinates shared-checkout
  moves (§4). No feature work, so its context lasts.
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
| Worker, scripted (§3) | Hydrogen (Medium) | Haiku | `swarm` `add` `model` (or `invoke_subagent` `flash`) |
| Worker, code (§3) | Neon (Medium) | Sonnet high | `swarm` `add` `model` (outside `/swarm`, `invoke_subagent` `inherit`) |
| Worker, judgement (§3) | Neon (High) | Opus high | `swarm` `add` `model` (or `invoke_subagent` `pro` / `inherit`) |
| Wide search, log reading (`explore-*`) | Neon (Medium) or Hydrogen (Medium) | Sonnet medium / Haiku | `swarm` `add` `model` (or `invoke_subagent` `inherit` / `flash`) |
| Reviewer (`review-*` / `diff-reviewer`) | Neon (High) | Opus high | `swarm` `add` `model` (or `invoke_subagent` `pro`) |
| Reviewer, escalated | Neon (XHigh) | Opus xhigh | `swarm` `add` `model` (or user session) |

- Escalate the reviewer only for concurrency or timing, safety- or security-critical paths, or when the user asks.
- Trial of the scripted and mid-tier workers until 2026-12-21. After each code worker (Neon Medium or High) or scripted
  edit job, append one row to `<ws>/src/md_files/WORKER_TRIAL.md`: date, workstream, task in a few words, model, review
  rounds, result (merged, handed to Neon High / Opus, sent to the user). Log a scripted gate re-run only when it
  misfires. On 2026-12-21 the lead sums it up for the user, who decides whether the rows stay.
- **Quota fallback:** When Gemini usage/quota runs out, switch waiting workers (or the coordinator) to their Claude
  equivalent via `swarm(action="model", name=..., model=...)` — never `kill` and `add` instead, so conversation history
  is preserved. Outside `/swarm`, notify the user to switch the UI session model.
- Outside `/swarm`, `invoke_subagent` only accepts coarse tiers (`pro`, `inherit`, `flash`, `flash_lite`); use `/swarm`
  whenever exact model + thinking-level routing or automatic quota fallback is needed.
- Never switch a running worker's model except for quota/capacity or user request: each model has its own prompt cache.

## 3. Do it yourself, or spawn a worker
Do it yourself only for:
- judgement and planning reads (interfaces, cited functions during review triage);
- state and coordination edits (`actions/`, `HANDOVER.md`, `WORKER_TRIAL.md`, a single config value, and
  doc/comment/typo fixes);
- one-shot code edits under about 20 changed lines in one or two files, whose target is already in context, needing no
  extra discovery and either no build/test or one fast check with short output. If a direct edit fails a build or test,
  or starts pulling in other files, stop and hand it to a worker.

Spawn a worker for everything else: any change entering the `feature` edit-build-test loop, independent pieces that can
run in parallel, bulk mechanical edits, and jobs whose reading or output would flood your context (long builds, a wide
search: `Explore`).

Pick the worker's model from the task; the first match wins, and when unsure take the stronger model:
1. **Hydrogen (Medium) (fallback: Haiku):** the brief states the result exactly and leaves no choice: text replacements
   with the old and new text given (any number of files), or a noisy fixed command sequence such as an independent gate
   re-run (`feature` §3). Scripted workers never write or change code or tests. Run short git commands (branch switch,
   merge) directly instead of spawning a scripted worker.
2. **Neon (High) (fallback: Opus high):** the task has any of: a port; a design choice still open; debugging an unknown
   root cause (the Neon (High) worker finds and fixes it); concurrency or timing; an interface, schema or
   message format another component reads; a multi-module change unless module boundaries are fixed in the brief;
   vehicle-facing or safety-relevant code; a rewrite of an existing test; an acceptance criterion you can't state as an
   observable check.
3. **Neon (Medium) (fallback: Sonnet high):** everything else: code changes and new tests inside one module (or across
   modules with fixed boundaries), root cause known, every acceptance criterion observable, the gate commands known.

One code worker per change. For a fix round, `@mention` the same worker on the board (in `/swarm`) or message it with
`send_message` (outside `/swarm`) using the fix-round skeleton below. If a mid-tier worker's fix round fails review
too, hand the change to a fresh Neon (High) worker; §6 counts review loops from there. Always spawn a **fresh** reviewer
for each review round.

A scripted worker's brief: the exact edits or commands, and: on anything the brief didn't foresee (text not found, a
failed build or test), stop, change nothing more, and report the exit code and failing lines word for word. On a passing
command run, report the exit code and the build or test tool's summary line word for word. Shared md files are edited by
quoting the exact text (§4).

A spawned code worker/helper sees nothing of the caller's conversation (unless forked); the brief is all it knows. Keep
briefs detailed but pruned: state the decision, not the deliberation (no session history or rejected options); point to
`path:line` or symbols instead of pasting repo code (inline only rules from memory or open-work lists not in the repo);
write `none` for an empty section. Write the TESTS section yourself (test cases, edge cases, invariants); don't leave
test design to the worker.

```text
GOAL: <what changes, 1-2 lines>
START AT: <path:line or symbols already located>
SCOPE: <allowed files or modules; outside this, stop and report>
CONSTRAINTS: <interfaces, schemas, message formats and patterns to keep; module to extend (GEMINI.md rule 10); touched rules from memory or open-work lists>
ACCEPTANCE: <observable checks>
TESTS: <required test cases, edge cases and invariants>
GATE: <exact build and test commands (feature §3)>
RULES: commit each logical unit once it builds and passes; don't spawn extra agents unless you are an orchestrator; never change an existing test's expectation; stop after 3 failed gate runs without shrinking the failure set (or 5 failed runs total on one unit) with command, failing lines and what you tried; report back to your caller by name in under 200 words (done or not, commits made, gate tally, open questions).
```

Fix-round message (`@mention` or `send_message` to the same worker; never paste raw `diff-reviewer` output):

```text
FIX ROUND <n>:
FIX (whole defect class, not only the cited line):
- <file:line>: <triaged, confirmed BLOCKER/MAJOR (plus any chosen MINOR) and required fix>
DO NOT TOUCH: <PRE_EXISTING or dropped items>
GATE: <exact commands; commit and report in under 200 words>
```

A worker that stops as stuck gets one new brief naming the cause. If it stops again, a mid-tier worker's task goes to a
fresh Neon (High) worker; a Neon (High) worker's goes to the user (§6). Give the reviewer the same constraints
(`feature` §4).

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
