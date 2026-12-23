---
name: feature
description: >
  How a code change goes from request to merged (feature, fix, port, refactor).
  Use whenever you implement or change code beyond a typo, comment or
  formatting fix.
---

# Feature workflow

One session does the whole change. Stop only for what needs the user.

**Tiny fix:** about 100 changed lines of code or fewer (tests and docs don't count), no interface, schema, default,
threading, vehicle motion or existing test touched, and no code that runs on a vehicle (install scripts included; if
unsure, it does). Do the `git status` check and branch as in section 1, fix, run the tests that cover it, commit, merge
back as in section 5, and report in two or three lines. Skip the other sections.

**Docs, comments and guides** on their own never get `diff-reviewer`, wherever they are. Check them yourself.

## 1. Start
- Write down what counts as done, each point observable. For a bug, reproduce it first, with a test that fails before
  the fix if this PC can run one. For a port or refactor, record the old output so you can compare it.
- `git -C <repo> status` first. If the checkout holds changes you didn't make, or another session works in that repo,
  use a worktree; otherwise `git -C <repo> switch -c <type>/<topic>`.
- Worktree: `git -C <repo> worktree add -b <type>/<topic> <ws>/worktrees/<topic>/src/<repo> <base>`. Work there and add
  `--worktree <ws>/worktrees/<topic>` to every `bx_gate.py` call below; without it the gate checks the main checkout.
  Change `bxmw` and `bxschema` only in the main checkout, because every package builds against that copy.

## 2. Change
- Commit each logical unit once its own tests pass (zmq_ws: `bx_gate.py <pkg> --quick`).
- Existing tests are read-only: never edit, loosen, skip or delete one without the user's OK, even when the request
  contradicts it. Stop, name the test and show the edit it would need.
- Training code: do a short trial on a small sample before handing over or starting a full run. The data loads, the
  loss falls, a checkpoint saves and loads back. Write to a new output folder.

## 3. Check once, when finished
- Merge new commits from the remote base into the branch. Then build and run all fast tests (zmq_ws:
  `bx_gate.py <pkg>`). Don't repeat a passing check unless its code changed.
- A test that passes only on a re-run, or can't run here, is not a pass. Name it in the report. If it covers what you
  changed, leave the branch unmerged and give the user the command.
- Port, refactor, or a change to a live rate or message size: compare old and new on the same recording.
- A build on this PC doesn't show that code builds on a vehicle. Until a repo has a vehicle build check, list it under
  "Not checked" with the oldest target's versions from `PACKAGES.md`.

## 4. Review once
- Commit, then start `diff-reviewer`. Use `effort: "high"` for C++, interfaces, threading, vehicle motion or modified
  tests, otherwise `"medium"`. Give it what counts as done, the interfaces that must not change, the repo and base, and
  `git -C <repo> diff <merge-base>` (a file path when over 400 lines). Don't give it your opinion of the code.
- Check each BLOCKER and MAJOR in the code. Fix those that hold, everywhere the same mistake appears, and run the checks
  again. Drop the others with one line why. If the fix changed product logic, send the same reviewer the fix diff with
  `SendMessage`; don't start a third round.
- Add one line to `<agent-md>/review_log.md`: `date | repo | tiny, normal or cross-repo | lines | findings that held`.
  Tiny fixes need no line. When a bug turns up after merge, add `date | repo | escaped: <bug> | <what missed it>`.

## 5. Merge back
- In the main checkout: `git -C <repo> switch <base>`, `merge --no-ff <type>/<topic>`, `branch -d <type>/<topic>`.
- From a worktree, don't switch the main checkout's branch:
  - Main checkout on another branch: inside the worktree, `switch <base>`, merge and `branch -d`; then `worktree remove`.
  - Main checkout on the base and clean: merge there, `worktree remove`, then `branch -d`.
  - Main checkout on the base with changes that aren't yours: leave the branch unmerged and say so.
- Check again only if the base moved in code this change builds or tests.
- Resolve a conflict when both sides' intent is clear; otherwise `git merge --abort` and ask.
- Leave the branch unmerged when it needs the user: a decision, a check only they can judge, an existing test that would
  have to change, or a second review that still finds a serious bug.
- Push once the checks pass, the review is done and nothing waits on the user: fetch, merge the remote base if it moved
  and check again, then `git -C <repo> push origin <base>`. Don't push work the user said to keep local.
- Delete what the task left behind: trial runs, scratch copies, and the `<ws>/worktrees/<topic>` folder once every
  worktree in it is merged and removed.

## Across repos
1. Before editing, write the interface change, the repos in order (provider first) and the merge order in `actions/`.
2. Change the provider first and keep the old interface working until every user of it has moved. If it can't stay, ask
   before breaking it.
3. Build and test each repo that uses it. Packages compile against the main `bxmw` build, so nothing else builds while
   that changes.
4. Run the changed producer's build and its consumers' builds together on one offline replay, or give the user the
   commands. Compiling alone doesn't show that they agree on topics, names or values.
5. Review all the diffs together, looking for places where the repos disagree. Merge and push in the written order.
