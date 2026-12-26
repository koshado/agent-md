# Long text: reports, papers, theses

For running text longer than about a page. The rules in `SKILL.md` still hold, with these exceptions:
- The "short sentences" rule of `CLAUDE.md` does not apply here.
- "In order to" and "in terms of" are fine. So are robust, leverage, utilize, facilitate, simply, just and actually, as
  often as papers use them: each occurs in 20% to 57% of the papers below. The check counts them.
- The check below is a required second pass.

## What goes wrong
An agent writes one fact per sentence and leaves the reader to work out how the facts belong together. People put the
link into the text. The table compares a report drafted by an agent under the short-text rules with 184 robotics and
machine-learning papers and theses from 2013 to 2019, before chat models existed.

| Measure | Agent draft | Papers, middle | Papers, 5% to 95% |
|---|---|---|---|
| Sentences with no tie to the one before | 34% | 12% | 4 to 23% |
| Sentences opening with a linking word | 2% | 19% | 7 to 30% |
| Sentences opening with "The" or "A" | 41% | 18% | 8 to 31% |
| Sentences of 10 words or fewer | 25% | 10% | 3 to 24% |
| Words per sentence | 17 | 22 | 17 to 28 |
| "we" and "our", per 1000 words | 2 | 17 | 1 to 33 |
| "to", per 1000 words | 12 | 25 | 17 to 35 |
| "not", "no", "without" and the like, per 1000 words | 12 | 4 | 1 to 9 |
| "using", per 1000 words | 0 | 3 | 1 to 6 |

## How to write it
- **Join a fact to its reason.** If one fact is the purpose, reason, condition or result of the next, they share a
  sentence: to, since, as, because, so that, which, while, although, if.
- **Pick up the sentence before.** Repeat its key noun, refer back with "this error" or "these cells", or name the
  relation: However, In contrast, As a result, For example, First and Second. Use the same noun again instead of a
  synonym.
- **Stay with one thing for two to four sentences:** what it is, how it works, where it stops working, what that means
  here. In related work, do this for each group of papers instead of giving each paper one sentence.
- **Say who acted.** "We" for choices, assumptions and measurements, the passive where nobody needs to know.
- **Lead into tables and figures.** Say what the table compares, then what to see in it, then why it is so.
- **End a paragraph on what follows from it,** if the reader couldn't work it out alone. No aphorism, verdict, punch
  line, or sentence that explains the moral of a result just given.
- **Name the source.** The paper, dataset, version, equation or number itself, not "previous work", "recent advances" or
  "a public dataset".
- **Show the untidy parts.** Failed runs, mixed results and open questions belong in the text. Don't smooth them into
  one clean story.
- **Headings name the topic** ("Camera delay"), not the finding ("The camera is always late"). Turn rows of bold run-in
  headings into a few subsections with running text.
- **Write technical phrases the way people do:** "computed using", "based on", "the speed measured by the encoder"
  instead of "the speed that the encoder measured".
- **Mix the openings.** Subject, purpose, condition and linking word should all occur. Curing one habit easily makes the
  next: "To ..., we ..." in every paragraph, or "therefore" as the only link.
- **Don't invent a link.** If no relation between two facts is known, they belong in different places. Check the source
  before you write "because".

Before:
> The camera has a delay. We measured it with a flashing light. The delay is 40 ms. All stamps are shifted by it.

After:
> The images arrive with a delay, which has to be known before they can be combined with other sensors. To measure this
> delay, we recorded a flashing light and compared the images with the signal that drives it. The delay is 40 ms, and
> all time stamps are therefore shifted by this value.

More pairs, one habit each. The facts on the right come from the experiment or the cited paper; look them up, or cut the
sentence:

| Before | After |
|---|---|
| The filter reduces the drift by 18%, underscoring the importance of the sonar. | With the sonar, the filter drifts 18% less than without it. |
| Recent work has made great progress on this problem. | Lee et al. [4] remove the drift with loop closures, which need a place that the vehicle visits twice. |
| The method is fast, accurate and robust. | The method runs at 20 Hz, and its error stays below 0.3 m in all six dives. |
| The error grows in dive 3. This shows that good calibration is the foundation of reliable navigation. | The error grows in dive 3, where the camera had been remounted without a new calibration. |
| The network improves the result because it learns better features. | The network improves the result. We did not test which part of it is responsible. |

## Conference and journal papers
Follow the venue's template and author guide first. Then check what a reviewer looks for:
- **Introduction:** the problem, what existing methods can't do, what this paper does about it, and the contributions.
  Each contribution is a claim that a named section, table or figure supports.
- **Abstract:** the problem, the method, and the main result with its number and what it was compared with. Everything in
  it is also in the paper.
- **Related work:** grouped by approach, and each group ends on how this work differs. Cite only papers you have opened,
  and check that they say what the sentence claims.
- **Method:** enough for a reader to build it. Define each symbol once, at first use, and keep it.
- **Results:** the question each experiment answers, the baseline, the number of runs and the spread. "Significant" needs
  a test. Say where the method loses.
- **Limitations and conclusion:** the conditions that were not tested. No claim stronger than the results.
- **AI use:** look up what the venue asks authors to disclose about AI tools, and tell the user before submission.

## Check it
```
python3 <this folder>/scripts/prose_check.py chapters/*.tex
```
It reads `.tex`, `.md` and `.txt`, needs only Python, and gives the same result every time. Pass all files of one text
together, because the common words and stock phrases are counted over all of them. For each file it prints 21 measures
against the papers and the lines to rework. After the files it lists the stock phrases ("delve", "play a role", lists of
three) that the text uses more than papers do, with the line where each sentence starts.

1. Write the whole chapter, then run it. Rework the listed places first, then the measures marked `!`.
2. Rework by meaning. Rewrite the paragraph instead of putting a linking word in front of a sentence. For a stock
   phrase, say what happened instead of picking a synonym. A literal use stays ("elevate the arm").
3. Stop when each file, the common words and the stock phrases are within the number of misses that 95% of the papers
   stay within. Papers miss one measure on
   average, so a last `!` is normal.
4. When you reword an existing text, keep a copy and compare numbers, citations, labels and equations with it by script.
5. Read the result once from start to end. The check knows how sentences are joined, not whether they are true or worth
   reading.

The result says that the text is built like the papers. It doesn't show who wrote it, and it doesn't predict what an AI
detector says.

To match another kind of text, make a profile from texts that people wrote, one file or folder per document, and pass it
with `--profile`. It takes at least 20 passages of 120 sentences, counted within each document, so about 55,000 words of
long documents and more of short ones:
```
python3 <this folder>/scripts/prose_check.py --learn my_texts/ --out my_profile.json
```
`papers.json` was made this way from the first arXiv versions of the papers it lists. A profile made before the phrase
check existed still works, but the phrases are skipped until it is made again.
