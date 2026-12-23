import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import commit_rules as cr


class CommitRulesTests(unittest.TestCase):
    def test_each_broken_rule_is_named(self):
        for message, expected in (
            ("feat(hooks): add x\n\nCo-Authored-By: A <a@b.c>", "AI attribution"),
            ("feat(hooks): add x\n\nGenerated with B", "AI attribution"),
            ("feat(hooks): " + "a" * 38, "is 51 chars (limit 50)"),
            ("feat(hooks): add x.", "period"),
            ("added x", "Conventional Commits"),
            ("feat(hooks): Add x", "lowercase"),
            ("fix: Update x", "vague verb 'update'"),
        ):
            with self.subTest(message=message):
                self.assertTrue(any(expected in p for p in cr.message_problems(message)), cr.message_problems(message))

    def test_good_messages_have_no_problems(self):
        for message in ("feat(hooks): " + "a" * 37, "fix: add x\n\nBody that says Update.", "", "\n\n"):
            with self.subTest(message=message):
                self.assertEqual(cr.message_problems(message), [])

    def test_every_broken_rule_is_reported(self):
        problems = cr.message_problems("fix(hooks): Improve " + "a" * 40 + ".\n\nGenerated with B")
        self.assertEqual(len(problems), 5, problems)


if __name__ == "__main__":
    unittest.main()
