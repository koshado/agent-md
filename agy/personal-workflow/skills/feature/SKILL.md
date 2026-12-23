---
name: feature
description: >
  The change pipeline for any non-trivial code change (feature, fix, port,
  refactor). Use whenever you implement or change code beyond a typo, comment
  or formatting fix.
---

# Feature workflow

Work directly in one session from branch to merge; stop only for what needs the user (§6).

**When to spawn parallel subagents (deterministic rule):**
- **Default:** 1 warm session (no code workers) for any single sequential task.
- **Spawn 2–3 parallel subagents** (state the split in 1 line first) only when **all 4 hold**:
  1. **≥2 independent subtasks** (none waits on another's output, schema, or interface);
  2. **Disjoint files** and **no concurrent `bxbuild`** (parallel edits/Python tests are fine; serialize `bxbuild`);
  3. **Each subtask is non-trivial** (≥~50 changed lines or a multi-file investigation; below that, 1 warm session
     is faster);
  4. **At most 3 active subagents** (bounded Python/scripts: Claude `sonnet` / AGY `"Gemini Helium (High)"`; C++ or
     ambiguous logic: Claude `opus` / AGY `inherit`). You own the full gate, review triage, and merge.

**Cross-repo changes** (one change that must land in `bxschema` or `bxmw` and in the repos that use them), in order:
1. **Contract freeze:** agree the `.fbs` fields, topics or config keys, the repo order and the test invariants with the
   user; record them in the owning `actions/` files.
2. **Shared repos first:** edit `bxschema` / `bxmw`, run §3 and §4, merge back locally, don't push yet. Nothing
   downstream builds while `build/bxmw` moves.
3. **Downstream repos:** §1–§6 per repo, without the push; with subagents, one per repo, under the spawn rule above.
4. **Check them together:** one offline replay through the producer and its consumers (§5), or give the user the exact
   commands; update `actions/`.
5. **Push together:** once every repo is merged and step 4 passes, push them one after another, shared repos first. A
   shared repo pushed alone breaks the others' builds for the team.

## 1. Before editing
- Know the base branch and the acceptance criteria, each one observable. A port or refactor also has: behaviour
  unchanged, shown by a before/after replay (§5).
- Read `guides/CODING_RULES.md` (the sections the change touches).
- Other sessions may share the repo's checkout, and a branch switch moves it for all of them. If
  `git -C <repo> status` shows changes you didn't make, or another session works in that repo, coordinate first.
  Then `git -C <repo> switch -c <type>/<topic>`.

## 2. Edit and commit
- Commit each logical unit once its quick checks pass: the tests it touches, without a full build (zmq_ws:
  `bx_gate.py <pkg> --quick` builds only the test targets). A commit may span many files; several commits on one
  branch beat several small branches.
- The full build waits for §3, once per branch.

## 3. Gate (deterministic, once per branch)
1. When the branch is finished, `git -C <repo> fetch` and merge any new commits from the remote base into the branch,
   so the one gate and review cover them. Then build, then the change's tests and the existing tests (zmq_ws:
   `bx_gate.py <pkg>`). Fast tests only: no training, long evaluations or hardware.
2. Classify a failure before editing. CODE_BUG: fix the code, leave the tests. SPEC_CHANGE (an existing test's
   expectation must change): stop, the user decides. This holds when the request itself contradicts the test: leave
   the test as it is, try the new expectation in a throwaway copy, and name the test and the edit in the question.
   DESIGN_FLAW: stop, escalate. The same failure after 3 fixes is a DESIGN_FLAW.
3. The checks are read-only: never edit, loosen, skip or delete an existing test, its registration in the build, or
   a doc's "What can break" section without the user's OK.
4. A test that passes on re-run is flaky, not green. No retries, sleeps or skips: find the cause (clock, ordering,
   shared state) or report it with the evidence. The user decides on deleting it.
5. Tests that can't run here (a missing package, no build) are not green. Search them for the names the change
   touches, directly or through a caller. None: they don't block the merge; name them in the report. Any: leave the
   branch unmerged and give the user the command that runs them.
6. Run the full gate yourself; if an opt-in worker implemented the change, its quick-check "all green" is not
   evidence.
7. Run `python3 <agent-md>/agy/personal-workflow/scripts/review_prep.py <repo> [--base <base>] [--gate "<cmd>"] [--py-target 3.11]`.
   It runs the fast gate with compact output, enforces deterministic static checks (branch commit format, Python syntax
   and 3.8 compat, conflict markers, debug leftovers, test skip/sleep additions, AI-slop words in docs), checks
   `EXISTING_TESTS_MODIFIED` and `"What can break"` edits, and computes `REVIEW_TIER: SKIP | SELF | DIFF_REVIEWER`
   (plus `REVIEW_EFFORT: medium | high` when `DIFF_REVIEWER` triggers). Fix every `STATIC_CHECKS` error before review or merge.
8. Don't re-run a passing check unless the code it covers changed. No benchmarks or old/new comparisons beyond §5
   unless the user asks. For a hard-to-reproduce bug or a risky migration, check as much as needed.

## 4. Review
- Follow `REVIEW_TIER` from `review_prep.py` (never downgrade it; you may escalate `SELF` → `DIFF_REVIEWER` when you
  suspect subtle logic, math or cross-repo risk the script can't see):
  - `SKIP` (docs/comments/formatting only, no hazard edits, no rule or skill text): quick self-check.
  - `SELF` (bounded change with passing gate + static checks, no high-risk files/primitives/modified tests/hazard
    edits; also rule, skill and agent-prompt text): read the full diff against the acceptance criteria, constraints
    and edge cases yourself; skip `diff-reviewer`.
  - `DIFF_REVIEWER` (triggered objectively by modified existing tests, `"What can break"` edits, schemas/build/hooks/
    config contracts, concurrency/subprocess/parser primitives, >150 C/C++ lines or >4 C/C++ files, >250 code lines
    or >6 code files, >25 untested C/C++ lines, or >50 untested non-C++ code lines): once the code is final, run
    `review_prep.py` without `--gate` for the tier, effort and flags, then start the gate and `diff-reviewer` together
    (it only reads; if the gate fails and the code changes, review again). Match `REVIEW_EFFORT`: `medium` runs Claude
    `effort: "medium"` / AGY `"Gemini Helium (High)"`; `high` runs Claude `effort: "high"` / AGY `pro`
    (`Neon (High)`). Give it only: the acceptance criteria, the constraints the change must keep (interfaces, schemas,
    patterns) when the plan set any, approved SPEC_CHANGE notes, `EXISTING_TESTS_MODIFIED`, the repo and base,
    `git -C <repo> diff <merge-base>` (committed and uncommitted work; inline when ≤400 lines, else a file path),
    the untracked files from `git -C <repo> status --porcelain --untracked-files=all`,
    the path(s) to the READMEs of touched packages (for their `"What can break"` sections), and rules from your memory
    the code must follow. Never your opinion of the code.
    No tool to start `diff-reviewer`: read the diff yourself, leave the branch unmerged, and say the review is open.
- Triage; don't re-review the diff:
  - BLOCKER or MAJOR: read the cited code (whole functions) and check the scenario holds. It holds: fix. It doesn't:
    drop it, with one line why.
  - PRE_EXISTING or out of scope: report, don't fix. MINOR: optional.
- Fix round: fix the whole class the finding names, not just its line; commit; gate again. Self-verify instead of
  calling `diff-reviewer` when every round-1 BLOCKER/MAJOR was solely a missing test or doc/comment fix and no product
  logic changed. Otherwise **resume the same round-1 `diff-reviewer`** (via `SendMessage` / `send_message`) with only
  the fix diff and the previous findings so its cache stays warm; spawn a fresh reviewer only when the fixes exceed
  about 100 code lines or change design. Claude: load `SendMessage` with ToolSearch `select:SendMessage` and address
  the reviewer by the agent ID its spawn returned.
- An APPROVE covers the diff it saw. If code, tests, config or `"What can break"` changes afterwards, review per
  `REVIEW_TIER` again (pure doc/comment/formatting fixes after APPROVE need only self-check).
- After `DIFF_REVIEWER` triage, append one line per reviewer run to `<agent-md>/review_log.md`:
  `date | repo | kind (logic, config, interface, build, test, script) | files/lines | verdict | findings that held`.
  Use it to tune `review_prep.py`'s `REVIEW_TIER` triggers; if a `SELF` change later ships a bug caught by the user,
  add its class to `review_prep.py`'s deterministic checks or triggers.
- Re-test only if the review changed code. A scorecard (A+ to F for the touched code on design, performance,
  readability, debuggability and the tokens a typical change there costs; one line each) only when the user asks or
  the change is major.

## 5. What the gate can't see
- Offline replays you can measure (headless, recorded input, a numeric pass/fail such as an output diff against a
  saved baseline): run them yourself, like slow tests. Anything that needs judgement to read (qualitative output,
  scores against ground truth from draft models or unfinished tools), and hardware, vehicles, training or long GPU
  runs, is the user's: give the exact commands, what to look at, and what a pass looks like. The user's judgement
  wins.
- Port or refactor: replay old and new on the same recordings and diff the outputs; every difference is a bug or an
  approved, listed change.
- Operational budgets (changes to live-rate paths, payload format/size/density, publish rate, or defaults): unit tests
  check correctness, not budgets. Where an offline replay exists, compare before vs. after on the relevant budget
  (CPU/time per item, memory, message/disk size, queue/drop rate) for the main downstream consumer(s) and flag large
  jumps; for hardware or real-time budgets you cannot measure locally, include a concise target-machine check in the
  user's commands.
- Deploy targets: name any risk for the oldest target and give the commands that check it there.
- Never call a change verified beyond the checks that ran.

## 6. Merge back and push, or stop for the user
- Merge back once the gate is green, the review approves (or §4 triage dropped every BLOCKER and MAJOR, reasons
  reported) and nothing waits on the user. If the local base moved, merge it into the branch; gate again only if the
  merged-in changes touch what the change builds or tests. Then
  `git -C <repo> switch <base>`, `git -C <repo> merge --no-ff <type>/<topic>` and
  `git -C <repo> branch -d <type>/<topic>`.
- Push: `git -C <repo> fetch`, then `git -C <repo> rev-list --count <base>..origin/<base>`. Zero:
  `git -C <repo> push origin <base>`. Otherwise merge `origin/<base>` into the base, gate again, review the merge
  (conflict resolutions and how the incoming changes meet ours, not the whole branch again), then push. If that gate
  or review fails, fix it on a new branch from the base, or stop for the user. Don't push when the user said not to.
  Push only base branches after merge-back, or a new dev branch when the user asks for one; never a feature branch.
- Conflicts: resolve them when the code, commits and docs make both sides' intent clear; otherwise
  `git merge --abort` and bring it to the user. Never force-push, force-delete a branch or rewrite history.
- Stop, leave the branch unmerged and say what waits when the change needs the user: a decision the code, docs and
  open-work lists don't settle; a check only they can judge; a SPEC_CHANGE or DESIGN_FLAW; or a second
  CHANGES_REQUIRED or an ESCALATE_ARCHITECTURE with a finding that still holds after you check it in the code.

## 7. Report
- What changed; the commits and whether they're merged; the gate tally; the review verdict and each finding's fate
  (fixed, reviewer wrong, intentional, not worth it); the checks that ran and those left to the user; what these
  checks would not catch; how to revert (the merge commit, plus any deployed artifact to roll back); whether the base
  was pushed (or why not).
- When a finding class shows up a second time, or a user check catches what the gate and review missed: say what the
  model didn't have in front of it, and propose where to fix it at the source (a rule in `guides/CODING_RULES.md`, the
  README's "What can break" section, a GEMINI.md / CLAUDE.md line, a `review_prep.py` check). The user decides.
