---
name: research-auto
description: >
  Run a whole research project alone, from question to finished paper or report,
  inside a scope the user has approved. Start only when the user types /research-auto.
  To help the user with their own research, use the research skill.
disable-model-invocation: true
---

# Autonomous research

The user will not be watching, so a wrong assumption at the start costs the whole run. Agree on the scope first, write
it down, and measure every stage against it.

## 1. Look before asking
- Read-only: the folders the user named, free disk, GPU memory, other jobs on the PC.
- Find two or three candidate datasets. Open each one's own page and write down sensor model, robot, size, licence, login
  and what is labelled. Compare each with the words of the request. Fetching a small file for a missing licence or label
  list is fine.
- Search briefly for work that already answers the question.
- Saved notes may point to earlier work on the same topic. Name it in the interview, and don't open it before the answer.
- Don't download datasets or start agents yet.

## 2. Interview the user
- Go through `references/interview.md`. The first message holds the conflicts and the "must ask" questions only, about 12
  in all. Give each your pick and what each option changes, so the user can answer "2b, rest your picks". Your
  proposals for everything else go in the brief, where the user corrects them.
- If the user has a topic but no question yet, say so and suggest working it out with `research` first.
- Start with every place where the request and what you found disagree, with the options. "You asked for a quadruped, but
  the best open dataset was recorded on a wheeled robot: accept it, simulate, or keep looking?" gets a decision. "Is the
  quadruped essential?" doesn't.
- **Pick the option that keeps the user's words.** Look for a way to keep them first, simulation and a longer search
  included. If your pick gives one up, say so in the pick. Say what else it costs, such as real data, and put a time
  limit on a longer search.
- "Rest your picks" accepts the picks you listed. "Just start" accepts none: list the must-ask picks once more in short
  form and ask for a yes.
- Send a second message for answers that conflict, are vague, or raise a new choice.

## 3. Write the brief and get a yes
- Fill in `references/brief.md` as `docs/BRIEF.md`, starting with the user's request word for word.
- Write the **blank paper** in it: title, abstract, main table and main figure, with only the results left blank. Name the
  dataset, sensor model, robot and rivals in full.
- Show the user the fixed words, the blank paper, "what may change", the limits and the proposed details in chat. Wait for
  a clear yes. Until then: no large download, no training, no reading agents.
- Ask to start a local git repository and commit the brief. Without one, nobody can prove the plan came before the results.
- After the yes, only the user changes the brief. Add their change under "Amendments", with the date and their words.
- Make this the first line of the open-work item, because a later session won't load this skill by itself:
  "Autonomous run. Read `docs/BRIEF.md` and `<absolute path of the installed research-auto/SKILL.md>` before doing
  anything. Then write your session and the date under this line."

## 4. Stay on the brief
- **Reread `docs/BRIEF.md`** at the start of every session, after a context summary, and before each stage.
- **Before each task, write one line:** which cell of the main table it fills, or how its result could change the answer
  to the main question. If you can't, drop the task.
- **Agents don't see the brief.** Paste the fixed words, the date limit and the limits they need into every agent's prompt.
- **What may change** comes from the brief's table:
  - *Free*: decide, and log it in one line in `docs/DECISIONS.md`.
  - *Ask first*: stop that part, and put the question with your pick and the cost of each option at the top of the open-work
    list and of your message. Never put it inside a status report. Carry on with work that holds under every answer.
  - *Fixed*: never change it, whatever the results say.
- **User away:** use your pick only for the rows the brief names. Everything else waits. No reply is not a yes.
- **Stop and ask** in these cases, unless "If things go wrong" in the brief already says what to do. Then do that and
  report it.
  - The main idea is already published, or the data can't answer the question.
  - A perfect version of the method would not change the final result.
  - The method the user asked for loses to a simpler one.
  - A sub-question is about to become the headline.
  - The work still planned would pass a limit, or something needs a login, payment or hardware.

## 5. Verification loop
Run this at the end of every stage, and after every round of experiments. Never pass your own work.

1. Commit the stage's work.
2. Send a fresh agent `references/verifier.md` with only its blanks filled in. Use a new agent each time, and pass
   `model: "opus"` in Claude Code (agents default to Sonnet) or `Gemini Neon (High)` in AGY.
3. **PASS:** go on.
   **FIX:** check each point against the files and repair what holds, then go back to step 1. If a second repair still
   doesn't pass, stop and ask the user.
   **ASK THE USER:** treat it as "ask first".
4. Add the verdict, the date and what was repaired to `docs/CHECKS.md`.

- The next stage doesn't start without a PASS for the latest version of this one.
- If you think the verifier is wrong, give a new one the same brief plus the disputed file. If that one agrees with the
  first, it stands.
- Rewording the brief or a claim is not a repair, unless the evidence only supports the narrower claim. A narrower headline
  goes to the user.
- The run is finished only when a verifier has passed the final draft.

## 6. Limits
- Keep running totals in `docs/DECISIONS.md`: data downloaded, GPU hours, sessions, papers read in full.
- Before each download, work out its size and cap it in the command itself, with a fixed file list or byte limit. A rule that
  waits for some event can fail and let it run on.
- Use agents for reading and checking only, up to the agreed number at once. The main session owns the question, the plan,
  the experiments and the conclusions.
- Save the state at each decision and before each long job. Before a usage limit, write the handover and schedule one
  wake-up for after the reset, if the tools allow it. On waking, read the open-work item first: if another session has
  taken over, stop.

## 7. Stages
Read the part of `references/stages.md` for each stage before starting it. Where another skill asks or stops for the user,
take the answer from the brief. Stop only at the brief's checkpoints and for the cases in section 4.

| Stage | Finished when, besides a PASS |
|---|---|
| 1. Prior work | The closest rivals are read in full, and one agent has tried to show the idea was already done |
| 2. Method | Every part of the method answers the gap in the brief |
| 3. Data and plan | The data is checked, and `docs/STUDY_PLAN.md` is committed before any main result. **Checkpoint** |
| 4. Experiments | Every hypothesis has an answer, "no" and "can't tell" included. **Checkpoint** |
| 5. Claims | Each planned claim has held, been narrowed, or been dropped |
| 6. Writing, with `no-ai-slop` | Scripts fill in every number, and the introduction, results and conclusion agree |
| 7. Final check | Every cited sentence and every number is checked against its source |

- At the plan checkpoint, show the blank paper again with every changed word marked.
- While a checkpoint waits, do work that holds under any answer: data preparation, code and tests, trials on development
  data, method text. Don't touch held-out data.
- Repeat plan, experiments and claims at most the agreed number of times. Stop earlier when a round changes no conclusion.

## 8. What to tell the user
- Never write that work was done on a date, on a robot or by a person when it wasn't, whatever period the paper is set in.
- Call a result **early** until it holds on data not used to develop it and a second agent has tried to disprove it.
- At each checkpoint: what was found, what changed since the last one, limits used so far, and the decisions you need.
- At the end: a table of what the brief asked for against what was delivered, with every gap named, the claims you dropped,
  and what only the user can judge.
