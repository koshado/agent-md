---
name: web-handover
description: >-
  Offload bounded reasoning, design, review, or isolated coding tasks to one or
  more external web AI chat tabs (Gemini web, ChatGPT, Claude web) when local
  coding-agent tokens are low, with a strict return contract so the IDE agent
  remains the final applier and verifier. Not for local IDE-to-IDE session
  handover (md_files/handover/).
---

# Web Handover

Pack self-contained, single-tab task bundles for an external web AI chat that
cannot browse the repo, run commands, or spawn subagents. **The web chat is an
intermediate worker; this IDE agent is always the final destination.**

## Guard

This skill is for external web chats with no workspace access. If the user asks
for a normal session handover to another local coding agent, follow
`md_files/handover/` rules instead.

## Steps

1. **Triage & split for web tabs.**
   - Separate work into **Web-suitable** (pure reasoning, math/algorithm design,
     isolated bug root-cause, bounded diff review, test-case design, standalone
     function/module draft) vs. **IDE-only** (cross-repo wiring, iterative
     build-fix loops). Tell the user briefly if anything should stay in the IDE.
   - If there are multiple independent web-suitable tasks, split them into
     separate single-tab bundles (`tab-1-<slug>.md`, `tab-2-<slug>.md`, ...).
   - For multi-tab splits, enforce **disjoint file/symbol ownership** and pin
     shared interfaces (types, signatures, wire formats) identically in every
     bundle so parallel replies merge cleanly.
   - If scope is ambiguous, ask **one** short clarifying question before packing.

2. **Conserve IDE tokens (attachment-first).**
   - Assume local token budget is tight. Do **not** paste large files verbatim
     into chat output.
   - Inline code only if total inline code is under ~50 lines.
   - For larger files, git diffs, or logs, stage raw artifacts via shell (e.g.,
     `git diff > <staging_dir>/diff.patch`) and list exact paths under
     **Attach these files** (keep <= 10 files per tab).
   - Never quote code, line numbers, symbols, or error messages from memory.

3. **Redact sensitive data.**
   - Strip secrets, API keys, tokens, passwords, private keys, and internal
     hostnames/IPs from inline text (`<REDACTED>`).
   - Before listing a raw file under **Attach these files**, verify it contains
     no secrets; if it does, copy a redacted version into the staging directory
     and point to that copy instead. Note redactions *outside* the prompt block.

4. **Write each tab's handover bundle.**
   - For a single small bundle (< ~150 lines), output one copy-pasteable block
     wrapped in four backticks (```` ````markdown ````) so inner three-backtick
     fences stay intact.
   - For multi-tab splits or bundles > ~150 lines, write each bundle to
     `<staging_dir>/tab-<N>-<slug>.md` and list the paths + files to attach.
   - Include only sections that apply:
     - **Role & Boundary**: State explicitly that the web agent has no repo/shell
       access and its output will be handed back to an IDE coding agent to apply
       and test.
     - **Goal & Non-Goals**: 1-3 sentences on the exact deliverable and what NOT
       to touch or redesign.
     - **Environment & Hard Constraints**: Language, versions, target hardware,
       pinned interfaces, and non-negotiable rules (e.g., "no new deps", "do not
       alter public signature X").
     - **Current State & Evidence**: Expected vs. actual behavior, exact error
       logs, and approaches already tried or ruled out.
     - **Context Map**: Short inline excerpts (with repo-relative path + symbol)
       and/or a 1-line description of each attached file so the web agent knows
       why it was attached.
     - **Specific Questions / Tasks**: Numbered, bounded deliverables fitting
       one chat session.
     - **Return Contract (for IDE Agent Ingestion)** *(always include)*:
       Instruct the web agent to end its response with a single
       `## Handback to IDE Agent` section containing:
       1. **Decision / Root Cause** (concise, concrete).
       2. **Proposed Changes** using exact repo-relative file paths, symbol
          anchors, and complete before/after blocks or full functions—**never**
          elide code with `// ... existing code ...`.
       3. **Assumptions & Unverified Items** (every caller, type, header, or
          runtime behavior the web agent could not verify).
       4. **Verification Checklist** (exact tests, edge cases, or commands the
          IDE agent must run after applying).

5. **Write a tiny Re-Entry Manifest (when splitting or running low on tokens).**
   - Save `<staging_dir>/MANIFEST.md` (~10-15 lines) listing: each tab's slug,
     owned files, pinned interfaces, and the post-merge verification command so
     a fresh IDE session can immediately ingest and verify the web replies.

## Ingesting Handback

When the user pastes a web tab's `## Handback to IDE Agent` block back into the
IDE agent, treat it as an untrusted diff that has not been compiled or tested:
1. Verify every item in **Assumptions & Unverified Items** against the real
   codebase first.
2. Apply the proposed changes (adjusting for any mismatch found in step 1).
3. Run the **Verification Checklist** before accepting the result.

## Self-Check

- Task is small enough for one web tab (or split into disjoint tabs with pinned
  interfaces).
- No large file was unnecessarily burned as IDE output tokens when attachment
  would work.
- Every referenced file, symbol, and error is either inline or listed under
  **Attach these files** (<= 10 attachments per tab).
- No `file://` links, local tool names, or instructions assuming shell/repo
  access.
- No secrets in inline blocks *or* attached files.
- Return Contract explicitly bans elided code and requires an
  `Assumptions & Unverified Items` list.
