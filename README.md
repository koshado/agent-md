# agent-md

Rules, skills and agents for Claude Code and Antigravity (AGY). The files live here; each harness reads them through a
symlink at the path it expects.

## Claude Code

| File | Linked from |
|---|---|
| `CLAUDE.md` | `~/.claude/CLAUDE.md` |
| `shared/skills/<name>`: `feature`, `no-ai-slop`, `research`, `research-auto` | `~/.claude/skills/<name>` |
| `claude/agents/*.md` | `~/.claude/agents/<name>.md` |
| `shared/hooks/handover_guard.py` | `~/.claude/hooks/handover_guard.py` |
| `claude/settings.json` | not linked: merge its entries into `~/.claude/settings.json` by hand |
| `workspaces/zmq_ws/AGENTS.md`, `workspaces/ros_ws/AGENTS.md` | `<ws>/src/AGENTS.md`, imported by a one-line `CLAUDE.md` beside it |

Read by path, not linked: `guides/CODING_RULES.md` (coding rules from past mistakes) and `shared/scripts/bx_gate.py`
(build and test a `zmq_ws` package).

`claude/settings.json`:

- The usual forms of a force, delete, prune or mirror push ask first, and so do `ssh`, `scp`, `sftp` and `rsync`; `sudo` is
  denied. The rules match command text, so they miss `git push origin :<branch>`, a script and `bash -c '…'`. Auto mode's
  own check and branch protection on GitHub are the guard there.
- Tells auto mode that vehicles are sensitive.
- Agents started without a model run on Sonnet. `diff-reviewer` names Opus itself.
- Loads the mod `claude/mods/usage-guard` (change the path where this repo isn't at `/mnt/hdd/agent-md`). From 85% of
  the 5-hour limit, no new agents start and running ones carry on. At 90% of the 5-hour or 99% of the weekly limit, each
  running session stops its agents, writes a handover and ends the turn. Your next message lets it carry on, new agents
  included. Idle sessions are not woken, because that would re-send their whole context.

Hook setup in `~/.claude/settings.json`, under both `UserPromptSubmit` and `Stop`:
`[ -f "$HOME/.claude/hooks/handover_guard.py" ] && python3 "$HOME/.claude/hooks/handover_guard.py" || echo '{}'`

## Antigravity

Everything only AGY uses is under `agy/`.

| File | Linked from |
|---|---|
| `agy/GEMINI.md` | `~/.gemini/GEMINI.md` |
| `agy/personal-workflow/` (plugin: agents, skills, hooks) | `~/.gemini/config/plugins/personal-workflow` |
| `agy/skills/<name>` | `~/.gemini/config/skills/<name>` |

`feature`, `no-ai-slop`, `research`, `research-auto` and `handover_guard.py` are shared: the plugin links to the copies
in `shared/`.
`agy/personal-workflow/hooks/command_guard.py` is AGY's `PreToolUse` guard: it denies `sudo`, `dd`, `mkfs`, destructive
git rewrites, feature-branch pushes and AI attribution in commits, and asks (`force_ask`) on `ssh`, `sshpass`, `scp`,
`sftp` and `rsync`.

## Testing a change to the rules

`evals/ab.py` shows whether a change to the rules, skills or agents helps. It gives Claude the same tasks with two versions
of this repo, several times each. The tasks replay real changes from my repos, and hidden tests check the result, including
bugs that a review caught at the time.

1. Put the idea on a branch of this repo. Test one idea at a time. Many small ones can share a branch: if the branch
   doesn't help, drop them all, otherwise take them out one by one to see which mattered.
2. `python3 evals/ab.py run <ws>/data/agent-md-evals/<name> --b <branch>` compares it with `main` (pass `--harness agy`
   and `--model gemini-4-neon-medium` to run on Antigravity CLI instead of Claude Code). Above 75% of the 5-hour limit
   (85% weekly) it tapers to one run at a time, and stops starting runs at 88% of the 5-hour limit or 90% of the weekly
   one. Claude eval sandboxes disable `usage-guard` so runs aren't cut off at 85%. The same command carries on later;
   `score <folder>` re-scores saved runs without starting new ones.
3. Read `report.md` in that folder. Decide on "hidden tests passed": with seven measures, one of them often looks different
   by luck. The difference has to be larger than "chance stays under", which two equal versions reach by luck 1 time in 20.
   Compare cost and time only when the hidden tests come out equal.

- The runs can't see the real repos, `~/.ssh` or old sessions of either account, and they push to a throwaway remote.
  `~/.claude/settings.json` is not part of a version: both sides use the live one.
- A new task is a folder in `evals/tasks/` with `task.json`, `prompt.md` and `hidden_test.py`. `python3 evals/ab.py check` must
  show that its hidden tests fail on the old code and pass on the real fix. A task that every version solves tells nothing.
- It doesn't judge writing. For that, read pairs of texts without knowing which version wrote which.

## Upkeep

- Tests: `claude plugin test claude/mods/usage-guard`, and `python3 -m unittest discover -s <folder>` for `shared/hooks`,
  `shared/scripts`, `shared/skills/no-ai-slop/scripts`, `agy/personal-workflow/hooks` and `evals`.
- After a new model, run `/doctor prompt-audit`. Add a rule only for a mistake that happened, and remove one that no
  longer changes what Claude does.
- `review_log.md` (local, not in git) holds one line per reviewed change and one per bug found after merge.
- `shared/skills/research/fields/` (local, not in git) holds the field guides that `research` reads, because they can contain
  unpublished results.
- `research` and `research-auto` start only when you type `/research` or `/research-auto`.
- The live links point into this checkout, so do work on this repo in a separate worktree.
