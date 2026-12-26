import sys

import pytest

sys.path.insert(0, "shared/skills/no-ai-slop/scripts")
import prose_check as pc


@pytest.fixture
def read(tmp_path):
    def sentences(text, suffix=".tex"):
        path = tmp_path / ("a" + suffix)
        path.write_text(text, encoding="utf-8")
        return [s for block in pc.read(str(path)) for s in block.sentences]
    return sentences


def appendix(references):
    return "\\begin{document}\nMain text.\n%s\n\\appendix\nMore text.\n\\end{document}\nNot read.\n" % references


@pytest.mark.parametrize("references", ["\\bibliography{refs}", "\\bibliographystyle{plain}\n\\bibliography{refs}"])
def test_appendix_after_bibliography(read, references):
    assert [s.text for s in read(appendix(references))] == ["Main text.", "More text."]


@pytest.mark.parametrize("references", ["\\printbibliography", "\\printbibliography[heading=none]"])
def test_appendix_after_printbibliography(read, references):
    assert [s.text for s in read(appendix(references))] == ["Main text.", "More text."]


REFERENCE_LIST = ("\\begin{thebibliography}{9}\n\\bibitem{a} A. Author. A title.\n"
                  "\\bibitem{b} B. Author. A title.\n\\end{thebibliography}")


def test_appendix_after_a_written_out_list(read):
    assert [s.text for s in read(appendix(REFERENCE_LIST))] == ["Main text.", "More text."]


def test_lines_after_the_references_are_right(read):
    text = appendix(REFERENCE_LIST)
    assert read(text)[-1].line == text[:text.index("More")].count("\n") + 1


def test_dollar_sign_in_inline_code(read):
    assert [s.text for s in read("Set `$HOME` and run `$ROS_ROOT` now.", ".md")] == ["Set Mac and run Mac now."]


def test_inline_code_beside_a_formula(read):
    assert [s.text for s in read("Type `$$` first. Then $x$ and `$$` again.", ".md")] == [
        "Type Mac first.", "Then Mth and Mac again."]


def test_lines_after_a_wrapped_citation(read):
    assert [s.line for s in read("It works [@a;\n@b] well.\n\nThird here.", ".md")] == [1, 4]


@pytest.mark.parametrize("text", ["See [the map](a.md\n'Title') now.\n\nThird here.",
                                  "See [the\nmap](a.md) now.\n\nThird here."])
def test_lines_after_a_wrapped_link(read, text):
    assert [s.line for s in read(text, ".md")] == [1, 4]


def rate(text):
    return pc.measure([pc.Block("text", [pc.Sentence(text, pc.WORD.findall(text), 1)])])["this"]


def test_these_results_refer_back():
    assert rate("These results show a gain.") == 200


def test_this_results_in_does_not():
    assert rate("This results in a gain.") == 0
