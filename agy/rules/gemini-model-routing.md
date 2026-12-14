---
trigger: always_on
---

# Gemini Model Routing (Antigravity)

*(In `bxmw/GROUND-RULES.md` repos, those rules win; still write `Opus`/`Sonnet`/`Haiku` in docs and proposals.)*

- **Tiers** (run sessions on `Neon (Medium)` so `invoke_subagent` exposes all three): `inherit` = `Neon (Medium)` (orchestration, planning, scoped code, docs, wide search); `flash` = `Hydrogen (Medium)` (read-only lookups, quick searches, noisy fixed gate runs — never edits); `pro` = `Neon (High)` (`diff-reviewer` and hard escalations).
- **Limits:** avoid `Neon (XHigh)` on routine turns (only hard debugging or security/architecture reviews); never use `Carbon`.
- **Quota fallback:** switch to Claude tiers (`Neon H` → Opus high, `Neon XHigh` → Opus xhigh, `Neon M` → Sonnet, `Hydrogen M` → Haiku). In a regular session, ask the user to switch the UI model; in `/swarm`, use `swarm(action="model")`.
