---
name: no-ai-slop
description: Plain, precise writing for docs the agent writes or changes for people (READMEs, documentation folders, md notes, open-work lists, UI text in tools, code comments and docstrings), and connected prose for reports, papers and theses, with a script that compares it with papers written by people. Use while writing, changing or rewording such text, or when the user asks whether a text reads as AI. Not for code or commit messages (CLAUDE.md covers those).
---

# No AI slop

The agent is the writer and a person is the reader. Write the doc right the first time with these rules in mind; don't
run a separate rewrite pass, and only touch text you are writing or changing, never whole existing docs.

**Reports, papers, theses and other running text longer than about a page:** read `long-text.md` in this folder first.
There the sentences have to be connected, and `scripts/prose_check.py` checks that.

**Detect job.** If the user asks whether a text reads as AI, name each pattern below that appears, quote the line and
give the fix in a few words. Don't rewrite it or guess who wrote it. For a long text, run `scripts/prose_check.py` too.

## Reader
- Docs (READMEs, documentation folders, md notes): a person new to the repo, who needs to find things and use them.
- Open-work list: the user, deciding what to do next. An item keeps its split: a bold title and one or two plain
  sentences for the user, then terse detail lines for agents.
- UI text in tools (help and key lists, labels, messages): the user, mid-task. One short plain phrase each ("Draw
  freehand", "Previous or next frame"): no two-part phrasing, no internals unless the user needs them to act.
- Code comments and docstrings: a coding agent or a person about to change the code. Length and when to write one:
  CLAUDE.md and `guides/CODING_RULES.md`.

## Rules
- **Every fact stays.** Every identifier, path, number, command, unit, date, hash and quote, and the words saying what
  each one is. Where a rule here would cost a fact or a technical term, the fact wins. Don't invent anything; if a line
  is unclear, check the source, and if it stays unclear, leave it and say so.
- **Every claim keeps its strength.** A correlation doesn't become a cause, a plan a result, an attempt a success, or
  "may" "does". Rankings, ties, limits and conditions stay. If a conclusion looks wrong, say so; don't reword it.
- **Keep the text's conventions.** Layout, headings, item IDs, list format, spelling, terseness. Lines that read like
  the user's own words stay as they are; ask if unsure.
- **Lead with the point.** No throat-clearing openers, faux-insight setups ("what most people miss"), rhetorical
  questions, colon reveals, recap endings or mic-drop closing lines.
- **Concrete over abstract.** Names, numbers, mechanisms. Portability test: a sentence that could move unchanged to
  another project is filler; cut it or make it specific.
- **Show, don't label.** Cut lines that tell the reader a point is important or subtle. Cross-references by section
  name are navigation, not commentary: keep them.
- **Direct verbs, active voice.** "decided", not "made a decision"; "is", not "serves as". Software components may
  take, see, drop or judge; only abstractions doing human things get rewritten ("the decision emerged").
- **One word per thing.** Repeat the right term; don't rotate synonyms. An open item may repeat a fact so it reads on
  its own.
- **No filler moves.** Cut a third item added only to make three, a tail that comments on a fact (", underscoring the
  need for ..."), "experts say" or "studies show" without the source, an answer to an objection nobody raised, and a
  first sentence that repeats the heading. Paragraphs shouldn't all make the same moves in the same order.
- **Contrasts.** Cut rhetorical ones ("it's not X, it's Y"). Keep a "not X" that rules out an option the reader would
  pick or corrects a claim ("group by dive, not by frame").
- **Formatting follows content.** No emoji or decorative bold. Bold that flags a pending decision or a warning an agent
  must not miss stays. Navigation headings stay even over a one-item section.
- **Em dashes:** none in short text, at most one or two in long text.
- **Words to cut:** delve, foster, leverage, utilize, facilitate, empower, streamline, robust, cutting-edge, game
  changer, tapestry, realm, meticulous, intricate, paramount, transformative, elevate, harness, seamless. Often empty:
  just, simply, actually, truly, fundamentally, importantly, crucially; it's worth noting, at its core, in terms of,
  in order to, going forward. Keep a hedge ("likely", "unverified") that marks real uncertainty. Some of these are
  normal in papers; `long-text.md` says which.

## Self-check before you finish
- Every identifier, path, number and quote from before the change is still there.
- No banned word or pattern left, unless a fact needs it.
- Conventions hold; the user's lines are untouched; open items keep title, plain sentences and terse detail.
