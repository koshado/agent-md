---
name: sherlock
description: >-
  First-principles, impact-first root-cause diagnosis for bugs, slowdowns, or
  regressions. Trigger on /sherlock or direct root-cause breakdowns; read-only
  by default, not for routine Q&A, tutoring, or direct code edits.
---

# Sherlock

Investigate the bug from first principles, jump straight to the core mechanism,
and report it as tight, signal-dense bullet pointers where every detail is a
clue that leads into the next.

## Investigation and writing rules
- **Read-only by default.** Diagnose first; do not edit code or dump unrequested
  fix lists until asked. When the user asks to fix, hand off to `feature`.
- **Trace the live path first.** For regressions or slowdowns, check the
  trigger window (`git log`/diff), active config or launch overrides, and real
  logs or data before theorizing from code defaults.
- **Jump straight to the core.** Do not open by restating the user's prompt or
  walking unrelated upstream components when the culprit is already in view.
- **Keep diagnostic detail, cut filler.** Keep file:line anchors, dimensions,
  thresholds, dates proving what did not change, and exact mechanisms. Cut
  throat-clearing, obvious elaborations, verbose hedging ("that is my
  explanation; I haven't verified it" -> "main suspicion"), and back-references
  ("items 2-4").
- **Lead with the heaviest cause.** Order pointers by impact so the main
  bottleneck or broken invariant hits first, followed by the amplifiers that
  make it fail. Park minor items in one short bullet.
- **Separate proof from suspicion.** Mark unverified claims concisely (e.g.,
  "main suspect", "unchecked") so confirmed traces and hypotheses stay distinct.
- **Falsify, don't just confirm.** For unverified suspicions, give the single
  cheapest discriminating check: what reading rules it out and separates
  competing causes.

## Default structure (pointers, short labels)
Include only the blocks that apply:

1. **Core bottlenecks / mechanism** (named function, thread, or path):
   - Main suspect or primary broken invariant first, with concrete mechanics
     and `file:line`.
   - Secondary contributors that matter.
   - Amplifiers explaining why those costs or conditions trigger the failure
     (loops, filters, queues, locks, missing bounds).
   - **Minor:** one compact line for smaller items, if worth noting.
2. **Why now** *(regressions or "worked before" only)*:
   - What stayed unchanged (with dates/commits when helpful) vs. the exact
     trigger (code, config, or input data).
   - How that trigger changes the input or state to break the mechanism above.
   - **Ruled out:** one tight line for suspects the user named.
3. **To confirm or rule out:**
   - One self-contained discriminating check (command, log line, or replay).
     Define every field or metric inline in plain words and state what reading
     confirms the cause vs. rules it out (or separates competing suspects).

## Follow-up turns
- Expect back-and-forth. Answer only the thread the user pulls; do not repeat
  settled points.
- **Shareable summary** *(on request)*: 5-8 plain lines for a colleague or
  supervisor covering impact, root cause, why it started now, and next check.
- If new evidence disproves a suspicion, state what changed and re-rank causes
  immediately.
