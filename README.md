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

## Upkeep

- Tests: `claude plugin test claude/mods/usage-guard`, and `python3 -m unittest discover -s <folder>` for `shared/hooks`,
  `shared/scripts`, `shared/skills/no-ai-slop/scripts` and `agy/personal-workflow/hooks`.
- After a new model, run `/doctor prompt-audit`. Add a rule only for a mistake that happened, and remove one that no
  longer changes what Claude does.
- `review_log.md` (local, not in git) holds one line per reviewed change and one per bug found after merge.
- `shared/skills/research/fields/` (local, not in git) holds the field guides that `research` reads, because they can contain
  unpublished results.
- `research` and `research-auto` start only when you type `/research` or `/research-auto`.
- The live links point into this checkout, so do work on this repo in a separate worktree.
