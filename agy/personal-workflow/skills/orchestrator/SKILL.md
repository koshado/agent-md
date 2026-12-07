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
A repo's own agent rules also replace this skill's model, approval, git and workspace rules (`GEMINI.md` rule 12).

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

| Role | Gemini model & thinking level | How it's set |
|---|---|---|
| Lead (coordinator) | Neon (High) | Session model; `swarm` `model` on fallback |
| Orchestrator (`orc-*`) | Neon (High) | `swarm` `add` `model` |
| Worker, gate re-run (§3) | Hydrogen (Medium) | `swarm` `add` `model` (or `invoke_subagent` `flash`) |
| Worker, code (§3) | Neon (Medium) | `swarm` `add` `model` (outside `/swarm`, `invoke_subagent` `inherit`) |
| Worker, judgement (§3) | Neon (High) | `swarm` `add` `model` (or `invoke_subagent` `pro` / `inherit`) |
| Wide search, log reading (`explore-*`) | Neon (Medium) or Hydrogen (Medium) | `swarm` `add` `model` (or `invoke_subagent` `inherit` / `flash`) |
| Reviewer (`review-*` / `diff-reviewer`) | Neon (High) | `swarm` `add` `model` (or `invoke_subagent` `pro`) |
| Reviewer, escalated | Neon (XHigh) | `swarm` `add` `model` (or user session) |

- Escalate the reviewer only for concurrency or timing, safety- or security-critical paths, or when the user asks.
- **Worker trial (until 2026-12-11, agent-maintained):** log each code worker and each misfired gate re-run in
  `<ws>/src/md_files/WORKER_TRIAL.md` per its header. On or after 2026-12-11, the first lead or orchestrator session
  sums it up for the user and proposes keeping or dropping the cheaper tiers; don't wait for the user to ask.
- Quota fallback and `XHigh` rules: follow `gemini-model-routing.md` (switch waiting workers via `swarm(action="model")`,
  never `kill` and `add`).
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
run in parallel, and jobs whose reading or output would flood your context (long builds, a wide search: `Explore`).

Pick the worker's model from the task; the first match wins, and when unsure take the stronger model:
1. **Hydrogen (Medium):** noisy fixed command sequences with no judgement, such as an independent gate re-run
   (`feature` §3). Never edits files, code or tests. Run short git commands (branch switch, merge) directly instead of
   spawning a worker.
2. **Neon (High):** the task has any of: a port; a design choice still open; debugging an unknown root cause (the Neon
   (High) worker finds and fixes it); concurrency or timing; an interface, schema or message format another component
   reads; a multi-module change unless module boundaries are fixed in the brief; vehicle-facing or safety-relevant code;
   a rewrite of an existing test; an acceptance criterion you can't state as an observable check.
3. **Neon (Medium):** everything else: code changes and new tests inside one module (or across modules with fixed
   boundaries), root cause known, every acceptance criterion observable, the gate commands known.

One code worker per change. Always spawn a fresh reviewer for each review round.

A gate-rerun worker's brief: the exact commands, and: on any failed build or test, stop, change nothing, and report the
exit code and failing lines word for word; on pass, report the exit code and the build or test tool's summary line word
for word.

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

**Escalation ladder (overrides `feature` §3's 3-fix `DESIGN_FLAW` cap and §6's 2-loop stop while mid-tier workers run):**
- **Stuck worker** (hits 3 failed gate runs without shrinking failures, or 5 failed runs total on one unit): if the cause
  is a real `DESIGN_FLAW`, stop and escalate to the user. If the brief missed a constraint, send one new brief naming
  the cause. If it stops again, hand a mid-tier worker's task to a fresh Neon (High) worker; escalate a Neon (High)
  worker's task to the user (§6).
- **Failed review:** continue the same code worker (`@mention` in `/swarm` or `send_message` outside `/swarm`) for the
  fix round. If a mid-tier worker's fix round fails review too, hand the change to a fresh Neon (High) worker;
  `feature` §6's two-loop stop counts from there. Give the reviewer the same constraints (`feature` §4).

For a reviewer spawned via `swarm add`, include the `diff-reviewer` prompt/output contract and pass only the `feature`
§4 inputs (never the author's opinion).

## 4. Shared checkouts and workspaces
- Before moving a shared checkout (branch switch, merge, detached commit) or rebuilding a shared dependency (`bxschema`,
  `bxmw`) that can break other sessions' shared `build/` tree, tell `@coordinator` (Lead) and wait for its go; it warns
  affected orchestrators.
- Readers, searchers and reviewers use `workspace: "inherit"`.
- One writer per checkout. Don't use `workspace: "share"` or `"branch"` in shared workspaces whose build tooling expects
  `src/` and `build/`. Only use them when the build accepts a separate working copy; outside `/swarm`, the user sets up
  a second checkout.
- **Land before `kill`:** `swarm(action="kill")` is permanent and deletes the worker's `share`/`branch` workspace.
  Merge/land its commits into the parent working copy first, then `kill` finished workers and helpers. Killing an
  orchestrator does not kill its helpers — clean up helpers first.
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
- Escalate on `feature` §6's triggers, a `CONFLICT` (§5), or any policy or effort exception.
- Everything else (minor internal ambiguities): decide locally from the repo, its rules and the open-work lists; say
  which reading you picked in the report (overrides `GEMINI.md` rule 2 for internal details).
- Read the code it rests on (whole functions) before relaying a code finding as confirmed.
- The Lead collects orchestrators' open items into one numbered list for the user; answers go into the owning part's
  open-work list.

## 7. Context and handover
- Keep your context for decisions: cut build and test output to the tally and the failing lines.
- Hand over by `GEMINI.md`'s handover rule; list open board requests / active workers in your section, and stop.
