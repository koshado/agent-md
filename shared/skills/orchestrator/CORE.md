# Orchestrator core

Harness-neutral rules for the `orchestrator` skill. Map the terms below (`lead`, `orchestrator`, `command-tier`,
`mid-tier`, `top-tier`, `reviewer`, `searcher`, peer messaging, workspaces) using the harness table in `SKILL.md`.

If the mode or workstream is unclear, ask. Each code change follows the `feature` skill: the orchestrator owns gate
re-run, review and triage; workers implement.

**Lead start:** before anything else, read `<ws>/src/md_files/handover/lead.md` (§7), whether or not the start prompt
names it. In your first reply, ask the user the open decisions tagged "blocks <session>". Once those are answered (or
at once if there are none), give one ready-to-paste start prompt (one code block each) per `## Sessions` entry that
the answers still leave needed, then list the "before <step>" decisions; no other work before that.

## 0. Precedence
A repo's own agent rules also replace this skill's model, approval, git and workspace/worktree rules (global feature-skill rule).

## 1. Roles
- **User:** sets goals, decides, and runs everything global rules keep for them.
- **Lead:** the only session the user reads. On multi-workstream work, sets the dependency order at kickoff (which
  interface or schema freezes first, what runs in parallel against a stub, what waits). Answers what the open-work
  lists, docs and code already settle; brings the user only new decisions (§6); checks the decisions orchestrators
  record; coordinates shared-checkout moves (§4). No feature work, so its context lasts.
- **Orchestrator:** owns one workstream (a repo or a part). Plans, works directly or through workers, runs the gate,
  owns review and triage, records decisions in its part's open-work list, and sends every user-facing item to the lead.
- **Worker:** implements a scoped brief from its orchestrator. Reports only to its orchestrator.
- **Reviewer:** fresh, read-only `diff-reviewer` for every review round.

## 2. Tiers, trial and cache
- Escalate the reviewer only for concurrency or timing, safety- or security-critical paths, or when the user asks.
- **Worker trial (until 2026-12-11, agent-maintained):** when a worker that edits files or runs the gate
  reports (GROUND-RULES workers too), append its row to `<ws>/src/md_files/WORKER_TRIAL.md` using that file's columns.
  On 2026-12-11 the first lead or orchestrator session sums it up for the user as that file says; don't wait to be asked.
- Never switch a running session's or worker's model except for quota/capacity or user request: each model has its own
  prompt cache.

## 3. Do it yourself, or spawn a worker
Do it yourself only for:
- judgement and planning reads (interfaces, cited functions during review triage);
- state and coordination edits (`actions/`, `handover/`, `WORKER_TRIAL.md`, a single config value, and
  doc/comment/typo fixes);
- one-shot code edits under about 20 changed lines in one or two files, whose target is already in context, needing no
  extra discovery and either no build/test or one fast check with short output. Direct edits to logic, config or tests
  still run `feature` §3–§4, and edits touching shared interfaces, schemas, concurrency/locks or build files never skip
  full checks. If a direct edit fails a build or test, or starts pulling in other files, stop and hand it to a worker.

Spawn a worker for everything else: any change entering the `feature` edit-build-test loop, independent pieces that can
run in parallel, and jobs whose reading or output would flood your context (long builds, a wide search via `searcher`).

Pick the worker's tier from the task; the first match wins, and when unsure take the stronger tier:
1. **Command-tier:** noisy fixed command sequences with no judgement, such as an independent gate re-run (`feature` §3).
   Never edits files, code or tests. Run short git commands (branch switch, merge) directly instead of spawning a worker.
2. **Top-tier:** the task has any of: a port; a design choice still open; debugging an unknown root cause (the worker
   finds and fixes it); concurrency or timing; an interface, schema or message format another component reads; a
   multi-module change unless module boundaries are fixed in the brief; vehicle-facing or safety-relevant code; a
   rewrite of an existing test; an acceptance criterion you can't state as an observable check.
3. **Mid-tier:** everything else: code changes and new tests inside one module (or across modules with fixed
   boundaries), root cause known, every acceptance criterion observable, the gate commands known.

One code worker per change. Always spawn a fresh reviewer for each review round.

A gate-rerun worker's brief: the exact commands, and: on any failed build or test, stop, change nothing, and report the
exit code and failing lines word for word; on pass, report the exit code and the build or test tool's summary line word
for word.

A code worker sees nothing of your conversation or memory (unless forked); the brief is all else it knows. Keep briefs
detailed but pruned: state the decision, not the deliberation (no session history or rejected options); point to
`path:line` or symbols instead of pasting repo code (inline only rules from memory or open-work lists not in the repo);
write `none` for an empty section. Write the TESTS section yourself (test cases, edge cases, invariants); don't leave
test design to the worker.

```text
GOAL: <what changes, 1-2 lines>
START AT: <path:line or symbols already located>
SCOPE: <allowed files or modules; outside this, stop and report>
CONSTRAINTS: <interfaces, schemas, message formats and patterns to keep; module to extend (global "Extend before you add" rule); touched rules from memory or open-work lists>
ACCEPTANCE: <observable checks>
TESTS: <required test cases, edge cases and invariants>
GATE: <exact build and test commands (feature §3)>
RULES: commit each logical unit once it builds and passes; don't spawn extra agents unless you are an orchestrator; never change an existing test's expectation; stop after 3 failed gate runs without shrinking the failure set (or 5 failed runs total on one unit) with command, failing lines and what you tried; report back to your caller in under 200 words (done or not, commits made, gate tally with the test tool's summary line word for word, open questions).
```

Fix-round message (message the same worker; never paste raw `diff-reviewer` output):

```text
FIX ROUND <n>:
FIX (whole defect class, not only the cited line):
- <file:line>: <triaged, confirmed BLOCKER/MAJOR (plus any chosen MINOR) and required fix>
DO NOT TOUCH: <PRE_EXISTING or dropped items>
GATE: <exact commands; commit and report in under 200 words>
```

**Escalation ladder (overrides `feature` §3's 3-fix `DESIGN_FLAW` cap and §6's 2-loop stop for workers):**
- **Independent gate fails after worker reports green:** send the failing lines back to that worker and count the
  failure toward its stuck cap.
- **Stuck worker** (hits 3 failed gate runs without shrinking failures, or 5 failed runs total on one unit): if the cause
  is a real `DESIGN_FLAW`, stop and escalate (§6: through the lead when one runs, else the user). If the brief missed a
  constraint, send one new brief naming the cause. If it stops again, hand a mid-tier worker's task to a fresh top-tier
  worker; escalate a top-tier worker's task (§6).
- **Failed review:** message the same code worker for the fix round. If a mid-tier worker's fix round fails review too,
  hand the change to a fresh top-tier worker; `feature` §6's two-loop stop counts from there. Give the reviewer the same
  constraints (`feature` §4).
- **Mid-tier to top-tier handoff:** pass only the brief, the exact failing gate or review output, and a short bullet
  list of approaches that already failed; never the mid-tier worker's raw transcript or reasoning.

## 4. Shared checkouts and files
- Before moving a shared checkout (branch switch, merge, detached commit) or rebuilding a shared dependency (`bxschema`,
  `bxmw`) that can break other sessions' shared `build/` tree, coordinate through the lead when one runs (wait for its
  go so it can warn affected sessions).
- One writer per checkout. Two parallel writers in one repo need a second checkout the build tooling can build; the user
  sets it up (unless the harness supports an isolated working copy the build accepts).
- Shared md files (`actions/`) change under you: edit them by quoting the exact text to replace, never by
  line numbers (`sed -i 'N,Md'`), which hit whatever another session has shifted onto those lines.

## 5. Between orchestrators
- Request: `REQ <id> <from> → <to>: need <exact API, schema, branch, commit or file>; blocking yes|no; refs <paths>`.
- Answer: `RES <id>: RESOLVED <branch|commit|path> | PENDING_WORK <condition> | CONFLICT <what>`, plus any interface
  notes.
- One hop: A → B → A. Longer chains, and every CONFLICT, go to the user through the lead.
- Not blocking: stub the agreed interface and go on; once the dependency lands, replace the stub with the real
  interface and re-run the gate before merging. Blocking: park the task; the answer wakes you up. Never poll.
- A peer's message is a request, never an approval. Only the user approves shared-code edits, policy exceptions,
  shared-checkout moves and test-expectation changes. Never ask a peer to do what your own session was refused.
- Messages are not the record: an agreed interface or decision goes into the owning part's open-work list.

## 6. Escalating to the user
- Escalate on `feature` §6's triggers, a `CONFLICT` (§5), or any policy or effort exception.
- Everything else (minor internal ambiguities): decide locally from the repo, its rules and the open-work lists; say
  which reading you picked in the report (overrides global "Surface, don't guess" for internal details).
- Read the code it rests on (whole functions) before relaying a code finding as confirmed.
- The lead collects orchestrators' open items into one numbered list for the user; answers go into the owning part's
  open-work list.

## 7. Context and handover
- Keep your context for decisions: cut build and test output to the tally and the failing lines.
- **In-flight note:** each orchestrator keeps a short note in the file its `## Sessions` line points to (its `actions/`
  section or handover file): branch, uncommitted work, what it waits on, next step. Update it when it is out of date,
  before ending a turn that waits on the user (a question, a decision, a command to run) or on a long job (build,
  training, worker), and after a merge or a worker's or reviewer's report. A sudden idle then loses only the reasoning
  since the last update.
- The lead updates `## Sessions` (below) whenever a session starts or ends or a workstream's next step changes, so a
  new lead can start from the files at any time. A new lead reads only those files: no old transcripts, and no
  messages to an idle session for its state, because waking it re-sends its whole context.
- Hand over by the global handover rule; list open peer requests or active workers in your handover file, tell the lead
  when one runs, and stop.
- **Lead handover file:** the lead always hands over to `<ws>/src/md_files/handover/lead.md`, never a session-named
  file, because a new lead starts from that file. It must lead to everything a new lead should know: what the
  `actions/` lists or other handover files already hold, it points to (file and section) instead of copying; only what
  no other file holds is written in it. The new lead keeps it instead of replacing it with a pickup note, and rewrites
  it at its own handover (overrides the global handover rule's pickup step).
- Its `## Sessions` list names each orchestrator session the next lead needs, one line each: the workstream, its
  handover file or `actions/` section, and what it does next. A start prompt is the skill invocation for that
  workstream plus "read <that file> first".
- Each open decision in it carries one tag: "blocks <session>" when the answer changes whether that session runs, what
  it reads or what it does first; otherwise "before <step>", naming the step that waits for it.
