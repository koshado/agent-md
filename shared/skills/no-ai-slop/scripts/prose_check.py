#!/usr/bin/env python3
"""Compare the sentences and wording of a long text with papers written by people, and list the places to rework.

Usage: prose_check.py FILE... [--profile papers.json] [--places N], or prose_check.py --learn FOLDER --out profile.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from bisect import bisect_right
from collections import Counter, namedtuple
from itertools import accumulate
from pathlib import Path

Sentence = namedtuple("Sentence", "text words line")
Block = namedtuple("Block", "kind sentences")
Measure = namedtuple("Measure", "key label low high")

LINE, BREAK, ITEM, HELD = "\0", "\x01", "\x02", "\x03"
ARG = r"\{(?:[^{}]|\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})*\}"
OPTIONS = r"(?:\[[^\]]*\]\s*)*"
FLOATS = (
    "figure|table|wrapfigure|wraptable|tabular|tabularx|longtable|algorithm|algorithmic|lstlisting|"
    "verbatim|minted|tikzpicture|thebibliography|IEEEbiography|IEEEbiographynophoto|IEEEkeywords|"
    "keywords|comment|titlepage|filecontents")
MATHS = "equation|align|gather|multline|eqnarray|displaymath|math|alignat|flalign|subequations|IEEEeqnarray"
LISTS = "itemize|enumerate|description|compactitem|compactenum"
HEADS = "part|chapter|section|subsection|subsubsection|paragraph|subparagraph"
SILENT = (
    "label|vspace|hspace|input|include|includegraphics|bibliography|bibliographystyle|printbibliography|pagestyle|"
    "thispagestyle|setlength|addtolength|setcounter|addtocounter|usepackage|newcommand|renewcommand|"
    "providecommand|def|DeclareMathOperator|newtheorem|graphicspath|hypersetup|addcontentsline|footnote|"
    "footnotetext|footnotemark|thanks|author|title|date|affil|address|email|markboth|caption|captionof|"
    "resizebox|scalebox|color|definecolor|todo|multicolumn|icmltitle|icmlauthor|icmladdress|"
    "icmlkeywords")
SPACING = (
    "appendix|noindent|centering|small|footnotesize|scriptsize|tiny|normalsize|large|Large|LARGE|huge|Huge|"
    "newline|linebreak|pagebreak|newpage|clearpage|quad|qquad|xspace|bf|it|em|rm|sc|tt|sl|sf|bfseries|"
    "itshape|maketitle|tableofcontents|par|smallskip|medskip|bigskip|hfill|vfill|protect|relax|indent|"
    "balance|raggedright|IEEEoverridecommandlockouts|IEEEpeerreviewmaketitle|left|right")
ABBREVIATION = (
    r"(?<![A-Za-z])(?:e\.g|i\.e|et al|etc|Figs?|Eqs?|Eqns?|Secs?|Sects?|Tabs?|Refs?|Chaps?|Algs?|Thm|Def|Prop|"
    r"vs|cf|resp|approx|Dr|Prof|Mr|Ms|No|Nos|St|w\.r\.t|a\.k\.a|ca|[A-Z])\.")
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*|\d[\d.,]*")
END = re.compile(r"[.?!]+[\"'”’)\]]*(?=[\s\0]+[\"'“‘(\[]*[A-Z0-9])|[.?!]+[\"'”’)\]]*[\s\0]*$")

LINKS = """accordingly additionally also alternatively besides consequently conversely finally first firstly further
furthermore hence however indeed instead last lastly likewise meanwhile moreover nevertheless next nonetheless
otherwise overall rather second secondly similarly specifically still subsequently then therefore third thirdly thus
yet""".split()
LINK_PHRASES = [tuple(p.split()) for p in (
    "in addition|in contrast|by contrast|in particular|in practice|in general|in this|in these|in such|"
    "in other words|in fact|in our|as a result|as a consequence|as such|as expected|as shown|"
    "as described|as discussed|as mentioned|as can be|for example|for instance|for this|for these|"
    "for each|to this end|on the other|on the contrary|at the same time|after this|after that|"
    "due to this|due to these|because of this|with this|from this|based on|of course|more specifically|"
    "more precisely|that is|note that|compared to|compared with").split("|")]
FRONTS = """after although as assuming at because before between by depending despite due during even for
from given if in on once over since though through to under unless unlike until using when whereas while with
within without""".split()
BACK = "both here it its such that their there these they this those".split()
NEAR = BACK + """above also another example former hence however instance instead latter other previous same
them therefore thus""".split()
JOINS = """although as because by if once since so than that to unless until using when where whereas
whether which while whose""".split()
VERBS = (
    "is|are|was|were|has|have|had|can|could|may|might|will|would|should|does|do|did|means|allows|makes|leads|"
    "gives|shows|results in|requires|happens|as")
NOT_TAILS = "during|including|according|depending|regarding|concerning|following|nothing|something|anything|everything"
NEGATIONS = "cannot neither never no none nor not nothing without".split()
COMMON = set("""a about after all also an and are as at be been before being between both but by can could did
do does each for from had has have if in into is it its may might more most must no not of on one only or other
our over same should so some such than that the their them then there these they this those three to two under
very was we were when where which while will with within would""".split()) | {"mth", "mac", "author"}

HABITS = """a about above after again all already also although always an and another any are as at based be
because been before below between both but by can cannot could different do does due each either even every
example few first for from further given has have hence here how however if in instead into is it its just less
many may might more most much must never no nor not now of often on one only or other our out over rather same
second should similar since so some still such than that the their them then there therefore these they this
those through thus to together two typically under unless until up us use used using usually very was we well
were what when where whereas whether which while will with within without would yet""".split()

PHRASES = {label: re.compile(rf"\b(?:{pattern})\b", re.I) for label, pattern in (
    ("delve", r"delv\w+"), ("foster", r"foster\w*"), ("empower", r"empower\w*"), ("streamline", r"streamlin\w+"),
    ("harness", r"harness\w*"), ("seamless", r"seamless\w*"), ("intricate", r"intricate\w*|intricac\w+"),
    ("meticulous", r"meticulous\w*"), ("paramount", r"paramount"),
    ("tapestry, testament, realm", r"tapestry|testament|realm"),
    ("cutting-edge, game changer", r"cutting[- ]edge|game[- ]chang\w+"), ("transformative", r"transformative"),
    ("groundbreaking, unprecedented", r"ground-?breaking|unprecedented"), ("pivotal", r"pivotal"),
    ("vital", r"vital(?:ly)?"), ("profound", r"profound\w*"), ("noteworthy", r"noteworthy"), ("exciting", r"exciting"),
    ("underscore", r"underscor(?:es|ed|ing)"), ("showcase", r"showcas\w+"), ("elevate", r"elevat(?:e|es|ing)"),
    ("unlock", r"unlock\w*"), ("underpin", r"underpin\w*"), ("enduring", r"enduring"), ("holistic", r"holistic\w*"),
    ("multifaceted, nuanced", r"multifaceted|nuance\w*"), ("plethora, myriad", r"plethora|myriad"),
    ("ever-evolving", r"ever-(?:evolving|growing|changing|increasing|expanding)"),
    ("cornerstone, milestone", r"cornerstones?|milestones?"),
    ("paradigm shift, new era", r"paradigm shift|new (?:era|avenues?)"),
    ("shed light, bridge the gap", r"shed\w* (?:new |some )?light|bridg\w+ (?:the|this|a) gap"),
    ("at its core, what matters", r"at (?:its|their) (?:core|heart)|what (?:really |truly )?matters"),
    ("takeaway", r"take-?aways?"),
    ("could potentially", r"(?:could|may|might) (?:potentially|possibly|perhaps|arguably)"),
    ("it is not X, it is Y", r"it(?: is|['’]s) not\b[^.;]*[.;,] it(?: is|['’]s)"),
    ("pave the way, open the door", r"pav\w+ the way|open\w* the door"),
    ("play a role", r"play\w* an? (?:[\w-]+ )?role"),
    ("not only X but Y", r"not (?:only|just|merely)\b[^.]{0,120}\bbut"),
    ("serve as, stand as", r"(?:serv(?:es?|ed|ing)|stand(?:s|ing)?|stood) as"),
    ("..., underscoring that", r"(?<=, )(?:thus |thereby )?(?:highlight|underscor|reflect|showcas|demonstrat|"
                               r"emphasi[sz]|illustrat|suggest|indicat)ing"),
    ("a, b and c", rf"(?!(?:{'|'.join(LINKS)}),)[\w-]+, [\w-]+,? and [\w-]+"),
    ("important to note", r"(?:important|interesting) to note|worth (?:noting|mentioning)"),
    ("demonstrate the effectiveness", r"(?:demonstrat|show|highlight|validat)\w* the (?:effectiveness|efficacy|"
                                      r"potential|importance|superiority)"),
    ("a wide range of", r"a (?:wide|broad|vast|rich) (?:range|variety|array|spectrum) of"),
    ("overall, ultimately", r"(?:in conclusion|in summary|overall|ultimately)(?=,)"),
    ("robust", r"robust(?:ly|ness)?"), ("leverage", r"leverag\w+"), ("utilize", r"utili[sz]\w+"),
    ("facilitate", r"facilitat\w+"), ("crucial", r"crucial\w*"), ("critical", r"critical(?:ly)?"),
    ("essential", r"essential(?:ly)?"), ("highlight", r"highlight\w*"), ("comprehensive", r"comprehensive\w*"),
    ("notable, remarkable", r"notabl[ey]|remarkabl[ey]"), ("novel", r"novel"), ("insights", r"insights?"),
    ("promising, valuable", r"promising|valuable"), ("enhance", r"enhanc\w+"), ("ensure", r"ensur\w+"),
    ("significantly, effectively", r"significantly|effectively"), ("state-of-the-art", r"state[- ]of[- ]the[- ]art"),
    ("additionally", r"additionally"), ("furthermore, moreover", r"furthermore|moreover"),
    ("simply, just, actually", r"simply|just|actually"))}

MERGE = "join it to the fact it explains, with to, since, which or so that"
MEASURES = [
    Measure("words", "words per sentence", MERGE, "split sentences that carry two arguments"),
    Measure("short", "sentences of 10 words or fewer, %", None, MERGE),
    Measure("long", "sentences of 30 words or more, %",
            "let some sentences carry a whole argument", "split sentences that carry two arguments"),
    Measure("short_pairs", "sentence of 15 words or fewer after another one, %", None, MERGE),
    Measure("bare", "sentences without a comma or joining word, %",
            None, "add the reason, purpose, condition or consequence"),
    Measure("loose", "sentences with no tie to the one before, %",
            None, "repeat its key noun, refer back with 'this ...', or name the relation"),
    Measure("links", "sentences opening with a linking word, %",
            "name the relation where there is one: however, therefore, for example",
            "drop linking words where the content already shows the relation"),
    Measure("fronts", "sentences opening with a purpose, condition or place, %",
            "open some with To ..., Since ..., For ..., When ...",
            "let more sentences begin with their subject and put the purpose or condition last"),
    Measure("the", "sentences opening with the or a, %",
            None, "open some with the purpose, the condition or the thing just mentioned"),
    Measure("repeats", "sentences opening with the same word as the one before, %", None, "vary the openings"),
    Measure("we", "we and our, per 1000 words", "say who chose, assumed or measured: we", None),
    Measure("to", "to, per 1000 words", "give the purpose of a step: to ..., we ...", None),
    Measure("this", "this, these or such with a noun, per 1000 words",
            "refer back: this error, these cells, such a map", "name the thing again, or merge the two sentences"),
    Measure("negation", "not, no, without and other negations, per 1000 words",
            None, "say what holds instead of what does not"),
    Measure("contrast", "'and not' or ', not', per 1000 words", None, "state the positive half, or use rather than"),
    Measure("paragraph", "words per paragraph",
            "develop the point or merge paragraphs on one point", "split at the change of topic"),
    Measure("closer", "paragraphs ending on 8 words or fewer, %", None, "end on the consequence, without a punch line"),
    Measure("tail", "', making ...' endings, per 1000 words", None, "give the consequence its own verb"),
    Measure("question", "question marks, per 1000 words", None, "state the question as a sentence"),
    Measure("colon", "colons, per 1000 words", None, "write the relation out"),
    Measure("dash", "dashes in the sentence, per 1000 words", None, "use commas or a new sentence"),
]
SIZES = (40, 120)


def breaks(text):
    return text.count("\n") + text.count(LINE)


def put(text):
    """Replacement that keeps the count of the line breaks it removes."""
    return lambda m: text + LINE * breaks(m.group())


def put_maths(group):
    """A placeholder word, with the full stop when the formula ends the sentence."""
    def replace(m):
        inner = re.sub(r"\\label\{[^}]*\}|\\nonumber|\\notag|\\end\{[a-z]*\}|[\s\0]", "", m.group(group) or "")
        return " Mth" + ("." if inner.endswith(".") else "") + " " + LINE * breaks(m.group())
    return replace


def tex_to_text(s):
    s = re.sub(r"\\url\{[^{}\n]*\}|\\href\{[^{}\n]*\}", "", s)
    s = re.sub(r"(?m)^[ \t]*%.*\n", LINE, s)
    s = re.sub(r"(?<!\\)%.*", "", s)
    if "\\begin{document}" in s:
        head, s = s.split("\\begin{document}", 1)
        s = LINE * breaks(head) + s
    s = s.split("\\end{document}", 1)[0]
    for pattern, new in (
            (r"\\begin\{(%s)(\*?)\}.*?\\end\{\1\2\}" % FLOATS, put(BREAK)),
            (r"\\begin\{(%s)(\*?)\}(.*?)\\end\{\1\2\}" % MATHS, put_maths(3)),
            (r"(?<!\\)\\\[(.*?)\\\]", put_maths(1)),
            (r"\$\$(.*?)\$\$", put_maths(1)),
            (r"\\\(.*?\\\)|(?<!\\)\$(?:\\.|[^$\\])*\$", put("Mth")),
            (r"\\(?:%s)\*?\s*(?:\[[^\]]*\])?\s*%s" % (HEADS, ARG), put(BREAK)),
            (r"\\(?:begin|end)\{(?:%s)\*?\}(?:\[[^\]]*\])?" % LISTS, put(BREAK)),
            (r"\\item\b\s*(?:\[[^\]]*\])?", put(BREAK + ITEM)),
            (r"\\(?:[Cc]itet|[Cc]iteauthor|[Tt]extcite)\*?\s*%s%s" % (OPTIONS, ARG), put("Author")),
            (r"~?\\[a-zA-Z]*cite[a-zA-Z]*\*?\s*%s%s" % (OPTIONS, ARG), put("")),
            (r"\\[a-zA-Z]*ref\*?\s*%s" % ARG, put("1")),
            (r"\\(?:SIrange|numrange)\s*(?:\[[^\]]*\])?\{([^{}]*)\}\{([^{}]*)\}(?:\{[^{}]*\})?", r"\1 to \2 units"),
            (r"\\(?:SI|qty)\s*(?:\[[^\]]*\])?\{([^{}]*)\}\{[^{}]*\}", r"\1 units"),
            (r"\\num\{([^{}]*)\}", r"\1"),
            (r"\\(?:%s)\*?(?![a-zA-Z])(?:\s*\[[^\]]*\])*(?:\s*%s)*" % (SILENT, ARG), put("")),
            (r"\\(?:begin|end)\{[^{}]*\}(?:\[[^\]]*\])?", put(BREAK)),
            (r"\\(ie|eg)\b\.?", lambda m: {"ie": "i.e.", "eg": "e.g."}[m.group(1)]),
            (r"\\etal\b\.?", "et al."),
            (r"\\[\"'`^~=.]\s*\{?\\?([a-zA-Z])\}?", r"\1"),
            (r"\\[cvuHk]\{([a-zA-Z])\}", r"\1"),
            (r"\\(?:%s)(?![a-zA-Z])" % SPACING, " "),
            (r"\\\\(?:\[[^\]]*\])?|\\[,;:! /]|~", " "),
            (r"\\([%&$#_{}])", r"\1"),
            (r"\\[a-zA-Z]+\*?\s*\{\}", "Mac"),
            (r"\\[a-zA-Z]+\*?\s*(?:\[[^\]]*\])?(?=\{)", ""),
            (r"\\[a-zA-Z]+", "Mac"),
            (r"[{}]", "")):
        s = re.sub(pattern, new, s, flags=re.S)
    return s


def markdown_to_text(s):
    for pattern, new in (
            (r"(?s)\A---\n.*?\n---\n", put(BREAK)),
            (r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[^\n]*", put(BREAK)),
            (r"`[^`\n]*`", "Mac"),
            (r"(?s)\$\$(.*?)\$\$", put_maths(1)),
            (r"(?<![\\$])\$(?=\S)[^$\n]*?(?<=\S)\$(?!\d)", "Mth"),
            (r"(?m)^[ \t]*>[ \t]?", ""),
            (r"(?m)^[ \t]*(?:\||#).*$", BREAK),
            (r"(?m)^[ \t]*(?:[-*+]|\d+\.)[ \t]+", BREAK + ITEM),
            (r"[ \t]*\[-?@[^\]]*\]", put("")),
            (r"!?\[([^\]]*)\](\([^)]*\))", lambda m: m.group(1) + LINE * breaks(m.group(2))),
            (r"\*\*|__", ""),
            (r"(?<!\w)([*_])(?=\S)([^*_\n]*?)(?<=\S)\1(?!\w)", r"\2")):
        s = re.sub(pattern, new, s)
    return s


def split_sentences(text):
    """Offset and text of each sentence; the full stop of an abbreviation does not end one."""
    held = re.sub(ABBREVIATION, lambda m: m.group().replace(".", HELD), text)
    start = 0
    for m in END.finditer(held):
        yield start, held[start:m.end()].replace(HELD, ".")
        start = m.end()
    if held[start:].strip(" \t\n\0"):
        yield start, held[start:].replace(HELD, ".")


def read(path):
    """Paragraphs ('text') and list items ('item') of a .tex, .md or plain text file."""
    path = Path(path)
    source = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    text = {".tex": tex_to_text, ".md": markdown_to_text}.get(path.suffix.lower(), str)(source)
    line, out = 1, []
    for piece in re.split(r"(\x01|\n[ \t\0]*(?=\n))", text):
        body, found = piece.replace(ITEM, "").replace(BREAK, ""), []
        for at, raw in split_sentences(body):
            clean = re.sub(r"\s+([.,;:?!)])", r"\1", re.sub(r"[\s\0]+", " ", raw).strip())
            words = WORD.findall(clean)
            if set(words) - {"Mth", "Mac"}:
                lead = len(raw) - len(raw.lstrip(" \t\n\0"))
                found.append(Sentence(clean, words, line + breaks(body[:at + lead])))
        if found:
            out.append(Block("item" if ITEM in piece else "text", found))
        line += breaks(piece)
    return out


def stem(word):
    return re.sub(r"(?:ies|es|(?<!s)s|ed|ing|ly|e|y)$", "", word)[:7]


def content(sentence):
    return {stem(w.lower()) for w in sentence.words if len(w) > 2 and w[0].isalpha() and w.lower() not in COMMON}


def lower(sentence):
    return [w.lower() for w in sentence.words]


def opens_with_link(words):
    return words[0] in LINKS or any(tuple(words[:len(p)]) == p for p in LINK_PHRASES)


def is_loose(before, after):
    """True if `after` names no relation, does not refer back and shares no content word with `before`."""
    words = lower(after)
    return not (opens_with_link(words) or any(w in NEAR for w in words[:8]) or content(before) & content(after))


def share(flags):
    flags = list(flags)
    return 100.0 * sum(flags) / max(len(flags), 1)


def measure(blocks):
    """Value of every measure over the running text of `blocks`."""
    sentences = [s for b in blocks for s in b.sentences]
    pairs = [(a, b) for block in blocks for a, b in zip(block.sentences, block.sentences[1:])]
    low, text = [lower(s) for s in sentences], " ".join(s.text for s in sentences)
    count = sum(map(len, low))
    per = lambda n: 1000.0 * n / count
    found = lambda pattern: per(len(re.findall(pattern, text)))
    word = lambda names: per(sum(w in names for words in low for w in words))
    ends = [len(b.sentences[-1].words) for b in blocks if len(b.sentences) > 2]
    return {
        "words": count / len(low),
        "short": share(len(w) <= 10 for w in low),
        "long": share(len(w) >= 30 for w in low),
        "short_pairs": share(len(a.words) <= 15 and len(b.words) <= 15 for a, b in pairs),
        "bare": share("," not in s.text and not any(w in JOINS for w in words) for s, words in zip(sentences, low)),
        "loose": share(is_loose(a, b) for a, b in pairs),
        "links": share(map(opens_with_link, low)),
        "fronts": share(w[0] in FRONTS and not opens_with_link(w) for w in low),
        "the": share(w[0] in ("the", "a", "an") for w in low),
        "repeats": share(a.words[0].lower() == b.words[0].lower() for a, b in pairs),
        "we": word(("we", "our", "us")),
        "to": word(("to",)),
        "this": found(r"\b(?:[Tt]his|[Tt]hese|[Ss]uch) (?!(?:%s)\b)[a-z]+" % VERBS),
        "negation": word(NEGATIONS),
        "contrast": found(r"(?:,| and) not (?!only|necessarily)"),
        "paragraph": count / len(blocks),
        "closer": share(n <= 8 for n in ends),
        "tail": found(r", (?:thus |thereby |hence )?(?!(?:%s)\b)[a-z]+ing\b" % NOT_TAILS),
        "question": found(r"\?"),
        "colon": found(r":(?=\s)"),
        "dash": found(r"—|---| -- | – "),
    }


def habits(blocks):
    """Rate per 1000 words of common words that do not depend on the topic."""
    counts = Counter(w for b in blocks for s in b.sentences for w in lower(s))
    total = sum(counts.values())
    return {w: round(1000.0 * counts[w] / total, 2) for w in HABITS}, total


def overused(rates, total, ranges):
    """Common words above the papers' range, and those below it, with enough text to tell: ([word], [word])."""
    more = [w for w in HABITS if rates[w] > ranges[w][2] and round(rates[w] * total / 1000) >= 5]
    fewer = [w for w in HABITS if rates[w] < ranges[w][0] and ranges[w][0] * total >= 2000]
    more.sort(key=lambda w: -rates[w] / max(ranges[w][1], 0.1))
    fewer.sort(key=lambda w: rates[w] / ranges[w][1])
    return more, fewer


def phrase_uses(blocks):
    """Sentence in which each use of each stock phrase starts, and the number of words in `blocks`."""
    uses = {k: [] for k in PHRASES}
    for b in blocks:
        text = " ".join(s.text for s in b.sentences)
        starts = list(accumulate((len(s.text) + 1 for s in b.sentences[:-1]), initial=0))
        for k, p in PHRASES.items():
            uses[k] += [b.sentences[bisect_right(starts, m.start()) - 1] for m in p.finditer(text)]
    return uses, sum(len(s.words) for b in blocks for s in b.sentences)


def stock(uses, total, ranges):
    """Phrases above the papers' range; one that papers do use counts from its third use."""
    return [k for k in PHRASES
            if 1000.0 * len(uses[k]) > ranges[k][2] * total and (not ranges[k][2] or len(uses[k]) > 2)]


def chunks(blocks, size):
    """Consecutive groups of paragraphs with at least `size` sentences each."""
    group, out = [], []
    for b in blocks:
        group.append(b)
        if sum(len(x.sentences) for x in group) >= size:
            out.append(group)
            group = []
    return out


def outside(values, ranges):
    """Measures beyond the 5th or 95th percentile, on a side that has a remedy: [(measure, value, remedy)]."""
    out = []
    for m in MEASURES:
        (low, _, high), value = ranges[m.key], round(values[m.key], 2)
        fix = m.low if value < low else m.high if value > high else None
        if fix:
            out.append((m, value, fix))
    return out


def percentile(values, q):
    values = sorted(values)
    at = q * (len(values) - 1)
    low = int(at)
    return values[low] + (at - low) * (values[min(low + 1, len(values) - 1)] - values[low])


def spread(values):
    """5th percentile, median and 95th percentile."""
    return [round(percentile(values, q), 2) for q in (0.05, 0.5, 0.95)]


def running_text(path):
    return [b for b in read(path) if b.kind == "text"]


def learn(folder):
    """Profile of a folder in which every entry, a file or a folder of files, is one document."""
    documents = {}
    for entry in sorted(Path(folder).iterdir()):
        files = [entry] if entry.is_file() else sorted(entry.rglob("*"))
        files = [p for p in files if p.suffix.lower() in (".tex", ".md", ".txt")]
        seen, blocks = set(), []
        for b in (b for p in files for b in running_text(p)):
            if b.sentences[0].text not in seen and len(b.sentences) > 1:
                seen.add(b.sentences[0].text)
                blocks.append(b)
        if blocks:
            documents[entry.name] = blocks
    profile = {"documents": [], "ranges": {}, "flags": {}}
    for size in SIZES:
        values = {name: [measure(c) for c in chunks(blocks, size)] for name, blocks in documents.items()}
        rows = [v for part in values.values() for v in part]
        if len(rows) < 20:
            raise SystemExit(f"{folder}: only {len(rows)} passages of {size} sentences; at least 20 are needed")
        ranges = {m.key: spread([r[m.key] for r in rows]) for m in MEASURES}
        flags = [len(outside(r, ranges)) for r in rows]
        profile["ranges"][str(size)], profile["flags"][str(size)] = ranges, int(percentile(flags, 0.95))
        profile["documents"] = sorted(set(profile["documents"]) | {n for n, part in values.items() if part})
    long = [blocks for blocks in documents.values() if sum(len(b.sentences) for b in blocks) >= SIZES[-1]]
    rows = [habits(blocks) for blocks in long]
    profile["words"] = {w: spread([r[w] for r, _ in rows]) for w in HABITS}
    profile["word_flags"] = int(percentile([sum(map(len, overused(r, n, profile["words"]))) for r, n in rows], 0.95))
    rows = [phrase_uses(blocks) for blocks in long]
    profile["phrases"] = {k: spread([1000.0 * len(uses[k]) / n for uses, n in rows]) for k in PHRASES}
    profile["phrase_flags"] = int(percentile([len(stock(uses, n, profile["phrases"])) for uses, n in rows], 0.95))
    return profile


def places(path, blocks):
    """Spots to rework: loose paragraphs, runs of short sentences and clipped paragraph ends."""
    out = []
    for block in blocks:
        s = block.sentences
        loose = [b for a, b in zip(s, s[1:]) if is_loose(a, b)]
        if len(loose) >= 2 and 2 * len(loose) >= len(s) - 1:
            out += [(x.line, "no tie to the sentence before", x.text) for x in loose]
        run = []
        for x in s + [None]:
            if x and len(x.words) <= 15:
                run.append(x)
                continue
            if len(run) >= 3:
                out.append((run[0].line, f"{len(run)} short sentences in a row", run[0].text))
            run = []
        if len(s) > 2 and len(s[-1].words) <= 8:
            out.append((s[-1].line, "paragraph ends on a short sentence", s[-1].text))
    return [f"{path}:{line}: {why}: {text[:90]}" for line, why, text in sorted(out, key=lambda spot: spot[0])]


def report(path, profile, limit):
    """Print the comparison for one file; True if it differs no more than the papers do among themselves."""
    blocks = running_text(path)
    count = sum(len(b.sentences) for b in blocks)
    if not count:
        print(f"{path}: no running text, skipped")
        return True
    size = str(max([n for n in SIZES if n <= count] or [SIZES[0]]))
    ranges, usual = profile["ranges"][size], profile["flags"][size]
    values = measure(blocks)
    off = {m.key: fix for m, _, fix in outside(values, ranges)}
    print(f"{path}: {count} sentences, {len(off)} of {len(MEASURES)} measures outside the papers' range "
          f"(95% of papers have {usual} or fewer)")
    if count < SIZES[0]:
        print(f"  fewer than {SIZES[0]} sentences: single percentages mean little, use the places below")
    for m in MEASURES:
        low, middle, high = ranges[m.key]
        mark, fix = ("!", f"   -> {off[m.key]}") if m.key in off else (" ", "")
        print(f"  {mark} {m.label:58s} {values[m.key]:6.1f}   papers {low:5.1f} to {high:5.1f}, "
              f"middle {middle:5.1f}{fix}")
    spots = places(path, blocks)
    print(f"  {len(spots)} places to rework" + (f", first {limit}" if len(spots) > limit else ""))
    for spot in spots[:limit]:
        print("  " + spot)
    return len(off) <= usual


def report_words(blocks, profile):
    """Print the common words that the text uses more or less than papers do; True if they are no more than usual."""
    rates, total = habits(blocks)
    more, fewer = overused(rates, total, profile["words"])
    print(f"common words over all files: {len(more) + len(fewer)} outside the papers' range "
          f"(95% of papers have {profile['word_flags']} or fewer), per 1000 words")
    limits = profile["words"]
    show = lambda words, k: ", ".join(f"{w} {rates[w]:.1f} ({limits[w][k]:.1f})" for w in words) or "none"
    print(f"  too often (papers at most): {show(more, 2)}")
    print(f"  too rarely (papers at least): {show(fewer, 0)}")
    return len(more) + len(fewer) <= profile["word_flags"]


def report_phrases(texts, profile, limit):
    """Print the stock phrases that [(path, blocks)] use more than papers do; True if they are no more than usual."""
    if "phrases" not in profile:
        print("stock phrases: not checked, the profile has none; make it again with --learn")
        return True
    ranges = profile["phrases"]
    uses, total = phrase_uses([b for _, blocks in texts for b in blocks])
    where = {id(s): (path, s.line) for path, blocks in texts for b in blocks for s in b.sentences}
    over = stock(uses, total, ranges)
    print(f"stock phrases over all files: {len(over)} above the papers' range "
          f"(95% of papers have {profile['phrase_flags']} or fewer)")
    for k in over:
        spots, lines = list(dict.fromkeys(where[id(s)] for s in uses[k])), {}
        for path, line in spots[:limit]:
            lines.setdefault(path, []).append(str(line))
        print(f"  {k}: {len(uses[k])}, papers of this length at most {ranges[k][2] * total / 1000:.1f}: "
              + "; ".join(f"{path}:{', '.join(at)}" for path, at in lines.items())
              + (f" and {len(spots) - limit} more" if len(spots) > limit else ""))
    return len(over) <= profile["phrase_flags"]


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("files", nargs="*", help=".tex, .md or .txt")
    a.add_argument("--profile", default=str(Path(__file__).with_name("papers.json")), help="ranges to compare with")
    a.add_argument("--places", type=int, default=30, help="how many places to list per file and per phrase")
    a.add_argument("--learn", metavar="FOLDER", help="make a profile from texts written by people")
    a.add_argument("--out", help="where --learn writes the profile")
    args = a.parse_args(argv)
    if bool(args.learn) == bool(args.files) or bool(args.learn) != bool(args.out):
        a.error("give files to check, or --learn FOLDER with --out FILE")
    if args.learn:
        profile = learn(args.learn)
        Path(args.out).write_text(json.dumps(profile, indent=1) + "\n", encoding="utf-8")
        print(f"{len(profile['documents'])} documents -> {args.out}")
        return 0
    profile = json.loads(Path(args.profile).read_text(encoding="utf-8"))
    good = [report(f, profile, args.places) for f in args.files]
    texts = [(f, running_text(f)) for f in args.files]
    blocks = [b for _, part in texts for b in part]
    if not blocks:
        raise SystemExit("no running text found")
    good.append(report_words(blocks, profile))
    good.append(report_phrases(texts, profile, args.places))
    return 0 if all(good) else 1


if __name__ == "__main__":
    sys.exit(main())
