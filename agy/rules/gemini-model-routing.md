---
trigger: always_on
---

# Gemini Model Routing & Thinking-Level Guidelines

*(In repos covered by `bxmw/GROUND-RULES.md`, those rules win where they conflict.)*

## Worker Tier Mapping (Antigravity)
*(In `bxmw/GROUND-RULES.md` repos, still write `Opus`, `Sonnet`, `Haiku` in docs, proposals, briefings, and summaries, and check/execute workers against these Antigravity equivalents.)*

- **Session default → `Neon (Medium)`**: Run regular AGY sessions (single-repo and connected multi-repo orchestrators) on `Neon (Medium)` so `invoke_subagent` exposes all three tiers natively (`inherit` = `Neon (Medium)`, `flash` = `Hydrogen (Medium)`, `pro` = `Neon (High)`).
- **Opus equivalent → `Neon (High)`** (`pro` subagent): Fresh `diff-reviewer` reviews and hard escalations (stuck workers, tricky architecture, concurrency, or safety-critical design where `Neon (Medium)` is insufficient).
- **Sonnet equivalent → `Neon (Medium)`** (main session / `inherit` subagent): Orchestration, planning, scoped coding, docs, and wide searches.
- **Haiku equivalent → `Hydrogen (Medium)`** (`flash` subagent): Read-only lookups, quick searches, log tallies, and noisy fixed command runs such as independent gate re-runs (never edits files, code or tests).

## Execution Rules
1. **Avoid `XHIGH` on routine turns.** Only escalate above `Neon (High)` to `Neon (XHigh)` for unusually hard debugging or security/architecture reviews where `Neon (High)` is insufficient. Do not use `Carbon`.
2. **Batch consecutive turns per model.** Group cohesive steps on one model instead of switching every 1–2 turns to preserve prefix-cache locality.
3. **Clean-context reviews.** Run final / anti-regression reviews in a fresh `diff-reviewer` context (`pro` / `Neon (High)`) reading the spec and `git diff`, rather than at the end of a noisy implementation thread.
4. **Test integrity.** Keep `diff-reviewer` on `Neon (High)` (`pro`) to independently check implementation and tests, and escalate safety-critical or tricky test invariants to `pro` when `Neon (Medium)` writes both code and tests.
5. **Task routing and escalation.** Follow the `orchestrator` skill (§2–§3), or the repo's `GROUND-RULES.md` where it applies, for task-level model selection, stuck-loop caps, and escalation.
6. **Quota fallback to Claude models.** When Gemini usage/quota runs out, reroute to the Claude models using the original Claude tier mapping directly (`Neon (High)` → `Opus` high, `Neon (XHigh)` → `Opus` xhigh, `Neon (Medium)` → `Sonnet` high for code workers or `Sonnet` medium for wide search, `Hydrogen (Medium)` → `Haiku`), matching `~/.claude/skills/` and `~/.claude/agents/`. In a regular session, notify the user to switch the session model in the UI (`inherit` follows the session model); in `/swarm`, switch waiting workers via `swarm` `model` action.
