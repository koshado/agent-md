---
name: orchestrator
description: >
  Opt-in parallel or cross-repo workflow (e.g. bxschema -> downstream repos,
  or explicit /swarm). Do not use for single-repo work; edit directly via the
  feature skill instead.
---

# Parallel / cross-repo workflow (opt-in)

Use only when a task spans dependent repos (`bxschema` / `bxmw` -> downstream) or splits into genuinely independent
parallel streams. Single-repo changes follow `feature` (1 warm session by default, or its parallel-spawn rule for
independent disjoint subtasks).

## Cross-repo order (`bxschema` / `bxmw` -> downstream)
1. **Contract freeze:** agree `.fbs` / topic / config keys, order, and `TESTS` invariants with the user; record them
   in the owning `actions/` files.
2. **Shared dependency first:** edit directly, run full gate (`build/bxmw`) + `diff-reviewer` (matching
   `REVIEW_EFFORT`) if required, merge locally. No downstream build while `build/bxmw` moves.
3. **Downstream repos:** at most **2 active workers** at once (`"Gemini Helium (High)"` for bounded Python/scripts,
   `inherit` for C++/core), one per repo under `src/`. Each worker implements and runs quick checks; you own the full
   gate, review triage, and merge (`feature` §3–§6).
4. **Cross-repo check:** run offline replay or give the user exact verification commands; update `actions/`.

## Worker & `/swarm` rules
- One writer per checkout. Keep `workspace: "inherit"` when the build expects `src/` and `build/`.
- Only use `/swarm` when the user invokes `/swarm`: Coordinator (`Neon (Medium)`) spawns leaf workers directly, max
  2 active, board posts <100 words, land commits before `kill`, never `Carbon`.
- Pass a compact brief (no session history, point to `path:line`):

```text
GOAL: <1-2 lines>
START AT: <path:line or symbols>
SCOPE: <allowed files/modules; outside this, stop and report>
CONSTRAINTS: <interfaces, schemas, patterns, touched memory rules>
ACCEPTANCE: <observable checks>
TESTS: <required cases, edge cases, invariants>
CHECKS: <exact quick check commands>
RULES: commit per logical unit after quick checks pass; never weaken existing tests; stop after 3 failed runs without shrinking failures; report only status, commits, the exact test summary line, failures and open questions.
```
