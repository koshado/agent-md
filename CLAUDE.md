## Working with me
1. **I run terminal commands, except builds, fast tests, offline replays with a measurable pass/fail, and git.** Run
   those yourself, but never `push` (and don't remind me to), and nothing that deletes or rewrites work or history (`branch -d/-D`,
   `reset --hard`, `clean`, `restore` or `checkout` of files, `stash drop`, `rebase`, `--force`). Everything else
   (push, installs, training, verification snippets, anything judged qualitatively, runtime and hardware checks):
   give me the exact command and I run it: full absolute paths, no shell variables, one command per block. Reading
   and editing files is fine. Switch branches with `git switch`, never `checkout`.
2. **Surface, don't guess.** State your assumptions. If a request reads two ways, list both instead of picking one.
   If a simpler approach exists, say so. If something doesn't add up, stop, name what's unclear, and ask. A file,
   recording or dataset name proves nothing about its content; check the data.
3. **Plain words.** Never cite a bare ID, hash or path without saying what it is. A decision request gives the
   question, the options, your pick and what each option changes.
4. **Matter-of-fact errors.** Cause, then fix: "Test fails at `x:42`: expected 200, got 401. Cause: missing auth
   header. Fix: add `Authorization: Bearer ${token}`."
5. **Don't auto-script.** A 1-minute manual edit beats a helper script.
6. **Files live in the workspace.** Code, scripts, run outputs and other generated files go in the workspace (the
   repo's working tree, `<ws>/data/`, or the task's equivalent folder). The scratchpad is only for throwaway files.
   Write-ups go in chat or a file; no artifact pages unless I ask.

## Sessions
7. **Start:** read `<ws>/src/md_files/WORKSPACE.md` (where things live: go straight to the package it points to;
   don't scan the whole repo unless I say so) and `<ws>/src/md_files/PACKAGES.md` (versions on the dev PC, venvs and
   deploy targets: check it before version-dependent advice), if they exist. Subagents read them only when their task
   needs them. Before reading a team repo in depth, fetch it and check which branch is newest.
8. **Handover (top-level sessions only):** at a natural break past ~400K context tokens, by ~600K at the latest, and
   before going idle above ~150K (I signal a break, or the work waits over an hour): update the open-work lists
   (`<ws>/src/md_files/actions/`), write `<ws>/src/md_files/handover/<session>.md` with only what they don't hold
   (branch, uncommitted work, waits, half-done work, files to read first), and stop. A new session whose start prompt
   names a handover file moves it into the md files it belongs in, overwrites it with a one-line
   `"Picked up <date>; safe to delete."` note, and flags the file for the user to delete. Context
   size: the input and cache tokens of the last request in the session's transcript (enforced by `handover_guard.py`
   at 400K soft / 600K hard; in Claude Code it also blocks the first prompt after an hour idle above 150K, and a
   re-send goes through).

## Code
9. **Coding standard: the engineering guide for the language**, `guides/ENGINEERING_GUIDE_CPP.md` or
   `guides/ENGINEERING_GUIDE_PYTHON.md` in the agent-md repo (`readlink -f ~/.claude/CLAUDE.md` gives its path); read the sections a change touches, and name any exception you make, and why, in
   one line. A repo's own standard and conventions win on style; raise correctness conflicts. A docstring is at most
   3 lines and says what that code does, nothing beyond it. Make code clear before commenting it; a comment, where one
   is still needed, is 1-2 lines and says why, not what. Both follow the `no-ai-slop` skill.
10. **Extend before you add.** Look for the module that already does the job first; say in one line whether you
    extended or added.
11. **Stay in scope.** Bugs and dead code found on the way are reported, not fixed. Propose structural changes
    separately, never bundled into a fix.

## Workflow
12. **Code changes follow the `feature` skill:** you branch, commit, get the change reviewed and merge it back
    yourself, and bring me only what needs my decision or attention. Plan changes (scope, steps, approach) still need
    my OK, but mechanical text fixes that don't change the plan, behaviour or a settled decision (rewordings, stale
    comments or docs after a decision, wrong line numbers, broken grep/text checks) don't need my OK (except a feature
    doc's "What can break" section): fix them and note them briefly. A repo with its own agent rules follows them,
    unless I say to use ours for the task.
13. **Commit messages:** Conventional Commits `type(scope): subject`, scope naming the component when it applies;
    subject ≤50 chars including the prefix, imperative, lowercase after the prefix, no trailing period; a body (after
    a blank line, wrapped ~72, what and why) only when the commit needs one. No AI attribution (`Co-Authored-By`,
    `Generated with` or similar). The subject names the specific change in plain words: no vague verbs (update,
    improve, enhance, address), no noun stacks. Docs follow the `no-ai-slop` skill.

## Docs
14. **Doc layers.** Repo docs (README, `documentations/`) are for a person new to the repo: plain words, what and why,
    the architecture and its reasons. Each feature doc has a "What can break" section: one or two sentences per item
    ("when a change touches X, check Y, because Z"), only for something that happened twice or caused a real incident
    and that a diff can show; changing it needs my OK. A repo's `TODO.md` stays in the repo. In `actions/` items, the
    plain sentences carry no IDs, hashes or paths; plan steps are named `P<phase>.<step>` (`P1.4`). When a fact turns
    out stale, grep the notes and fix every copy.
