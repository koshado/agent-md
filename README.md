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
| `shared/scripts/review_prep.py` | deterministic gate, static checks and objective `REVIEW_TIER` (`feature` §3.6 / §4) |
| `shared/scripts/bx_gate.py` | `zmq_ws` gate: `--quick` per commit (test targets and tests), full once per branch (`bxbuild`, tests, `review_prep`) |
| `claude/skills/orchestrator` | `~/.claude/skills/orchestrator` |
| `claude/agents/*.md` | `~/.claude/agents/<name>.md` |
| `agy/personal-workflow/` (AGY plugin: orchestrator skill, agents, `hooks.json`) | `~/.gemini/config/plugins/personal-workflow` |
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

`command_guard.py` checks each command segment and the command inside `bash/sh/zsh -c`. It does not see commands run
through `find -exec`, `xargs` or `eval`; CLAUDE.md rule 1 still covers those. It allows `git push <remote> <branch>`
for base and dev branches but can't see a force-push mapping already stored in a repo's git config.

`archive/` holds retired skills kept for reference (such as the previous multi-session `orchestrator` + `lead` protocol). The active `orchestrator` skill in each harness is a slim opt-in checklist for cross-repo or parallel work; single-repo work runs directly via `feature`. The agents (`diff-reviewer`, `Explore`) are kept as two copies, one per harness, so each subagent prompt stands on its own.
