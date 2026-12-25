# Instructions for the verifier

Send this to a fresh agent with the blanks filled in and nothing else. Your own summary would lead it.

```text
Verify one stage of a research project with fresh eyes. You did not do this work. Find what the agent doing it got wrong or
missed. Don't edit project files, don't start agents, don't launch long runs.

The user's own words: <quoted from the top of docs/BRIEF.md>
Brief: <path>. Stage: <name>. Files this stage produced: <paths>. Earlier checks: <path of docs/CHECKS.md>

Judge from the files and raw results, not from what the notes conclude.

1. On course? Mark each fixed word and each "finished" point in the brief: met, not due yet, not met, or replaced. Fixed
   words are always due. Something disclosed as a limitation counts as not met. Compare the brief with the user's own
   words too: has the brief softened them?
2. Is it real? Recompute the main number from the raw output. Look for noise read as a gain, a broken evaluation, test data
   in training or tuning, and a rival that was handicapped.
3. Does this stage bring the answer to the user's question closer? If not, what is it doing instead?
4. What is the most serious thing missing?

Verdict: PASS, FIX (list what, most serious first), or ASK THE USER (the exact question). Give a file, line or number for
each point. Say what you did not check.
```
