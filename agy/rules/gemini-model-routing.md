---
trigger: always_on
---

# Gemini Model Routing & Thinking-Level Guidelines

*(In repos covered by `bxmw/GROUND-RULES.md`, those rules win where they conflict.)*

## Worker Tier Mapping (Antigravity)
*(In `bxmw/GROUND-RULES.md` repos, still write `Opus`, `Sonnet`, `Haiku` in docs, proposals, briefings, and summaries, and check/execute workers against these Antigravity equivalents.)*

- **Opus equivalent → `Neon (High)`**: Judgement work (architecture/design, unknown root-cause bugs, reviews, escalations).
- **Sonnet equivalent → `Neon (Medium)`**: Standard scoped coding and wide searches.
- **Haiku equivalent → `Hydrogen (Medium)`**: Read-only lookups, log tallies, and noisy fixed command runs such as independent gate re-runs (never edits files, code or tests).

## Execution Rules
1. **Avoid `XHIGH` on routine turns.** Only escalate above `Neon (High)` to `Neon (XHigh)` for unusually hard debugging or security/architecture reviews where `Neon (High)` is insufficient. Do not use `Carbon`.
2. **Batch consecutive turns per model.** Group cohesive steps on one model instead of switching every 1–2 turns to preserve prefix-cache locality.
3. **Clean-context reviews.** Run final / anti-regression reviews in a fresh context reading the spec and `git diff`, rather than at the end of a noisy implementation thread.
4. **Test integrity.** Do not let a weaker model write both the implementation and the tests without a stronger model defining or reviewing the test cases and invariants.
5. **Task routing and escalation.** Follow the `orchestrator` skill (§2–§3), or the repo's `GROUND-RULES.md` where it applies, for task-level model selection, stuck-loop caps, and escalation.
6. **Quota fallback to Claude models.** When Gemini usage/quota runs out, reroute to the Claude models using the original Claude tier mapping directly (`Neon (High)` → `Opus` high, `Neon (XHigh)` → `Opus` xhigh, `Neon (Medium)` → `Sonnet` high for code workers or `Sonnet` medium for wide search, `Hydrogen (Medium)` → `Haiku`), matching `~/.claude/skills/` and `~/.claude/agents/`. In `/swarm`, switch waiting workers via `swarm` `model` action; in a regular session, notify the user to switch the session model in the UI.
