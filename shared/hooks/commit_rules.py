"""Commit message rules of CLAUDE.md rule 13, shared by command_guard.py and review_prep.py."""
import re

SUBJECT_MAX_CHARS = 50
CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([a-zA-Z0-9._/-]+\))?: (.+)$"
)
AI_ATTRIBUTION_RE = re.compile(r"\b(?:co-authored-by:|generated\s+with\b)", re.IGNORECASE)
VAGUE_VERBS = frozenset({"update", "improve", "enhance", "address"})


def message_problems(message):
    """Return the rules a commit message breaks, each worded to follow the word "commit"."""
    problems = []
    if AI_ATTRIBUTION_RE.search(message):
        problems.append("message contains AI attribution (`Co-Authored-By` or `Generated with`)")
    subject = message.splitlines()[0].strip() if message.strip() else ""
    if not subject:
        return problems
    if len(subject) > SUBJECT_MAX_CHARS:
        problems.append("subject is %d chars (limit %d): %r" % (len(subject), SUBJECT_MAX_CHARS, subject))
    if subject.endswith("."):
        problems.append("subject ends with a period: %r" % (subject,))
    m = CONVENTIONAL_RE.match(subject)
    if not m:
        problems.append("subject must use Conventional Commits `type(scope): subject`: %r" % (subject,))
        return problems
    description = m.group(3).lstrip()
    if description[0].isupper():
        problems.append("subject must be lowercase after the prefix: %r" % (subject,))
    first_word = description.split()[0].lower()
    if first_word in VAGUE_VERBS:
        problems.append("subject uses vague verb %r; name the specific change instead" % (first_word,))
    return problems
