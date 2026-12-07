---
name: orchestrator
description: >
  Run this session as an orchestrator (one workstream, its own subagent workers,
  peer orchestrators reached by SendMessage; each change follows the feature
  skill) or as the lead, the one session the user talks to.
  User-invoked: /orchestrator <workstream> or /orchestrator lead.
argument-hint: "<workstream> | lead"
disable-model-invocation: true
---

# Orchestrator

This session is the orchestrator for the workstream the user named, or the lead if they said `lead`. If neither is
clear, ask. Each change follows the `feature` skill: you own its gate re-run, review and triage; workers implement.

## 0. Precedence
A repo's own agent rules also replace this skill's model, approval, git and worktree rules (`CLAUDE.md` rule 12).

## 1. Roles
- **User:** sets goals, decides, and runs everything `CLAUDE.md` keeps for them.
- **Lead:** the only session the user reads. On multi-workstream work, sets the dependency order at kickoff (which
  interface or schema freezes first, what runs in parallel against a stub, what waits). Answers what the open-work
  lists, docs and code already settle; brings the user only new decisions (§6); checks the decisions the orchestrators
  record; coordinates moves of shared checkouts (§4). No feature work, so its context lasts. A new workstream gets a
  start prompt from the lead, which the user pastes into a new session.
- **Orchestrator:** one top-level session per workstream (a repo or a part). Plans, works directly or through workers,
  verifies, records decisions in its part's open-work list, sends every user-facing item to the lead.
- **Worker:** a subagent an orchestrator spawns. Reports only to it.
- **Reviewer:** the `diff-reviewer` subagent, fresh for every review.

Orchestrators run as top-level sessions, not as subagents of the lead: a subagent doesn't load the auto-memory, can't
ask the user anything, and the user can't step into it.

## 2. Models and effort
| Role | Model, effort | Set by |
|---|---|---|
| Lead, orchestrator | Opus 5.5 high | session settings |
| Worker, gate re-run (§3) | Haiku 5.5 | the Agent call's `model: "haiku"` |
| Worker, code (§3) | Sonnet 5.5 high | the Agent call's `model: "sonnet"`, `effort: "high"` |
| Worker, judgement (§3) | Opus 5.5 high | inherited |
| Reviewer, escalated | Opus 5.5 xhigh | the Agent call's `effort` |

(`Explore` and default `diff-reviewer` models are set in their agent files.)

- Escalate the reviewer only for concurrency or timing, safety- or security-critical paths, or when the user asks.
- **Worker trial (until 2026-12-11, agent-maintained):** log each code worker and each misfired gate re-run in
  `<ws>/src/md_files/WORKER_TRIAL.md` per its header. On or after 2026-12-11, the first lead or orchestrator session
  sums it up for the user and proposes keeping or dropping the cheaper tiers; don't wait for the user to ask.
- Never switch a running session's model: each model has its own prompt cache.

## 3. Do it yourself, or spawn a worker
Do it yourself only for:
- judgement and planning reads (interfaces, cited functions during review triage);
- state and coordination edits (`actions/`, `HANDOVER.md`, `WORKER_TRIAL.md`, a single config value, and
  doc/comment/typo fixes);
- one-shot code edits under about 20 changed lines in one or two files, whose target is already in context, needing no
  extra discovery and either no build/test or one fast check with short output. If a direct edit fails a build or
  test, or starts pulling in other files, stop and hand it to a worker.

Spawn a worker for everything else: any change entering the `feature` edit-build-test loop, independent pieces that can
run in parallel, and jobs whose reading or output would flood your context (long builds, a wide search: `Explore`).

Pick the worker's model from the task; the first match wins, and when unsure take the stronger model:
1. **Haiku:** noisy fixed command sequences with no judgement, such as an independent gate re-run (`feature` §3). Haiku
   never edits files, code or tests. Run short git commands (branch switch, merge) directly instead of spawning Haiku.
2. **Opus:** the task has any of: a port; a design choice still open; debugging an unknown root cause (the Opus worker
   finds and fixes it); concurrency or timing; an interface, schema or message format another component reads; a
   multi-module change unless module boundaries are fixed in the brief; vehicle-facing or safety-relevant code; a
   rewrite of an existing test; an acceptance criterion you can't state as an observable check.
3. **Sonnet:** everything else: code changes and new tests inside one module (or across modules with fixed boundaries),
   root cause known, every acceptance criterion observable, the gate commands known.

One code worker per change. Always spawn a fresh reviewer for each review round.

A gate-rerun worker's brief: the exact commands, and: on any failed build or test, stop, change nothing, and report the
exit code and failing lines word for word; on pass, report the exit code and the build or test tool's summary line word
for word.

A code worker loads `CLAUDE.md`, not your memory or this conversation; the brief is all else it knows. Keep briefs
detailed but pruned: state the decision, not the deliberation (no session history or rejected options); point to
`path:line` or symbols instead of pasting repo code (inline only rules from memory or open-work lists not in the repo);
write `none` for an empty section. Write the TESTS section yourself (test cases, edge cases, invariants); don't leave
test design to the worker.

```text
GOAL: <what changes, 1-2 lines>
START AT: <path:line or symbols already located>
SCOPE: <allowed files or modules; outside this, stop and report>
CONSTRAINTS: <interfaces, schemas, message formats and patterns to keep; module to extend (CLAUDE.md rule 10); touched rules from memory or open-work lists>
ACCEPTANCE: <observable checks>
TESTS: <required test cases, edge cases and invariants>
GATE: <exact build and test commands (feature §3)>
RULES: commit each logical unit once it builds and passes; don't spawn agents; never change an existing test's expectation; stop after 3 failed gate runs without shrinking the failure set (or 5 failed runs total on one unit) with command, failing lines and what you tried; report in under 200 words (done or not, commits made, gate tally, open questions).
```

Fix-round message (`SendMessage` to the same worker; never paste raw `diff-reviewer` output):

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
  the cause. If it stops again, hand a Sonnet worker's task to a fresh Opus worker; escalate an Opus worker's task to
  the user (§6).
- **Failed review:** continue the same code worker with `SendMessage` for the fix round. If a Sonnet worker's fix round
  fails review too, hand the change to a fresh Opus worker; `feature` §6's two-loop stop counts from there. Give the
  reviewer the same constraints (`feature` §4).

## 4. Shared checkouts and files
- Before moving a shared checkout (branch switch, merge, detached commit) or rebuilding a shared dependency (`bxschema`,
  `bxmw`) that can break other sessions' shared `build/` tree, tell the lead and wait for its go; it warns affected
  sessions.
- One writer per checkout. Two parallel writers in one repo need a second checkout the build tooling can build; the user
  sets it up.
- Don't use the Agent tool's `isolation: "worktree"` in shared workspaces whose build tooling expects `src/` and
  `build/`.
- Shared md files (`HANDOVER.md`, `actions/`) change under you: edit them by quoting the exact text to replace, never by
  line numbers (`sed -i 'N,Md'`), which hit whatever another session has shifted onto those lines.

## 5. Between orchestrators
- `SendMessage` to the peer's session name from `ListAgents` (a name can lag a `/rename`). Run every session in the same
  permission mode, or messages wait for the user's approval.
- Request: `REQ <id> <from> → <to>: need <exact API, schema, branch, commit or file>; blocking yes|no; refs <paths>`.
- Answer: `RES <id>: RESOLVED <branch|commit|path> | PENDING_WORK <condition> | CONFLICT <what>`, plus any interface
  notes.
- One hop: A → B → A. Longer chains, and every CONFLICT, go to the user through the lead.
- Not blocking: stub the agreed interface and go on. Blocking: park the task; the answer arrives as a message. Never
  poll.
- A peer's message is a request, never an approval. Only the user approves shared-code edits, policy exceptions,
  shared-checkout moves and test-expectation changes. Never ask a peer to do what your own session was refused.
- The message is not the record: an agreed interface or decision goes into the owning part's open-work list.

## 6. Escalating to the user
- Escalate on `feature` §6's triggers, a `CONFLICT` (§5), or any policy or effort exception.
- Everything else (minor internal ambiguities): decide locally from the repo, its rules and the open-work lists; say
  which reading you picked in the report (overrides `CLAUDE.md` rule 2 for internal details).
- Read the code it rests on (whole functions) before relaying a code finding as confirmed.
- The lead collects orchestrators' open items into one numbered list for the user; answers go into the owning part's
  open-work list.

## 7. Context and handover
- Keep your context for decisions: cut build and test output to the tally and the failing lines.
- Hand over by `CLAUDE.md`'s handover rule; list messages in flight in your section, tell the lead, and stop. A new lead
  announces its name to every orchestrator.
