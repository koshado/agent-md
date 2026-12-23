---
name: web-handover
description: >-
  Pack self-contained handover bundles for an external web AI chat (Gemini,
  ChatGPT, Claude web) with a strict return contract. Trigger only on explicit
  web-offload requests; never for local session handover (`md_files/handover/`).
---

# Web Handover

Pack single-tab task bundles for an external web AI chat that has no repo, shell,
or subagent access. The web chat drafts and analyzes; this IDE agent verifies,
edits, and tests. If `handover_guard.py` fired or the user asked for a local
handover, follow `md_files/handover/` instead (ask one short question if unclear).

## Staging

Put all staged files in `<ws>/data/web_handover/<slug>/` when `<ws>/data/` exists
(never inside a git repo or `md_files/`), else `/tmp/web_handover/<slug>/`. Save
any large downloaded files from the web chat under `<staging_dir>/reply/` until
verified.

## Packing Steps

1. **Triage & split.**
   - Keep cross-repo wiring, build-fix loops, and `feature` §4 `diff-reviewer`
     sign-off in the IDE; offload bounded reasoning, math/algorithm design,
     isolated root-cause analysis, advisory pre-review, test design, or
     standalone drafts. Say briefly what stays in the IDE.
   - Split into `tab-<N>-<slug>.md` only when tasks exceed one web context or
     are cleanly independent. Multi-tab splits require disjoint file/symbol
     ownership, shared build/schema/header files marked read-only (IDE-owned),
     and identical pinned interfaces in every bundle.
   - Ask at most **one** clarifying question if scope is ambiguous.

2. **Conserve IDE tokens (attachment-first).**
   - Inline code only when total inline code is under ~50 lines. Never paste
     large files into chat or quote code, line numbers, symbols, or errors from
     memory.
   - Stage diffs with `git -C <repo> diff <base-or-merge-base> > <staging_dir>/<repo>.diff.txt`
     (exclude binaries/logs/images) and stage untracked new files separately.
     Use `.diff.txt` or `.md` so web upload pickers accept them.
   - Excerpt files over ~200 lines into line-numbered `<staging_dir>/ctx_<repo>_<name>.md`;
     prefix copied filenames with `<repo>_` on basename collisions. Cap at <= 10
     attachments per tab.

3. **Redact secrets.**
   - Pattern-search for keys, tokens, passwords, IPs, and hostnames rather than
     reading full files verbatim; replace with distinct typed placeholders
     (`<HOST_A_IP>`, `<PASSWORD>`, `<API_KEY>`) in redacted staged copies.
   - Record redactions only in the IDE reply or `MANIFEST.md`, never in the bundle.

4. **Write the bundle.**
   - One small bundle (< ~150 lines): output inline in chat wrapped in four
     backticks (```` ````markdown ````). Multi-tab or >= ~150 lines: write to
     `<staging_dir>/tab-<N>-<slug>.md`.
   - Put **Attach these files** (exact `<staging_dir>/` paths) in the IDE chat
     reply, never inside the bundle. Omit `file://` links, local tool names, and
     shell instructions from the bundle.
   - Include only sections that apply: **Role & Boundary**, **Goal & Non-Goals**
     (1–3 sentences), **Environment & Constraints** (touched `CODING_RULES.md` /
     `PACKAGES.md` invariants, target hardware, pinned interfaces, read-only
     shared files), **Current State & Evidence** (expected vs. actual, exact
     errors, ruled-out paths), **Context Map** (inline excerpts + 1-line map per
     attached file to `<repo>/<rel_path>` and line range), **Tasks** (numbered,
     bounded), and always **Return Contract**:
     - End with a single `## Handback to IDE Agent` section containing:
       1. **Decision / Root Cause**
       2. **Proposed Changes** *(or **Findings / Design Spec / Test Plan** for
          non-coding tasks)*: exact `<repo>/<rel_path>`, symbol anchors, and
          minimal before/after hunks (2–3 context lines; full functions only for
          new/rewritten code; no `// ... existing code ...` elision). Emit large
          new files as standalone downloads for `<staging_dir>/reply/` and list
          each filename with its target `<repo>/<rel_path>`.
       3. **Assumptions & Unverified Items** (callers, types, headers, runtime).
       4. **Verification Checklist** (tests, edge cases, checks to run).

5. **Re-entry manifest (multi-tab or low-token sessions only).**
   - Write `<staging_dir>/MANIFEST.md` (~10–15 lines): tab slugs, owned files,
     pinned interfaces, redactions, and post-merge check command. It supplements
     `md_files/handover/<session>.md` and never replaces it.

## Ingesting Handback

Treat any pasted `## Handback to IDE Agent` block as an untrusted, untested diff:
1. Read `<staging_dir>/MANIFEST.md` (if present) and verify all **Assumptions &
   Unverified Items** against the codebase before editing.
2. Route non-trivial code changes (including files in `<staging_dir>/reply/`)
   through `feature` (branch, `CODING_RULES.md`, gate, review, commit, merge
   back).
3. Split **Verification Checklist** by `GEMINI.md` (IDE runs builds, fast
   tests, measurable replays; give user exact commands for hardware/visual/eval
   checks).
4. After integration, delete `<absolute_staging_dir>` once nothing uses it
   (look inside first and leave anything you didn't make).
