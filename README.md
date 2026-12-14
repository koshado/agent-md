<!-- pending claude review: document command_guard.py, review_prep.py and removal of agy/rules/destructive-commands.md -->
# agent-md

Rules, skills and agents for Claude Code and Antigravity (AGY). The files live here; each harness reads them through a
symlink at the path it expects.

| File | Linked from |
|---|---|
| `CLAUDE.md` | `~/.claude/CLAUDE.md` and `~/.gemini/GEMINI.md` |
| `shared/skills/feature`, `shared/skills/no-ai-slop` | `~/.claude/skills/<name>` and `agy/personal-workflow/skills/<name>` |
| `shared/skills/orchestrator/CORE.md` | `claude/skills/orchestrator/CORE.md` and `agy/personal-workflow/skills/orchestrator/CORE.md` |
| `shared/skills/socratic-tutor` | `~/.claude/skills/socratic-tutor` and `~/.gemini/config/skills/socratic-tutor` |
| `shared/hooks/handover_guard.py` | `~/.claude/hooks/handover_guard.py` and `agy/personal-workflow/hooks/handover_guard.py` |
| `shared/hooks/command_guard.py` | `~/.claude/hooks/command_guard.py` (pending Claude review) and `agy/personal-workflow/hooks/command_guard.py` |
| `shared/scripts/review_prep.py` | run directly by `feature` §3.6 / §4 |
| `claude/skills/orchestrator` | `~/.claude/skills/orchestrator` |
| `claude/agents/*.md` | `~/.claude/agents/<name>.md` |
| `agy/personal-workflow/` (AGY plugin: orchestrator skill, agents, `hooks.json`) | `~/.gemini/config/plugins/personal-workflow` |
| `agy/rules/` | `~/.gemini/config/rules` |
| `workspaces/zmq_ws/AGENTS.md` | `<zmq_ws>/src/AGENTS.md` |
| `workspaces/ros_ws/AGENTS.md` | `<ros_ws>/src/AGENTS.md` |

`guides/` holds the C++ and Python engineering guides that `CLAUDE.md` rule 9 names as the coding standard. Nothing
links to them; agents read them here.

Each workspace also has a one-line `CLAUDE.md` next to its `AGENTS.md` that imports it, because Claude Code reads
`CLAUDE.md` and AGY reads `AGENTS.md`.

Claude Code setup: leave `CLAUDE_CODE_EFFORT_LEVEL` and `CLAUDE_CODE_SUBAGENT_MODEL` unset or empty; a set value
overrides every agent's effort or model. Wire `~/.claude/settings.json` `UserPromptSubmit` and `Stop` hooks to
`[ -f "$HOME/.claude/hooks/handover_guard.py" ] && python3 "$HOME/.claude/hooks/handover_guard.py" || echo '{}'` (AGY
wires it via `agy/personal-workflow/hooks.json`).

The orchestrator skill shares its workflow rules in `shared/skills/orchestrator/CORE.md`; each harness keeps a thin
`SKILL.md` wrapper for its own frontmatter, models, tools and messaging. The agents (`diff-reviewer`, `Explore`) are
kept as two copies, one per harness, so each subagent prompt stands on its own.
