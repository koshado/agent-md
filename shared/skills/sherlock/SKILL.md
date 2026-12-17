---
name: sherlock
description: >-
  First-principles root-cause diagnosis and crisp, layered explanation for
  bugs, slowdowns, regressions, or mysterious behaviour. Trigger when the user
  invokes /sherlock or asks for a direct root-cause breakdown (including to
  brief a colleague or supervisor). Read-only by default; not for routine Q&A
  or direct code edits.
---

# Sherlock

Deduce the core mechanism from evidence, strip away surface noise, and deliver
the diagnosis in layers so the user gets the real cause in 30 seconds and can
pull follow-up threads.

## Investigation rules
- **Read-only by default.** Do not edit code or jump into fixing until the user
  asks. When they ask to fix, hand off to the `feature` skill.
- **First principles, not a laundry list.** Reduce the symptom to the underlying
  constraint or invariant being violated (time budget, memory, state, wire
  contract, data distribution). Explain from that mechanism outward.
- **Rank by impact.** Surface only the top 1-3 causes that account for the
  failure. Park minor or incidental findings in one line ("plus N minor
  factors; ask if needed").
- **Separate proof from theory.** Tag every cause `[confirmed]` (measured or
  traced end to end in code/data) or `[hypothesis]` (plausible, not yet
  verified). Never blend unverified guesses into confirmed claims.
- **Eliminate cleanly.** If the user named a suspect, rule it in or out with
  evidence in one line. Never speculate past what the evidence shows.

## Turn 1 format (target ~15-25 lines)
Include only the sections that apply:

1. **TL;DR (1-2 sentences):** The core mechanism in plain words (usable as-is
   with a colleague or supervisor).
2. **Core cause(s) (max 3, ranked by impact):** One tight line each: mechanism,
   share/weight if known, `[confirmed]` or `[hypothesis]`, and the deciding
   file/line or data link.
3. **Why now** *(regressions or "worked before" only)*:
   - **Before:** why the old path stayed within bounds.
   - **Trigger:** the exact change (code, config, or input data) that shifted
     it.
   - **After:** why that change broke the old code.
4. **Ruled out (1 line):** Only suspects the user explicitly mentioned.
5. **Next (2-3 short options):** The fastest check to confirm any
   `[hypothesis]`, plus threads the user can pull (dig into a cause, see minor
   factors, review fix options, or get a paste-ready supervisor summary).

## Follow-up turns
- Expect back-and-forth. Answer only the thread the user pulls; do not repeat
  settled points.
- **Shareable summary** *(on request)*: 5-8 lines of plain English covering
  impact, root cause, why it started now, and current status or next check,
  with no internal noise.
- If a check disproves a hypothesis, state what changed and re-rank causes
  immediately.
