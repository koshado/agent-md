# agent-md

Rules, skills and agents for Claude Code and Antigravity (AGY). The files live here; each harness reads them through a
symlink at the path it expects.

| File | Linked from |
|---|---|
| `CLAUDE.md` | `~/.claude/CLAUDE.md` and `~/.gemini/GEMINI.md` |
| `shared/skills/feature`, `shared/skills/no-ai-slop` | `~/.claude/skills/<name>` and `agy/personal-workflow/skills/<name>` |
| `shared/skills/sherlock`, `shared/skills/socratic-tutor`, `shared/skills/web-handover` | `~/.claude/skills/<name>` and `~/.gemini/config/skills/<name>` |
| `shared/hooks/handover_guard.py` | `~/.claude/hooks/handover_guard.py` and `agy/personal-workflow/hooks/handover_guard.py` |
| `shared/hooks/command_guard.py` | `~/.claude/hooks/command_guard.py` and `agy/personal-workflow/hooks/command_guard.py` |
| `shared/hooks/commit_rules.py` | commit message rules (`CLAUDE.md` rule 13), read by `command_guard.py` and `review_prep.py` |
| `shared/scripts/review_prep.py` | deterministic gate, static checks and objective `REVIEW_TIER` (`feature` §3.7 / §4) |
| `shared/scripts/bx_gate.py` | `zmq_ws` gate: `--quick` per commit (test targets and tests), full once per branch (`bxbuild`, tests, `review_prep`) |
| `claude/agents/*.md` | `~/.claude/agents/<name>.md` |
| `agy/personal-workflow/` (AGY plugin: agents, `hooks.json`) | `~/.gemini/config/plugins/personal-workflow` |
| `agy/rules/` | `~/.gemini/config/rules` |
| `workspaces/zmq_ws/AGENTS.md` | `<zmq_ws>/src/AGENTS.md` |
| `workspaces/ros_ws/AGENTS.md` | `<ros_ws>/src/AGENTS.md` |

`guides/` holds `CODING_RULES.md` (the concise agent-facing coding rules and recurring mistakes that `CLAUDE.md` rule 9
names) plus `ENGINEERING_GUIDE_CPP.md` and `ENGINEERING_GUIDE_PYTHON.md` (longer human reference guides, not required
reading per edit). Nothing links to them; agents read `CODING_RULES.md` here.

Each workspace also has a one-line `CLAUDE.md` next to its `AGENTS.md` that imports it, because Claude Code reads
`CLAUDE.md` and AGY reads `AGENTS.md`.

Claude Code setup: leave `CLAUDE_CODE_EFFORT_LEVEL` and `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` unset or empty: the first
overrides every agent's effort, the second makes `CLAUDE_CODE_SUBAGENT_MODEL` override every agent's model. Wire
`~/.claude/settings.json` `UserPromptSubmit` and `Stop` hooks to
`[ -f "$HOME/.claude/hooks/handover_guard.py" ] && python3 "$HOME/.claude/hooks/handover_guard.py" || echo '{}'` (AGY
wires it via `agy/personal-workflow/hooks.json`). Wire a `PreToolUse` hook with matcher `Bash` to
`[ -f "$HOME/.claude/hooks/command_guard.py" ] && python3 "$HOME/.claude/hooks/command_guard.py" || echo '{}'`.

`command_guard.py` checks each command segment, also inside `bash/sh/zsh -c`, `( )`, `$( )`, backquotes, loops,
`find -exec`, `xargs` and `eval`. It skips heredoc text unless a shell reads it (`bash`, `ssh`, a shell in a container).
It does not see backquotes inside double quotes, a command string given to `ssh`, a command after `xargs --max-args 1`,
a heredoc inside parentheses that a shell outside them reads (`bash <(cat <<EOF …)`), an option with a redirection glued
to it (`--hard>/dev/null`), `find -delete` or files deleted by a script; CLAUDE.md rule 1 still covers those. It allows
`git push <remote> <branch>` for base and dev branches written out by name, but can't see a force-push mapping already
stored in a repo's git config.

`archive/` holds retired skills kept for reference (the multi-session `orchestrator` + `lead` protocol and the later `orchestrator` checklist). `feature` covers single-repo, parallel and cross-repo work. The agents (`diff-reviewer`, `Explore`) are kept as two copies, one per harness, so each subagent prompt stands on its own.
