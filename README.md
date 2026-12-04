# agent-md

Rules, skills and agents for Claude Code and Antigravity (AGY). The files live here; each harness reads them through a
symlink at the path it expects.

| File | Linked from |
|---|---|
| `CLAUDE.md` | `~/.claude/CLAUDE.md`; `~/.gemini/GEMINI.md` links to that |
| `shared/skills/feature`, `shared/skills/no-ai-slop` | `~/.claude/skills/<name>` and `agy/personal-workflow/skills/<name>` |
| `claude/skills/orchestrator`, `claude/skills/socratic-tutor` | `~/.claude/skills/<name>` |
| `claude/agents/*.md` | `~/.claude/agents/<name>.md` |
| `agy/personal-workflow/` (AGY plugin: orchestrator skill, agents) | `~/.gemini/config/plugins/personal-workflow` |
| `agy/rules/` | `~/.gemini/config/rules` |
| `workspaces/zmq_ws/AGENTS.md` | `/mnt/hdd/zmq_ws/src/AGENTS.md` |
| `workspaces/ros_ws/AGENTS.md` | `/mnt/hdd/neo_ws/src/AGENTS.md` |

Each workspace also has a one-line `CLAUDE.md` next to its `AGENTS.md` that imports it, because Claude Code reads
`CLAUDE.md` and AGY reads `AGENTS.md`.

The orchestrator skill and the agents are kept as two copies, one per harness: their model names, tool names and
messaging differ.
