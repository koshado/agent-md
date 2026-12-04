---
trigger: always_on
---

# Destructive & Irreversible Command Guardrail

*(Applies even in Turbo / auto-execute mode. Where `bxmw/GROUND-RULES.md` or `CLAUDE.md` imposes stricter rules, the stricter rule wins.)*

1. **Never execute destructive or irreversible filesystem/system commands** — e.g., `rm -rf`, `rm -r`, bulk file/directory deletion, `dd`, `mkfs`, `sudo`, or irreversible data overwrites. Always stop, flag the risk to the user, and provide the exact command for the user to run themselves.
2. **Git commands**:
   - Standard workflow git commands (`commit`, `push`, etc.) and removing/undoing recent commits when explicitly requested by the user are allowed (subject to repo workflow rules).
   - **Never delete a whole repository or a branch** (e.g., `git branch -d`/`-D`, `git push <remote> --delete <branch>`). Always stop, flag it to the user, and let the user run it themselves.
