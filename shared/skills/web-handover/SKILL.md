---
name: web-handover
description: >-
  Pack workspace context into a self-contained prompt for an external web AI
  chat (Gemini web, ChatGPT, Claude web) that has no access to the local repo
  or terminal. Use when the user asks to write a handover, prompt, or context
  bundle for a web agent or external chat. Not for local coding-agent session
  handover (md_files/handover/).
---

# Web Handover

Write a self-contained prompt the user can paste into a web AI chat that cannot
read files, run commands, or see git history.

## Guard

This skill is for external web chats with no workspace access. If the user asks
for a normal session handover to another coding agent in this workspace, follow
the workspace handover rules instead.

## Steps

1. **Scope the task.** Identify what the web agent needs to produce (debug a
   bug, compare design options, review a diff, check math/logic, draft a
   refactor). If the goal or target audience is unclear, ask one short question
   before packing.
2. **Gather exact context.** Read the actual files, diffs, configs, and logs
   needed. Never quote code, line numbers, or error messages from memory.
3. **Trim to what matters.** Include only the functions, types, configs, and
   error output needed to reason about the problem. Prefer focused excerpts with
   function signatures over whole files.
   - If a full large file is genuinely required, do not bloat the prompt. List
     its absolute path in an **Attach these files** section *outside* the prompt
     block, and refer to it by basename inside the prompt.
4. **Redact sensitive data.** Strip API keys, tokens, passwords, private keys,
   and internal IPs or hostnames. Replace them with `<REDACTED>` and note what
   was redacted outside the prompt block.
5. **Write the handover prompt.** Output a single copy-pasteable block wrapped
   in four backticks (```` ````markdown ````) so inner three-backtick code
   fences copy cleanly. Include only the sections that apply:
   - **Goal**: 1-3 sentences stating the task and what a good answer looks like.
   - **Environment & Constraints**: Language, compiler/runtime, key library
     versions, target hardware, and hard rules (e.g. "C++17, no new deps",
     "do not change wire format").
   - **Problem & Current State**: Expected vs. actual behavior, exact error
     messages or logs, and approaches already tried or ruled out.
   - **Relevant Code & Config**: Inline excerpts, each headed with its
     repo-relative path and line range, plus definitions of any non-obvious
     types or constants they use.
   - **Questions / Decisions**: Numbered questions or options to evaluate.
   - **Output Format**: Tell the web agent how to structure its reply so it can
     be acted on or pasted back here (e.g. "give a concrete recommendation and
     trade-offs", "output a unified diff against the snippet above", and
     "state any missing info instead of guessing").
6. **Large bundles.** If the prompt exceeds ~400 lines or the user asks for a
   file, write it to a single `.md` file (a scratch path or the path the user
   requested) and link to it instead of flooding chat.

## Self-check

- Every file, symbol, config key, and error mentioned in the prompt is either
  pasted inline or listed under **Attach these files**.
- No `file://` links, tool names, or instructions assuming the web agent can
  browse the repo or run commands.
- No secrets, tokens, or credentials included.
- Outer fence uses four backticks so inner code blocks stay intact on copy.
