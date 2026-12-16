---
name: web-handover
description: >-
  Offload bounded reasoning, design, advisory review, or isolated coding tasks
  to one or more external web AI chat tabs (Gemini web, ChatGPT, Claude web)
  with a strict return contract so the IDE agent remains the final applier and
  verifier. Trigger only when the user explicitly asks to pack a handover for a
  web chat (or accepts an offer to do so). Not for local coding-agent session
  handover (md_files/handover/), even when local context or tokens are low.
---

# Web Handover

Pack self-contained, single-tab task bundles for an external web AI chat that
cannot browse the repo, run commands, or spawn subagents. The web chat only
produces drafts and analysis; this IDE agent verifies, edits, and tests
everything.

## Guard

Use this skill only for explicit web-offload requests. If `handover_guard.py`
fires or the user asks for a generic handover, follow `md_files/handover/`
rules instead. If intent is ambiguous, ask one short question before packing.

## Staging Directory

Use `<ws>/data/web_handover/<slug>/` when `<ws>/data/` exists (outside all git
repos and `md_files/`), else `/tmp/web_handover/<slug>/`. Keep all staged
diffs, excerpts, tab prompts, and `MANIFEST.md` inside `<staging_dir>` so the
user uploads from one folder. Any large new files downloaded from the web chat
go into `<staging_dir>/reply/` (never straight into a git repo) so base
branches stay clean until verified.

## Steps

1. **Triage & split for web tabs.**
   - Separate work into **Web-suitable** (pure reasoning, math/algorithm design,
     isolated bug root-cause, advisory diff pre-review, test-case design,
     standalone function/module draft) vs. **IDE-only** (cross-repo wiring,
     iterative build-fix loops, `feature` §4 `diff-reviewer` sign-off). Tell the
     user briefly what stays in the IDE.
   - Only split into multiple tabs (`tab-1-<slug>.md`, `tab-2-<slug>.md`, ...)
     when tasks genuinely exceed one web context or are cleanly independent;
     unnecessary splits waste local tokens.
   - For multi-tab splits, enforce **disjoint file/symbol ownership**, mark
     shared files (`CMakeLists.txt`, `.fbs`, shared headers) read-only for web
     tabs (IDE-owned), and pin shared interfaces (types, signatures, wire
     formats) identically in every bundle.
   - If scope is ambiguous, ask **one** short clarifying question before packing.

2. **Conserve IDE tokens (attachment-first).**
   - Assume local token budget is tight. Do not paste large files verbatim into
     chat output.
   - Inline code in the prompt only if total inline code is under ~50 lines.
   - For diffs, run `git -C <repo> diff <base-or-merge-base> > <staging_dir>/<repo>.diff.txt`
     (excluding binary/data artifacts like `.bxlog`, `.dat`, images) and stage
     any untracked new files separately. Save patches as `.diff.txt` or `.md`
     so web upload pickers accept them.
   - For large files (> ~200 lines), write labeled, line-numbered excerpt files
     into `<staging_dir>/` (e.g., `<staging_dir>/ctx_<repo>_<name>.md`) instead
     of attaching raw 1,000-line files. For smaller files, copy into
     `<staging_dir>/` with repo-prefixed names if basenames collide (e.g.,
     `vision_alpha.yaml`, `mission_alpha.yaml`). Keep <= 10 attachments per tab.
   - Never quote code, line numbers, symbols, or error messages from memory.

3. **Redact sensitive data.**
   - Screen raw files for secret patterns (keys, tokens, passwords, IPs,
     hostnames) with pattern search rather than reading full files verbatim;
     inspect auth/config loaders when relevant.
   - Replace sensitive values with distinct typed placeholders (`<SBC_IP>`,
     `<ORIN_IP>`, `<PASSWORD>`, `<API_KEY>`) so multi-host debugging stays
     readable.
   - If an attached file contains secrets, stage a redacted copy in
     `<staging_dir>/` and attach that copy instead. Note redactions in the IDE
     chat reply or `MANIFEST.md` (never inside the web bundle).

4. **Write each tab's handover bundle.**
   - If there is one small bundle (< ~150 lines total), output it directly in
     chat wrapped in four backticks (```` ````markdown ````) so inner
     three-backtick fences copy cleanly.
   - For multi-tab splits or bundles >= ~150 lines, write each bundle to
     `<staging_dir>/tab-<N>-<slug>.md`.
   - Put **Attach these files** (exact paths in `<staging_dir>/`) in the IDE
     chat reply for the user, never inside the web bundle.
   - Inside each bundle, include only sections that apply:
     - **Role & Boundary**: State that the web chat has no repo/shell access
       and its output will be handed back to an IDE coding agent to verify,
       apply, and test.
     - **Goal & Non-Goals**: 1-3 sentences on the exact deliverable and what
       not to touch or redesign.
     - **Environment & Hard Constraints**: Touched repo/target invariants from
       `CODING_RULES.md` and `PACKAGES.md` (language/C++ standard, Python target
       version, `fkYAML`/middleware rules, forbidden deps), target hardware,
       pinned interfaces, and read-only shared files.
     - **Current State & Evidence**: Expected vs. actual behavior, exact error
       logs, and approaches already tried or ruled out.
     - **Context Map**: Short inline excerpts (with `<repo>/<rel_path>` and
       symbol) and a 1-line map for every attached file linking its uploaded
       filename to `<repo>/<rel_path>` (and line range) and why it is attached.
     - **Specific Questions / Tasks**: Numbered, bounded deliverables fitting
       one chat session.
     - **Return Contract (for IDE Agent Ingestion)** *(always include)*:
       Instruct the web chat to end its response with a single
       `## Handback to IDE Agent` section containing:
       1. **Decision / Root Cause** (concise, concrete).
       2. **Proposed Changes** *(if code changes were requested; otherwise
          **Findings / Design Spec / Test Plan**)*: exact `<repo>/<rel_path>`,
          symbol anchors, and minimal exact before/after hunks (2-3 context
          lines) for localized edits—full functions only for new or heavily
          rewritten code. Never elide code with `// ... existing code ...`. For
          large new files (e.g., Canvas/downloadable files), emit them as
          standalone files for the user to save in `<staging_dir>/reply/` and
          list each filename with its target `<repo>/<rel_path>` here.
       3. **Assumptions & Unverified Items**: every caller, type, header, or
          runtime behavior the web chat could not verify.
       4. **Verification Checklist**: exact tests, edge cases, or checks to run
          after applying.

5. **Write a Re-Entry Manifest (for multi-tab splits or low-token sessions).**
   - Save `<staging_dir>/MANIFEST.md` (~10-15 lines) listing: each tab's slug,
     owned files, pinned interfaces, redactions, and the post-merge verification
     command.
   - `MANIFEST.md` supplements `md_files/handover/<session>.md` and never
     replaces it. If the IDE session is closing or rolling over (`CLAUDE.md`
     Rule 8 / `handover_guard.py`), still update `actions/` and write
     `md_files/handover/<session>.md` linking to `<staging_dir>/MANIFEST.md`.

## Ingesting Handback

When the user pastes a web tab's `## Handback to IDE Agent` block back into the
IDE agent, treat it as an untrusted diff that has not been compiled or tested:

1. If `<staging_dir>/MANIFEST.md` exists, read it first and check cross-tab
   pinned interfaces before editing.
2. Verify every item in **Assumptions & Unverified Items** against the real
   codebase.
3. Route any non-trivial code changes through the `feature` skill (branch off
   base, read and integrate any files in `<staging_dir>/reply/`, check
   `CODING_RULES.md`, run `bx_gate.py` / `review_prep.py` and `diff-reviewer`
   per tier, commit per Rule 13, merge back).
4. Split **Verification Checklist** by `CLAUDE.md` Rule 1 and workspace
   `AGENTS.md`: IDE runs builds, `bx_gate.py`, fast tests, and measurable
   offline replays; give the user exact commands for hardware, vehicle,
   `eval_ml`, or visual checks.
5. Once the handback is integrated, give the user the exact
   `rm -r <absolute_staging_dir>` command to delete all web handover files
   (outbound bundles, attachments, `MANIFEST.md`, and `reply/` files), since
   `rm -r` is blocked for agents.

## Self-Check

- Task fits one web tab (or is split into disjoint tabs with pinned interfaces
  and read-only shared files).
- Staging lives in `<staging_dir>` (never inside a git repo or `md_files/`).
- No large file was burned as IDE output tokens when staging/excerpting works.
- Every referenced file, symbol, and error is either inline or mapped in
  **Context Map** and listed under **Attach these files** (<= 10 per tab).
- Inside the web bundle: no `file://` links, local tool names, or instructions
  assuming shell/repo access.
- No secrets in inline blocks or attached files; typed placeholders used where
  distinct hosts/credentials matter.
- Return Contract bans elided code, scopes `Proposed Changes` to coding tasks,
  and requires `Assumptions & Unverified Items`.
