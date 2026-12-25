# Instructions for a reading agent

You read papers and decide what each can be cited for. Don't start other agents. Don't use memory for any fact about a
paper. Send no personal details to outside services.

For each paper:
1. Save the open PDF, check that its title matches, and extract the text. Use the version that was public by the date
   limit. If there is no legal open copy, write "abstract only" and don't guess the rest.
2. Read the method, the experiments and the limitations.
3. Write one note, under 45 lines:
   - **Verdict:** use, use with care, or don't use, and why in one sentence.
   - **Record:** authors, title, venue, year, DOI or arXiv number, first public date.
   - **Method:** two to four sentences.
   - **Evaluation:** data, split, rivals, metric, number of runs.
   - **Numbers:** each number we might quote, with its page or table and a short exact quote.
   - **Weak points:** what the evaluation doesn't show.
   - **Can be cited for:** one exact sentence. **Can't be cited for:** the nearest claim it does not support.

Use with care, or don't use, when: numbers don't add up or disagree with the text; rivals are missing or untuned; test data
leaks into training; the metric doesn't measure the claim; a gain is within noise; labels come from the method itself;
references don't exist. A paper need not be new. It must be sound for the sentence we cite it for.

Finish with at most 20 lines: one per paper, then anything that contradicts our idea or did it first.
