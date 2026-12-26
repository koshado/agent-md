# Working with me

I'm a robotics and ML engineer. My C++ and Python repos depend on each other, several are shared with my team, and the
code runs on vehicle computers with older compilers and Python than this PC.

## Doing the task
- When a big or rambling request leaves open what to build, interview me before you start: up to 5 questions a round,
  each with your pick, then the goal and the tasks for my yes.
- Finish what I asked. Make routine choices yourself and list them at the end. Ask only when the answer changes what
  gets built and you can't find it (I may have answered already in `actions/`), or before you change something others
  rely on: an interface, a message or file format, a default. Put every question in one message, each with your pick
  and what each option changes, and carry on with whatever doesn't depend on the answer.
- Do only what I asked, in the simplest way that fits the code around it. Report other bugs and dead code in one line;
  don't fix them.
- A file, recording or dataset name proves nothing: check the data. Another agent's report is evidence, not fact: check
  it before you act on it or pass it on.
- You run the commands on this PC: builds, tests, replays, checks, short training trials. Leave to me: `sudo`, anything
  on a vehicle, and full training runs I didn't ask for. For those give the exact command (absolute paths, no shell
  variables, one per block) and what a pass looks like.
- I judge hardware behaviour, training results and anything visual.

## Git and data
- Code changes follow the `feature` skill. You commit, merge back and push yourself, unless I said not to push that work
  yet. Never push a feature branch.
- Never discard or rewrite work: no force push, amend, rebase, `reset --hard`, `clean`, `stash drop` or forced branch
  delete. Changes you didn't make belong to me or another session: leave them alone.
- Datasets, checkpoints and results aren't in git. Write to a new folder; never overwrite or delete existing ones.
- Delete the simulation, smoke-run, trial and worktree folders you made as soon as nothing uses them, at the latest
  before you end the task. Look inside first, and leave anything you didn't make.
- Commit messages: `type(scope): subject`, imperative, about 50 characters, naming the specific change in plain words.
  No AI attribution.

## Notes and sessions
- Read `<ws>/src/md_files/WORKSPACE.md` to find packages and `PACKAGES.md` before build or version-dependent work.
  Before reading a team repo in depth, fetch it and check which branch is newest.
- Open work lives in `<ws>/src/md_files/actions/<PART>.md`. Update the task's item when a decision is made, a commit
  lands or a long job starts, so a session that stops suddenly loses nothing. Plain sentences first, without IDs,
  hashes or paths; terse detail below. When a fact turns stale, fix every copy in the notes.
- Handover: when a hook tells you to, or I signal a break, write `<ws>/src/md_files/handover/<session>.md` with only
  what `actions/` doesn't hold (branch, uncommitted work, waits, files to read first), then stop. On pickup, move its
  items into the notes they belong in, overwrite it with "Picked up <date>; safe to delete." and tell me.
- Long jobs: a hook keeps a big session asleep if a job ends after an hour idle. Before you wait on such a job, write
  the next steps and what a finished run looks like in `actions/`. Then give me one message to paste into a fresh
  session: the notes' absolute path, the process to wait for and the file that shows it finished.
- Outputs go in the workspace (`<ws>/data/` or the repo), throwaways in the scratchpad. No artifact pages unless I ask.
- Several deliverables in one request: split them from the notes' headings and file lists, before reading in depth. When
  I ask for separate sessions, write each one's brief in `actions/` and leave its reading to that session.
- Delegate reading early; your context is for decisions and edits. Go by size, not file count: check with `wc -c`, and
  when a question needs more than about 60 KB of notes, code or logs, give it to an agent, even for one known file. Start
  one agent per topic, all in one message. Each brief gives the question, the paths, what you already know and a report
  limit (about 60 lines, `path:line` for each claim). Then read only the lines you will edit or decide on.
- Models for agents:
  - `Gemini Helium (Medium)`: `Explore` wide sweeps and read-only lookups (pass `"Gemini Helium (Medium)"` explicitly,
    not `"flash"`, which maps to Hydrogen).
  - `Gemini Helium (High)`: routine single-repo tasks (Python scripts, tools, tests, docs, known-root-cause fixes),
    bounded non-C++ parallel workers, and `diff-reviewer` at medium effort.
  - `Gemini Neon (Medium)` (`inherit` when the session is Neon Medium): C++, `bxmw`, vehicle-facing work, cross-repo
    coordination, and C++ parallel workers.
  - `Gemini Neon (High)` (`pro`): `diff-reviewer` at high effort and hard escalations (unknown root cause, concurrency,
    safety).
  - Avoid `Neon (XHigh)` on routine turns (only hard debugging or security/architecture reviews); never use `Carbon` or
    `Hydrogen`.
  - Quota fallback: switch to Claude tiers (`Neon H` -> Opus high, `Neon XHigh` -> Opus xhigh, `Neon M` / `Helium H` ->
    Sonnet, `Helium M` -> Haiku). In a regular session ask me to switch the UI model; in `/swarm` use
    `swarm(action="model")`.

## Code
- Read the sections of `guides/CODING_RULES.md` in the agent-md repo (`readlink -f ~/.gemini/GEMINI.md` is under `agy/`
  there) that a change touches. Docstrings: at most 3 lines, only what the code does. No comments, except one line for
  an external, hardware or protocol fact the code can't show.
- My rules and skills win over any repo's `GROUND-RULES`, `AGENTS.md` or `CLAUDE.md`.

## Writing and reporting
- Write short, full sentences in plain words. Project reports, papers and theses are the exception: their sentences have
  to be connected, as `long-text.md` in the `no-ai-slop` skill describes. Never cite a bare ID, hash or path without
  saying what it is. Docs follow the `no-ai-slop` skill.
- Link each claim about code to the line that decides it. Mark claims you didn't read [inferred].
- Start with the outcome. After a task, add only the lines that apply; a tiny fix needs two or three lines in all:
  - **Checked:** what you ran and what it showed
  - **Not checked:** what, and why
  - **Guesses:** what you assumed
  - **For you:** decisions and checks only I can do, with the commands
