import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import prose_check as pc

CONNECTED = """We build a height map from the scans of the robot, since the planner needs the shape of the ground
around it. To keep the map small, we store one height in each cell, and the height is updated
whenever a new scan arrives. However, the scans contain noise, which means that a single height can
be wrong by several centimetres. For this reason, we also store the variance of the height, so that
the planner can judge how far the map can be trusted. As a result, the planner avoids cells with a
large variance if there is a path through cells that are known better."""
CHOPPY = """The map stores heights. Each cell has one value. Scans arrive at ten hertz. Noise is present. The
feet touch ground. Batteries drain quickly. A planner searches paths. Wheels are not used. Legs step
over edges. Cameras were removed."""


class ReadTests(unittest.TestCase):
    def blocks(self, text, suffix=".tex"):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a" + suffix)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return pc.read(path)

    def sentences(self, text, suffix=".tex"):
        return [s.text for b in self.blocks(text, suffix) for s in b.sentences]

    def test_formula_stays_inside_its_sentence(self):
        text = "The error is\n\\begin{equation}\ne = a - b ,\n\\end{equation}\nwhere $a$ is the height. It is small.\n"
        self.assertEqual(self.sentences(text), ["The error is Mth where Mth is the height.", "It is small."])

    def test_full_stop_in_a_formula_ends_the_sentence(self):
        text = "The error is\n\\begin{equation}\ne = a . \\label{eq:e}\n\\end{equation}\nThe map is small.\n"
        self.assertEqual(self.sentences(text), ["The error is Mth.", "The map is small."])

    def test_floats_headings_comments_and_citations_are_left_out(self):
        text = ("\\section{A heading. With two parts}\n% a comment line. Ignored.\n"
                "We use a map~\\citep{a,b} of \\SI{5}{cm} cells. % why\n"
                "\\begin{table}\n\\caption{Not prose. At all.}\n\\end{table}\n"
                "As \\citet{c} show in Fig.~\\ref{f}, it works.\n")
        self.assertEqual(self.sentences(text),
                         ["We use a map of 5 units cells.", "As Author show in Fig. 1, it works."])

    def test_removed_commands_leave_the_space_after_them(self):
        self.assertEqual(self.sentences("the robot\\footnote{A legged one.} walks"), ["the robot walks"])
        self.assertEqual(self.sentences("It ends.\\footnote{Note.} The next starts."), ["It ends.", "The next starts."])
        self.assertEqual(len(self.blocks("It ends.\\footnote{Note.}\n\nNew paragraph.")), 2)

    def test_links_and_line_breaks_keep_the_text_around_them(self):
        for text, expected in (
                ("We use \\href{https://x.org}{the toolbox} here.", ["We use the toolbox here."]),
                ("A\\footnote{See \\url{http://x/a%20b}.} map. More here.", ["A map.", "More here."])):
            self.assertEqual(self.sentences(text), expected)
        self.assertEqual(self.sentences("One line.\\\\[2pt] More prose. \\[ x=1 \\] End here."),
                         ["One line.", "More prose.", "Mth End here."])

    def test_abbreviations_and_decimals_do_not_split(self):
        self.assertEqual(len(self.sentences("Smith et al. Report 0.5 m, i.e. A step. See Fig. 3 for it.", ".txt")), 2)

    def test_line_numbers_survive_removed_text(self):
        text = ("First here.\n% comment\nSecond here.\n\n\\begin{figure}\nx\n\\end{figure}\n\n"
                "Third\n\\begin{align}\na\n\\end{align}\nhere. Fourth here.\n")
        self.assertEqual([s.line for b in self.blocks(text) for s in b.sentences], [1, 3, 9, 13])

    def test_comments_in_removed_text_count_as_lines(self):
        line = lambda text: self.blocks(text)[-1].sentences[-1].line
        self.assertEqual(line("\\documentclass{a}\n% c\n% d\n\\begin{document}\nHello there.\n"), 5)
        self.assertEqual(line("\\begin{figure}\n% c\nx\n\\end{figure}\n\nHello there.\n"), 6)
        self.assertEqual(line("It is\n\\begin{align}\n% c\na .\n\\end{align}\nHello there.\n"), 6)

    def test_appendix_is_read(self):
        self.assertEqual(self.sentences("\\appendix\n\\chapter{More}\nHello there.\n"), ["Hello there."])

    def test_appendix_after_the_references_is_read(self):
        for references in ("\\bibliographystyle{plain}\n\\bibliography{refs}", "\\printbibliography[heading=none]",
                           "\\begin{thebibliography}{9}\n\\bibitem{a} A. Author. A title.\n\\end{thebibliography}"):
            text = ("\\begin{document}\nMain text.\n%s\n\\appendix\nMore text.\n\\end{document}\nNot read.\n"
                    % references)
            self.assertEqual(self.sentences(text), ["Main text.", "More text."])
            self.assertEqual(self.blocks(text)[-1].sentences[-1].line, text[:text.index("More")].count("\n") + 1)

    def test_list_items_are_not_running_text(self):
        text = "Before it.\n\\begin{itemize}\n\\item One thing.\n\\item Another.\n\\end{itemize}\nAfter it.\n"
        self.assertEqual([b.kind for b in self.blocks(text)], ["text", "item", "item", "text"])

    def test_markdown_code_tables_and_headings_are_left_out(self):
        text = ("# Title here\n\nWe run `x.py` on [the map](a.md).\n\n```\ncode. More code.\n```\n\n"
                "| a | b |\n|---|---|\n\n- An item.\n")
        self.assertEqual([(b.kind, b.sentences[0].text) for b in self.blocks(text, ".md")],
                         [("text", "We run Mac on the map."), ("item", "An item.")])

    def test_markdown_formulas_citations_emphasis_and_quotes(self):
        text = ("It is $x_i$ small. $h$ is high [@smith2019]. *Sparse* maps help. It costs $5 or $6.\n\n"
                "$$\ne = a\n$$\n\n> One.\n> Two.\n")
        self.assertEqual(self.sentences(text, ".md"), ["It is Mth small.", "Mth is high.", "Sparse maps help.",
                                                      "It costs $5 or $6.", "One.", "Two."])

    def test_dollar_signs_in_inline_code_are_no_formula(self):
        self.assertEqual(self.sentences("Set `$HOME` and run `$ROS_ROOT` now.", ".md"), ["Set Mac and run Mac now."])
        self.assertEqual(self.sentences("Type `$$` first. Then $x$ and `$$` again.", ".md"),
                         ["Type Mac first.", "Then Mth and Mac again."])

    def test_wrapped_markdown_citations_and_links_count_as_lines(self):
        for text in ("It works [@a;\n@b] well.\n\nThird here.", "See [the map](a.md\n'Title') now.\n\nThird here.",
                     "See [the\nmap](a.md) now.\n\nThird here."):
            self.assertEqual([s.line for b in self.blocks(text, ".md") for s in b.sentences], [1, 4])

    def test_a_formula_or_code_alone_is_no_sentence(self):
        text = "It is small.\n\n$$\ne = a\n$$\n\n`x.py`\n\nIt grows. $$b = a.$$ It ends."
        self.assertEqual(self.sentences(text, ".md"), ["It is small.", "It grows.", "It ends."])
        self.assertEqual(self.sentences("It is small.\n\n\\[ e = a \\]\n\n\\mymacro\n\nIt grows."),
                         ["It is small.", "It grows."])


class MeasureTests(unittest.TestCase):
    def test_values_counted_by_hand(self):
        first = ("The map is small. The map is not large, and not flat. However, this error grows: it grows fast, "
                 "making the map wrong, during long walks over ground that nobody has ever seen or measured in any "
                 "earlier field study of walking robots. Is this bad? We like to walk \u2014 daily.")
        second = "To walk, the robot steps. Nobody helps. Robots walk in rain when people stay at home all day."
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(first + "\n\n" + second)
            values = pc.measure(pc.running_text(path))
        words, sentences, pairs = 69, 8, 6
        expected = {"words": words / sentences, "short": 600 / sentences, "long": 100 / sentences,
                    "short_pairs": 400 / pairs, "bare": 300 / sentences, "loose": 300 / pairs,
                    "links": 100 / sentences, "fronts": 100 / sentences, "the": 200 / sentences,
                    "repeats": 100 / pairs, "we": 1000 / words, "to": 2000 / words, "this": 2000 / words,
                    "negation": 2000 / words, "contrast": 1000 / words, "paragraph": words / 2, "closer": 50,
                    "tail": 1000 / words, "question": 1000 / words, "colon": 1000 / words, "dash": 1000 / words}
        self.assertEqual({k: round(v, 3) for k, v in values.items()}, {k: round(v, 3) for k, v in expected.items()})

    def test_results_refer_back_as_a_noun_only(self):
        rate = lambda t: pc.measure([pc.Block("text", [pc.Sentence(t, pc.WORD.findall(t), 1)])])["this"]
        self.assertEqual(rate("These results show a gain."), 200)
        self.assertEqual(rate("This results in a gain."), 0)

    def test_plural_and_singular_are_one_word(self):
        self.assertFalse(self.loose("We train one class.", "Larger classes need data."))
        self.assertFalse(self.loose("The process ends.", "Longer processes fail."))

    def loose(self, before, after):
        make = lambda t: pc.Sentence(t, pc.WORD.findall(t), 1)
        return pc.is_loose(make(before), make(after))

    def test_ties_between_sentences(self):
        first = "The robot stores one height in each cell."
        self.assertTrue(self.loose(first, "Batteries drain quickly."))
        self.assertFalse(self.loose(first, "These values change with time."))
        self.assertFalse(self.loose(first, "However, batteries drain quickly."))
        self.assertFalse(self.loose(first, "As a result, batteries drain quickly."))
        self.assertFalse(self.loose(first, "Larger cells drain batteries."))

    def test_shared_function_words_are_no_tie(self):
        self.assertTrue(self.loose("The planner is in the building.", "The feet are on the ground."))


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.shipped = os.path.join(os.path.dirname(pc.__file__), "papers.json")

    def path(self, name, text):
        p = os.path.join(self.dir.name, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pc.main(list(args))
        return code, out.getvalue()

    def test_shipped_profile_covers_every_measure_and_word(self):
        with open(self.shipped, encoding="utf-8") as f:
            profile = json.load(f)
        for size in map(str, pc.SIZES):
            self.assertEqual(set(profile["ranges"][size]), {m.key for m in pc.MEASURES})
            self.assertIsInstance(profile["flags"][size], int)
        self.assertEqual(set(profile["words"]), set(pc.HABITS))
        self.assertGreater(len(profile["documents"]), 150)

    def test_choppy_text_fails_and_its_places_are_named(self):
        code, out = self.run_main(self.path("a.txt", "\n\n".join([CHOPPY] * 6)))
        self.assertEqual(code, 1)
        for words in ("! words per sentence", "! sentences with no tie to the one before",
                      "a.txt:1: 10 short sentences in a row", "a.txt:2: no tie to the sentence before"):
            self.assertIn(words, out)

    def test_connected_text_is_not_flagged_for_short_or_loose_sentences(self):
        _, out = self.run_main(self.path("a.txt", "\n\n".join([CONNECTED] * 9)))
        for words in ("! words per sentence", "! sentences of 10 words", "! sentences with no tie",
                      "! sentences without a comma"):
            self.assertNotIn(words, out)
        self.assertIn("0 places to rework", out)

    def test_list_items_do_not_count(self):
        items = "\n".join(f"- Item {n} is short." for n in range(200))
        _, out = self.run_main(self.path("a.md", "\n\n".join([CONNECTED] * 9) + "\n\n" + items + "\n"))
        self.assertIn("a.md: 45 sentences", out)
        self.assertNotIn("! words per sentence", out)

    def test_overcorrection_is_flagged(self):
        text = " ".join(["To plan a path over the ground, we use the height map of the robot and its variance."] * 45)
        _, out = self.run_main(self.path("a.txt", text))
        self.assertIn("! sentences opening with a purpose, condition or place", out)

    def test_word_habits_are_counted_over_all_files(self):
        half = " ".join(["The planner therefore searches the grid, and the path is therefore short in most maps."] * 25)
        _, out = self.run_main(self.path("a.txt", half), self.path("b.txt", half))
        self.assertEqual(out.count("common words over all files"), 1)
        self.assertRegex(out, r"too often \(papers at most\): .*therefore \d")

    def test_learned_profile_is_used(self):
        document = lambda n: "\n\n".join(f"Map {n} part {k} stores heights. {CHOPPY}" for k in range(13))
        for n in range(24):
            name = f"doc{n}.md" if n % 2 else os.path.join(f"doc{n}", "main.tex")
            self.path(os.path.join("own", name), document(n))
        profile = os.path.join(self.dir.name, "own.json")
        self.assertEqual(self.run_main("--learn", os.path.join(self.dir.name, "own"), "--out", profile)[0], 0)
        text = self.path("a.txt", document(99))
        self.assertIn("! words per sentence", self.run_main(text)[1])
        code, out = self.run_main(text, "--profile", profile)
        self.assertNotIn("  ! ", out)
        self.assertEqual(code, 0)

    def test_word_limit_counts_as_printed(self):
        profile = {"words": {w: [0.0, 0.0, 0.0] for w in pc.HABITS}, "word_flags": 2}
        blocks = lambda words: [pc.Block("text", [pc.Sentence(" ".join(words), words * 5, 1)])]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertTrue(pc.report_words(blocks(["the", "of", "map"]), profile))
            self.assertFalse(pc.report_words(blocks(["the", "of", "in", "map"]), profile))
        self.assertIn("2 outside the papers' range (95% of papers have 2 or fewer)", out.getvalue())

    def test_shipped_profile_covers_every_phrase(self):
        with open(self.shipped, encoding="utf-8") as f:
            profile = json.load(f)
        self.assertEqual(set(profile["phrases"]), set(pc.PHRASES))
        self.assertIsInstance(profile["phrase_flags"], int)

    def test_stock_phrases_fail_and_their_lines_are_named(self):
        stock = ("To delve into the map, we use a seamless and meticulous planner, which plays a pivotal role.\n"
                 "However, this planner is transformative, since it empowers the robot.")
        clean = self.path("a.txt", "\n\n".join([CONNECTED] * 9))
        code, out = self.run_main(clean, self.path("b.txt", stock))
        self.assertEqual(code, 1)
        self.assertRegex(out, r"  delve: 1, papers of this length at most 0\.0: \S*b\.txt:1\n")
        self.assertRegex(out, r"  transformative: 1, .*b\.txt:2\n")
        self.assertIn("stock phrases over all files: 0 above", self.run_main(clean)[1])

    def test_phrases_that_papers_use_are_flagged_only_when_overused(self):
        ranges = {**{k: [0.0, 0.0, 0.0] for k in pc.PHRASES}, "robust": [0.0, 0.0, 2.0]}
        def over(text, total):
            sentence = pc.Sentence(text, ["word"] * total, 1)
            return pc.stock(*pc.phrase_uses([pc.Block("text", [sentence])]), ranges)
        self.assertEqual(over("robust robust", 100), [])
        self.assertEqual(over("robust robustly robustness", 100), ["robust"])
        self.assertEqual(over("robust robust robust", 1500), [])
        self.assertEqual(over("We delve.", 9000), ["delve"])

    def test_phrases_match_what_their_label_says(self):
        for label, text, count in (
                ("it is not X, it is Y", "It is not a filter, it is a map.", 1),
                ("it is not X, it is Y", "It is not a filter. It is a map.", 1),
                ("it is not X, it is Y", "It’s not a filter, it’s a map.", 1),
                ("it is not X, it is Y", "It is not large.", 0),
                ("it is not X, it is Y", "It is not seen directly, but the sonar bounds it.", 0),
                ("serve as, stand as", "The map served as input and stood as proof.", 2),
                ("a, b and c", "However, cameras and sonar are used.", 0),
                ("..., underscoring that", "The error falls, underscoring the gain.", 1),
                ("..., underscoring that", "We plot values reflecting the error.", 0),
                ("a, b and c", "It uses cameras, sonar, and wheels.", 1),
                ("not only X but Y", "It is not only fast but small.", 1),
                ("play a role", "Noise plays an important role here.", 1)):
            sentences = [pc.Sentence(s.strip(), s.split(), 1) for _, s in pc.split_sentences(text)]
            uses, _ = pc.phrase_uses([pc.Block("text", sentences)])
            self.assertEqual(len(uses[label]), count, text)

    def test_a_phrase_belongs_to_the_sentence_it_starts_in(self):
        path = self.path("a.txt", "We map.\nIt is not a filter.\nIt is a map.\nWe delve here.")
        uses, words = pc.phrase_uses(pc.running_text(path))
        self.assertEqual({k: [s.line for s in v] for k, v in uses.items() if v},
                         {"it is not X, it is Y": [2], "delve": [4]})
        self.assertEqual(words, 14)

    def test_phrase_limit_counts_as_printed_and_sets_the_exit_code(self):
        profile = {"phrases": {k: [0.0, 0.0, 0.0] for k in pc.PHRASES}, "phrase_flags": 1}
        texts = lambda text: [("a.txt", pc.running_text(self.path("a.txt", text)))]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(pc.report_phrases(texts("We delve here."), profile, 5))
            self.assertFalse(pc.report_phrases(texts("We delve into a holistic map."), profile, 5))
        with open(self.shipped, encoding="utf-8") as f:
            loose = json.load(f)
        loose["word_flags"], loose["flags"] = 999, {k: 99 for k in loose["flags"]}
        wide = self.path("wide.json", json.dumps(loose))
        self.assertEqual(self.run_main(self.path("a.txt", CONNECTED), "--profile", wide)[0], 0)
        stock = CONNECTED + " We delve into a holistic, seamless, pivotal, meticulous and transformative map."
        self.assertEqual(self.run_main(self.path("a.txt", stock), "--profile", wide)[0], 1)

    def test_a_profile_without_phrases_still_works(self):
        with open(self.shipped, encoding="utf-8") as f:
            profile = {k: v for k, v in json.load(f).items() if not k.startswith("phrase")}
        _, out = self.run_main(self.path("a.txt", CONNECTED), "--profile", self.path("old.json", json.dumps(profile)))
        self.assertIn("stock phrases: not checked", out)

    def test_a_file_without_text_does_not_stop_the_others(self):
        empty = self.path("a.tex", "\\input{b}\n")
        code, out = self.run_main(empty, self.path("b.txt", "\n\n".join([CHOPPY] * 6)))
        self.assertIn("a.tex: no running text, skipped", out)
        self.assertIn("b.txt: 60 sentences", out)
        self.assertEqual(code, 1)

    def test_refusals(self):
        self.path(os.path.join("few", "one.txt"), CONNECTED)
        with self.assertRaises(SystemExit) as e:
            pc.main(["--learn", os.path.join(self.dir.name, "few"), "--out", os.path.join(self.dir.name, "x.json")])
        self.assertIn("at least 20", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.dir.name, "x.json")))
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
            pc.main([self.path("empty.tex", "\\section{Only a heading}\n")])
        self.assertIn("no running text", str(e.exception))
        with contextlib.redirect_stderr(io.StringIO()):
            for args in ([], ["a.txt", "--learn", "b", "--out", "c"], ["--learn", "b"]):
                with self.assertRaises(SystemExit):
                    pc.main(args)


if __name__ == "__main__":
    unittest.main()
