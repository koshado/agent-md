---
trigger: always_on
---

# Gemini Model Routing (Antigravity)

- **Tiers:**
  - `Gemini Helium (Medium)`: `Explore` wide sweeps and read-only lookups (replaces Hydrogen; note `invoke_subagent`'s `flash` shorthand still maps to Hydrogen, so pass `"Gemini Helium (Medium)"` explicitly).
  - `Gemini Helium (High)`: routine single-repo sessions (Python scripts, tools, tests, docs, known-root-cause fixes), bounded non-C++ parallel workers, and `diff-reviewer` at `REVIEW_EFFORT: medium`.
  - `Gemini Neon (Medium)` (`inherit` when session is Neon M): C++ / `bxmw` / vehicle-facing work, cross-repo coordination, and C++ parallel workers.
  - `Gemini Neon (High)` (`pro`): `diff-reviewer` at `REVIEW_EFFORT: high` and hard escalations (unknown root cause, concurrency, safety).
- **Limits:** avoid `Neon (XHigh)` on routine turns (only hard debugging or security/architecture reviews); never use `Carbon` or `Hydrogen`.
- **Quota fallback:** switch to Claude tiers (`Neon H` → Opus high, `Neon XHigh` → Opus xhigh, `Neon M` / `Helium H` → Sonnet, `Helium M` → Haiku). In a regular session, ask the user to switch the UI model; in `/swarm`, use `swarm(action="model")`.
