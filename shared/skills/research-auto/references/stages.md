# What each stage must do

Read the part for the stage you are starting. `../../research/references/` holds the reading and checking instructions for
agents, and the paper plan.

## 1. Prior work
- Collect widely, from pages you opened. Keep a paper only if it has a job: rival, baseline, method to build on, source of
  a number, or data. Read in full only up to the brief's limit: rivals, baselines, surveys, sources of numbers.
- One agent tries to show the idea was already done, searching for how it works and not only for its name.
- A second agent checks the notes on rivals and surveys. A paper named inside a survey can overturn a claim to be new.
- Add each paper to the `.bib` file as you read it.

## 2. Method
- Say why current methods fail at the gap, with evidence. If nobody knows, the first job is a test that finds out.
- Compare two or three approaches that differ in kind, the simplest first. Log why one was chosen.
- Write inputs, outputs, symbols, units and frames. Separate what is borrowed from what is new.
- For each part: which cause it removes, and what should happen without it. Cut a part that removes none.
- Fill in `docs/PAPER_PLAN.md`, one row per claim.

## 3. Data and plan
- Check labels, units, clocks and frames against a second signal. Report the share you can't use.
- **Could the methods differ here?** Count the cases in the development data where they could give different answers.
- **Would a perfect version help?** When the claim is that an improvement matters, replace the part with the true value, or
  a simulated one. If the final result doesn't change, find out whether the test is too easy. If it isn't, stop and ask.
- Write `docs/STUDY_PLAN.md`: question, hypotheses with what would prove each wrong, held-out sites, days or scenes, rivals,
  metric, smallest difference that matters, how noise is measured, and what ends the study.
- Commit it before any main result. Later changes go in a dated list with the reason and which results had been seen.

## 4. Experiments
- Do a small run first, for errors, time, memory and how many fit at once.
- Tune rivals as hard as our method, on the same data and by the same rules. Check that a rival's fit finished.
- Before the main run, a fresh agent reads the analysis code for anything that favours our method.
- Give long runs a stop rule: not a number, no progress, or past the time limit.
- One folder per run with settings, code version and raw output. One row per run in `docs/EXPERIMENTS.md`, failures too.
- Look at the worst cases. A cause needs its own test. Check whether something held fixed is itself changed by the thing
  under study.

## 5. Claims
- Check each claim in the paper plan against its result file. Narrow it or drop it when it doesn't hold.

## 6. Writing
Order: main table and figures, method, results, discussion, related work, introduction, conclusion, abstract, title.

| Part | It must |
|---|---|
| Introduction | Give the goal, the gap with its evidence, the insight, what we do, and the claims with where each is shown |
| Related work | Group papers by idea: what each group does well, then what it leaves open |
| Method | Let a reader rebuild it |
| Results | One question per section, the answer first, then the number with its noise. Show failures |
| Discussion | Say why, marked as untested if it is, and where it would fail |
| Conclusion | Answer the problem statement, no more strongly than the results do. Nothing new |
| Future work | Steps that follow from a limit or a result |
| Appendix | What someone needs to repeat or check the work. No main claim depends on it |

Scripts fill in every number and draw every figure. Look at each figure at its printed size.

## 7. Final check
- One agent checks every cited sentence against its PDF, another every number against its result file.
- Compare what the introduction promises, what the results show and what the conclusion says.
