---
name: orchestrator
description: >
  Run this session as an orchestrator (one workstream, its own subagent workers,
  peer orchestrators reached by SendMessage; each change follows the feature
  skill) or as the lead, the one session the user talks to.
  User-invoked: /orchestrator <workstream> or /orchestrator lead.
argument-hint: "<workstream> | lead"
disable-model-invocation: true
---

# Orchestrator

First, read `CORE.md` in this skill's directory. It holds the roles, delegation criteria, brief templates, escalation
ladder, peer protocol and escalation rules.

## Claude Code harness map
| `CORE.md` term | Claude Code equivalent |
|---|---|
| `global rules` | `CLAUDE.md` |
| `lead` / `orchestrator` | Top-level session, Opus 5.5 high (session settings); `lead` if user passed `lead`, else named workstream |
| `command-tier` | `Agent` with `model: "haiku"` (Haiku 5.5) |
| `mid-tier` | `Agent` with `model: "sonnet"`, `effort: "high"` (Sonnet 5.5 high); must be a fresh agent (forks inherit the parent's model and ignore `model: "sonnet"`) |
| `top-tier` | `Agent` with inherited model (Opus 5.5 high) |
| `searcher` | `Explore` subagent (model/effort set in `~/.claude/agents/Explore.md`) |
| `reviewer` | `diff-reviewer` subagent (default set in `~/.claude/agents/diff-reviewer.md`; escalated: `effort: "xhigh"`) |
| `message peer` / `continue worker` | `SendMessage` (peer session name from `ListAgents`; a name can lag `/rename`) |

## Harness notes
- Orchestrators run as top-level sessions, not as subagents of the lead: a subagent doesn't load auto-memory, can't ask
  the user anything, and the user can't step into it. A new workstream gets a start prompt from the lead for the user to
  paste into a new session; a new lead announces its name to every orchestrator.
- Run every peer session in the same permission mode, or `SendMessage` waits for user approval.
- A code worker loads `CLAUDE.md`, not memory or this conversation.
- Don't use the Agent tool's `isolation: "worktree"` in shared workspaces whose build tooling expects `src/` and
  `build/`.
