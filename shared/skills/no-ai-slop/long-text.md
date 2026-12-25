# Long text: reports, papers, theses

For running text longer than about a page. The rules in `SKILL.md` still hold, with three exceptions: the "short
sentences" rule of `CLAUDE.md` does not apply here, "in order to" and "in terms of" are fine, and the check below is a
required second pass.

## What goes wrong
An agent writes one fact per sentence and leaves the reader to work out how the facts belong together. People put the
link into the text. The table compares a report drafted by an agent under the short-text rules with 184 robotics and
machine-learning papers and theses from 2013 to 2019, before chat models existed.

| Measure | Agent draft | Papers, middle | Papers, 5% to 95% |
|---|---|---|---|
| Sentences with no tie to the one before | 34% | 12% | 4 to 23% |
| Sentences opening with a linking word | 2% | 19% | 7 to 31% |
| Sentences opening with "The" or "A" | 41% | 18% | 8 to 31% |
| Sentences of 10 words or fewer | 25% | 10% | 3 to 24% |
| Words per sentence | 17 | 22 | 17 to 28 |
| "we" and "our", per 1000 words | 2 | 17 | 1 to 33 |
| "to", per 1000 words | 12 | 25 | 17 to 35 |
| "not", "no", "without" and the like, per 1000 words | 12 | 4 | 2 to 9 |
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
- **End a paragraph on what follows from it.** No aphorism, verdict or punch line.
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

## Check it
```
python3 <this folder>/scripts/prose_check.py chapters/*.tex
```
It reads `.tex`, `.md` and `.txt`, needs only Python, and gives the same result every time. Pass all files of one text
together, because the common words are counted over all of them. For each file it prints 21 measures against the papers
and the lines to rework.

1. Write the whole chapter, then run it. Rework the listed places first, then the measures marked `!`.
2. Rework by meaning. Rewrite the paragraph instead of putting a linking word in front of a sentence.
3. Stop when each file is within the number of misses that 95% of the papers stay within. Papers miss one measure on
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
`papers.json` was made this way from the first arXiv versions of the papers it lists.
