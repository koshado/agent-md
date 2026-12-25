# Interview for an autonomous run

Don't ask again what the request already answers. Put it in the brief's fixed-words table, next to what your look found:
dataset, sensor model, numbers. Where the two differ, that is your first question.

## Must ask: only the user can answer
1. **Fixed words.** Show the table of robot, sensors, computer, methods and anything else the request names. Which are
   fixed, what may replace each, and what is ruled out? If your look found earlier work of theirs on this topic, may the
   run open it?
2. **Question.** In one sentence, what should the work answer, and which larger goal does it serve? If someone has
   already published it, should the run test it on new data, or propose a narrower question and wait for your yes?
3. **Kind of result.** A new method, a careful measurement, or a working system? Which comes first if new and solid
   conflict?
4. **If your method loses** to a simpler one: say so in the paper, add another method beside
   yours, or stop and ask?
5. **Evidence.** Does simulated data count, and for which claims? Can you sign in to datasets that need an account?
6. **Purpose.** Who will read it, and will it be submitted anywhere? Under whose name, and what are the rules on AI help?
   How should the paper describe its dates and Claude's part?
7. **Failure.** What would make you throw the result away, even if the work is correct? Is there a claim you don't want
   made?
8. **Limits.** Total download, and whether the connection is metered. GPU hours, and whether the run may do full training
   itself. Share of the usage limit, finish date, and what else needs the PC.
9. **When you're away.** Which rows of "what may change" may the run decide with its own pick? The rest will wait.

## Propose in the brief, and let the user correct
These don't go in the first message, unless one of them conflicts with the request.

10. Folders and earlier work it may read, and those it must not open. List them by path.
11. Datasets, with size, licence and login.
12. Rivals in the comparison, including the simplest that could work.
13. The main metric, and the smallest difference that would matter in practice.
14. Sources: date limit, preprints or not, papers the user considers essential, and how many to read in full.
15. Format: length, template, sections, citation style, rules for figures.
16. What comes with the paper: code, tests, result files, a git repository.
17. Checkpoints and updates. Default: stop after the plan and after the first main results.

## Before you write the brief
- Look for answers that pull against each other, such as a new method with no training allowed, or a small onboard computer
  with a large model. Name the conflict and ask which side gives way.
- Turn vague words into something checkable. "Good quality" becomes two or three papers the user admires, and what
  makes each one good.
