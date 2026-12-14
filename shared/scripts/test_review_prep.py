import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import review_prep as rp


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class ReviewPrepTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="review_prep_test_")
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        os.makedirs(os.path.join(self.repo, "tests"))
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 1\n")
        with open(os.path.join(self.repo, "tests", "test_app.py"), "w", encoding="utf-8") as f:
            f.write("assert True\n")
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("# App\n\n## What can break\n- When touching X, check Y.\n\n## Usage\nRun it.\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "chore: init")
        git(self.repo, "switch", "-c", "feat/demo")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_clean_code_change_only(self):
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 2\n")
        with open(os.path.join(self.repo, "new_helper.py"), "w", encoding="utf-8") as f:
            f.write("y = 3\n")
        info = rp.collect(self.repo)
        self.assertFalse(info["existing_tests_modified"])
        self.assertEqual(info["what_can_break_modified"], [])
        self.assertEqual(info["changed_files"], ["M app.py"])
        self.assertEqual(info["untracked_files"], ["new_helper.py"])

    def test_detects_modified_existing_test_and_hazard_section(self):
        with open(os.path.join(self.repo, "tests", "test_app.py"), "w", encoding="utf-8") as f:
            f.write("assert 1 == 1\n")
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("# App\n\n## What can break\n- Changed line.\n\n## Usage\nRun it.\n")
        info = rp.collect(self.repo)
        self.assertTrue(info["existing_tests_modified"])
        self.assertEqual(info["modified_test_paths"], ["M tests/test_app.py"])
        self.assertEqual(info["what_can_break_modified"], ["README.md"])

    def test_adding_new_test_does_not_flag_existing_tests_modified(self):
        with open(os.path.join(self.repo, "tests", "test_new.py"), "w", encoding="utf-8") as f:
            f.write("assert True\n")
        git(self.repo, "add", "tests/test_new.py")
        git(self.repo, "commit", "-m", "test: add new test")
        info = rp.collect(self.repo)
        self.assertFalse(info["existing_tests_modified"])


    def test_prose_mention_of_what_can_break_does_not_flag(self):
        with open(os.path.join(self.repo, "notes.md"), "w", encoding="utf-8") as f:
            f.write("# Notes\nKeep the What can break section intact.\n")
        git(self.repo, "add", "notes.md")
        info = rp.collect(self.repo)
        self.assertEqual(info["what_can_break_modified"], [])

    def test_detects_deleted_hazard_doc_and_renamed_test(self):
        git(self.repo, "rm", "README.md")
        git(self.repo, "mv", "tests/test_app.py", "misc_helper.py")
        info = rp.collect(self.repo)
        self.assertEqual(info["what_can_break_modified"], ["README.md"])
        self.assertTrue(info["existing_tests_modified"])
        self.assertEqual(info["modified_test_paths"], ["R100 tests/test_app.py -> misc_helper.py"])


if __name__ == "__main__":
    unittest.main()
