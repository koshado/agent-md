import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import command_guard as cg


def agy_payload(cmd, tool="run_command"):
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {"id": "t1", "name": tool, "args": {"CommandLine": cmd}},
    }


class CommandGuardTests(unittest.TestCase):
    def assert_denied(self, cmd, expected_substr=None):
        out = cg.evaluate(agy_payload(cmd))
        self.assertEqual(out.get("decision"), "deny", "AGY should deny: %s" % cmd)
        if expected_substr:
            self.assertIn(expected_substr, out.get("reason", ""))

    def assert_asked(self, cmd, expected_substr=None):
        out = cg.evaluate(agy_payload(cmd))
        self.assertEqual(out.get("decision"), "force_ask", "AGY should force_ask: %s" % cmd)
        if expected_substr:
            self.assertIn(expected_substr, out.get("reason", ""))

    def assert_allowed(self, cmd):
        self.assertEqual(cg.evaluate(agy_payload(cmd)), {"decision": "allow"}, "AGY should allow: %s" % cmd)

    def test_allows_safe_commands_and_recursive_rm(self):
        self.assert_allowed("git status")
        self.assert_allowed("git -C /mnt/hdd/agent-md switch -c feat/test")
        self.assert_allowed("git -C /mnt/hdd/agent-md diff --name-status main")
        self.assert_allowed("python3 -m unittest discover -s shared/hooks")
        self.assert_allowed("grep -rn 'sudo' /mnt/hdd/agent-md")
        self.assert_allowed("echo 'git push origin main'")
        self.assert_allowed("rm /tmp/single_file.txt")
        self.assert_allowed("rm -rf /mnt/hdd/zmq_ws/worktrees/topic")
        self.assert_allowed("rm --recursive /tmp/trial_run")
        self.assert_allowed("python3 test.py 2>&1")
        self.assert_allowed("python3 test.py &>/dev/null")
        self.assert_allowed("python3 test.py |& head -n 5")

    def test_denies_destructive_shell(self):
        self.assert_denied("sudo apt install vim", "`sudo`")
        self.assert_denied("echo ok && sudo rm /tmp/x", "`sudo`")
        self.assert_denied("dd if=/dev/zero of=/tmp/x", "`dd`")
        self.assert_denied("mkfs.ext4 /dev/sdb1", "mkfs")

    def test_asks_for_remote_and_transfer_commands(self):
        for cmd, word in (
            ("ssh aib@10.0.0.1 'ls'", "ssh"),
            ("sshpass -p pw ssh aib@10.0.0.1 'ls'", "ssh"),
            ("sshpass -e scp foo aib@10.0.0.1:/tmp/", "scp"),
            ("sshpass -p pw custom_tool", "sshpass"),
            ("scp a.txt host:/tmp/", "scp"),
            ("sftp aib@10.0.0.1", "sftp"),
            ("rsync -av src/ dst/", "rsync"),
            ("time rsync -av src/ dst/", "rsync"),
            ("bash -c 'ssh aib@10.0.0.1'", "ssh"),
            ("find . -name '*.bag' -exec rsync {} host:/tmp/ \\;", "rsync"),
            ("ssh aib@10.0.0.1 'unclosed", "remote"),
        ):
            with self.subTest(cmd=cmd):
                self.assert_asked(cmd, word)
        self.assert_allowed("grep -rn rsync /mnt/hdd/agent-md")
        self.assert_allowed("echo 'ssh host'")
        self.assert_allowed("command -v sshpass")
        self.assert_allowed("env -u sshpass git status")
        self.assert_allowed("cat > notes.md <<'EOF'\nssh aib@10.0.0.1\nEOF")

    def test_deny_beats_force_ask_in_compound_commands(self):
        self.assert_denied("ssh host 'ls' && sudo apt update", "`sudo`")
        self.assert_denied("rsync -av a b && git push -f origin main", "only -q")
        self.assert_denied("sudo rsync -av a b", "`sudo`")
        self.assert_denied("ssh host <<'EOF'\nsudo ls\nEOF", "`sudo`")
        self.assert_denied("sshpass -e ssh host 'bash -s' <<'EOF'\nsudo ls\nEOF", "`sudo`")
        self.assert_denied("sshpass -p x ssh host <<'EOF'\nsudo ls\nEOF", "`sudo`")
        self.assert_denied("cat <<'EOF' | ssh host\nsudo ls\nEOF", "`sudo`")
        self.assert_denied("ssh host 'unclosed && sudo ls", "`sudo`")

    def test_denies_forbidden_git(self):
        self.assert_denied("git push", "git push origin")
        self.assert_denied("echo ok & git push", "git push origin")
        self.assert_denied("echo ok |& git push", "git push origin")
        self.assert_denied("git push origin main:dev", "refspec")
        self.assert_denied("git push origin :main", "refspec")
        self.assert_denied("git push origin +main", "refspec")
        self.assert_denied("git push --all origin", "only -q")
        self.assert_denied("git push --mirror origin", "only -q")
        self.assert_denied("git push -d origin main", "only -q")
        self.assert_denied("git push --delete origin main", "only -q")
        self.assert_denied("git push --tags origin main", "only -q")
        self.assert_denied("git push -f origin main", "only -q")
        self.assert_denied("git push origin main dev", "one branch")
        self.assert_denied("git push --forc origin main", "only -q")
        self.assert_denied("git push --force-with-lease origin main", "--force")
        self.assert_denied("git push -o ci.skip origin main", "only -q")
        self.assert_denied("git push --repo=x origin main", "only -q")
        self.assert_denied("git push -uf origin main", "only -q")
        self.assert_denied("git push -- origin main", "only -q")
        self.assert_denied("git push origin 'refs/heads/*'", "refspec")
        self.assert_denied("git push -u origin feat/x", "feature branch")
        self.assert_denied("git push origin docs/notes", "feature branch")
        self.assert_denied("git push origin HEAD", "feature branch")
        self.assert_denied("git -c remote.origin.push=+refs/heads/main:refs/heads/main push origin main", "git -c")
        self.assert_denied("git --config-env=remote.origin.mirror=X push origin main", "git -c")
        self.assert_denied("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.mirror GIT_CONFIG_VALUE_0=true git push origin main", "GIT_CONFIG")
        self.assert_denied("export GIT_CONFIG_PARAMETERS=x", "GIT_CONFIG")
        self.assert_denied("git config remote.origin.push +refs/heads/*:refs/heads/*", "remote.*.push")
        self.assert_denied("git config --local remote.origin.mirror true", "remote.*.push")
        self.assert_denied("git branch -D feat/x", "branch")
        self.assert_denied("git branch -df feat/x", "branch")
        self.assert_denied("git branch -d -r origin/feat/x", "branch")
        self.assert_denied("git branch --delete --force feat/x", "--force")
        self.assert_denied("git branch -d --forc feat/x", "branch")
        self.assert_denied("git branch --dele --remotes origin/x", "branch")
        self.assert_denied("git branch -d --rem origin/x", "branch")
        self.assert_denied("git branch --de -f feat/x", "branch")
        self.assert_denied("git branch --d --forc feat/x", "branch")
        self.assert_denied("git reset --hard HEAD~1", "`git reset --hard`")
        self.assert_denied("git clean -fd", "`git clean`")
        self.assert_denied("git restore foo.py", "`git restore`")
        self.assert_denied("git checkout main", "`git checkout`")
        self.assert_denied("git stash drop", "`git stash drop`")
        self.assert_denied("git rebase main", "`git rebase`")
        self.assert_denied("git tag -a v1 --force", "`--force`")

    def test_allows_named_base_branch_push(self):
        self.assert_allowed("git -C /repo push origin main")
        self.assert_allowed("git push -q origin dev_zmq")
        self.assert_allowed("git push -u origin dev_new")
        self.assert_allowed('bash -c "git push origin main"')
        self.assert_allowed("git -C /repo config user.name Test")

    def test_allows_safe_git_reset_and_branch_list(self):
        self.assert_allowed("git reset HEAD foo.py")
        self.assert_allowed("git branch -a")
        self.assert_allowed("git branch -d feat/x")
        self.assert_allowed("git -C /repo branch --delete feat/x")
        self.assert_allowed("git branch --de feat/x")
        self.assert_allowed("git stash list")
        self.assert_allowed("git stash push -m 'wip'")

    def test_commit_messages_only_block_ai_attribution(self):
        self.assert_allowed('git commit -m "feat(hooks): add command guard"')
        self.assert_allowed('git commit -m "fix(hooks): update command guard with a subject slightly over fifty chars"')
        self.assert_allowed('git commit -am "quick wip note."')
        self.assert_allowed('git -C /repo commit -m "docs: mention sudo and git push"')
        self.assert_denied(
            'git commit -m "feat(hooks): add guard" -m "Co-Authored-By: Claude <noreply@anthropic.com>"',
            "AI attribution",
        )
        self.assert_denied(
            'git commit -m "feat(hooks): add guard" -m "Generated with Antigravity"',
            "AI attribution",
        )
        self.assert_denied('git commit -am "feat: add guard\n\nCo-Authored-By: bot"', "AI attribution")

    def test_ignores_other_tools_and_events(self):
        self.assertEqual(cg.evaluate(agy_payload("sudo ls", tool="read_file")), {"decision": "allow"})
        self.assertEqual(cg.evaluate({"hookEventName": "Stop"}), {})

    def test_heredoc_commit_message(self):
        heredoc = "git commit -m \"$(cat <<'EOF'\n%s\n\n%s\nEOF\n)\""
        self.assert_allowed(heredoc % ("fix(hooks): handle heredoc subjects", "Body text."))
        self.assert_denied(heredoc % ("fix(a): add b", "Co-Authored-By: x"), "AI attribution")

    def test_shell_dash_c_is_checked(self):
        self.assert_denied('bash -c "git push"')
        self.assert_denied('bash -lc "git push"')
        self.assert_denied('bash -ce "git push"')
        self.assert_denied('sh -ce "sudo ls"')
        self.assert_denied('bash -c -l "git push"')
        self.assert_denied('bash -c -- "git push"')
        self.assert_denied('bash -o pipefail -c "git push"')
        self.assert_denied('bash -co pipefail "git push"')
        self.assert_denied("sh -c 'cd /x && sudo ls'")
        self.assert_allowed('bash -c "git status"')
        self.assert_allowed('bash script.sh -c "git push"')

    def test_restore_staged_only_is_allowed(self):
        self.assert_allowed("git restore --staged foo")
        self.assert_denied("git restore --staged --worktree foo")
        self.assert_denied("git restore foo")

    def test_commands_behind_shell_syntax_are_checked(self):
        for cmd in (
            "(sudo ls)", "{ sudo ls; }", "x=$(sudo ls)", "`sudo ls`", "if true; then sudo ls; fi",
            "for d in a b; do sudo ls $d; done", "! sudo ls", "f() { sudo ls; }",
        ):
            self.assert_denied(cmd, "`sudo`")
        self.assert_denied("(git push -f origin main)")
        self.assert_allowed("(cd /x && git status)")

    def test_commands_behind_wrappers_are_checked(self):
        for cmd in (
            "time sudo ls", "nice -n 5 sudo ls", "timeout -s KILL 5 sudo ls", "env -u A sudo ls",
            "/usr/bin/env -i sudo ls", "ls | xargs -n 1 sudo rm", "find . -name a -exec sudo rm {} +", 'eval "sudo ls"',
            "nohup nice sudo ls",
        ):
            self.assert_denied(cmd, "`sudo`")
        self.assert_denied("timeout 5 bash -c 'git push'")
        self.assert_allowed("ls | xargs grep -l foo")
        self.assert_allowed("timeout 60 python3 -m unittest")
        self.assert_allowed("find . -name a -exec grep -l b {} +")

    def test_heredoc_body_is_data_unless_a_shell_reads_it(self):
        self.assert_allowed("cat > a.sh <<'E'\nsudo apt install x\nE")
        self.assert_allowed("cat > a.md <<E\nsudo ls\nE\ngit status")
        self.assert_allowed("python3 - <<'E'\nx = \"it's\"\ngit push\nE")
        self.assert_denied("cat > a.md <<E\nx\nE\nsudo ls", "`sudo`")
        self.assert_denied("cat <<A <<B\nx\nA\ny\nB\nsudo ls", "`sudo`")
        self.assert_denied("cat <<E; sudo ls\nx\nE", "`sudo`")
        self.assert_denied("bash <<E\nsudo ls\nE", "`sudo`")
        self.assert_denied("cat <<E | bash\nsudo ls\nE", "`sudo`")
        self.assert_denied("echo $((1 << 4))\nsudo ls", "`sudo`")
        self.assert_denied("cat <<< EOF\nsudo ls\nEOF", "`sudo`")

    def test_history_rewrites_and_overwrites_are_denied(self):
        for cmd in (
            "git pull --rebase", "git pull -r origin main", "git switch -C main",
            "git switch -f main", "git switch --discard-changes main", "git switch --di main", "git branch -f main HEAD~3",
            "git branch -M main", "git update-ref refs/heads/main HEAD~2", "git filter-branch --all",
            "git worktree remove -f a", "git restore --staged --work a", "git push origin refs/heads/feat/x",
        ):
            self.assert_denied(cmd)
        for cmd in (
            "git pull", "git pull --rebase=false", "git switch --detach main", "git switch -c feat/x", "git restore -S a",
            "git worktree remove a", "git branch feat/x", "git push origin refs/heads/main",
        ):
            self.assert_allowed(cmd)

    def test_amending_a_commit_is_denied(self):
        for cmd in (
            "git commit --amend", "git commit --amend --no-edit", "git -C /repo commit -q --amend -m 'fix(hooks): add x'",
            "git commit --am --no-edit", "git revert --no-edit abc && git commit --amend -m 'fix(sit): keep x'",
        ):
            with self.subTest(cmd=cmd):
                self.assert_denied(cmd, "Never amend")
        self.assert_allowed("git commit -m 'docs(rules): forbid --amend'")
        self.assert_allowed("git commit -a --allow-empty -m 'fix(hooks): add x'")
        self.assert_allowed("git revert --no-commit abc")

    def test_quotes_inside_a_heredoc_message_stay_in_the_message(self):
        def commit(options, subject):
            return "git commit %s-m \"$(cat <<'EOF'\n%s\nEOF\n)\"" % (options, subject)

        self.assert_denied(commit("--amend ", "fix(ui): say \"can't parse\" on error"), "Never amend")
        self.assert_denied(commit("", "fix(ui): say \"can't parse\"\n\nCo-Authored-By: bot"), "AI attribution")
        self.assert_allowed(commit("", 'fix(hooks): block "git commit --amend --no-edit"'))
        self.assert_allowed(commit("", "fix(ui): say \"can't parse\" on error"))
        self.assert_allowed(commit("", 'fix(ui): match \\"a\\" and \\\\n'))
        self.assert_denied("bash -c \"$(cat <<'EOF'\necho \"it's\"; sudo ls \"a b\"\nEOF\n)\"", "`sudo`")

    def test_amend_in_an_unreadable_command_is_denied(self):
        self.assert_denied("git commit --amend # it's", "Never amend")
        self.assert_denied("cd /repo && git commit -q --am --no-edit # it's", "Never amend")
        self.assert_allowed("git commit -a # it's")

    def test_substitution_keeps_the_outer_command_whole(self):
        for cmd in (
            "git push -u origin $(git branch --show-current)", 'git push origin "$(git branch --show-current)"',
            "git push origin `git branch --show-current`", "git push origin $BRANCH",
        ):
            self.assert_denied(cmd, "literal name")
        self.assert_denied("git reset $(git rev-parse X) --hard", "`git reset --hard`")
        self.assert_denied('x="$(sudo ls)"', "`sudo`")
        self.assert_denied('git commit -m "$(sudo ls)"', "`sudo`")
        self.assert_allowed('git -C "$(git rev-parse --show-toplevel)" status')
        self.assert_allowed("echo $(git log -1) `date`")

    def test_only_the_wrapped_command_is_checked(self):
        for cmd in (
            "rg -l foo | xargs grep -n sudo", "time grep -rn sudo shared/", "command -v sudo",
            "find . -name '*.pyc' -exec rm {} \\; -print", "xargs -I {} grep sudo {}",
        ):
            self.assert_allowed(cmd)
        self.assert_denied("timeout 60 mkfs.ext4 /dev/sdb1", "mkfs")
        self.assert_denied("ls | xargs -I {} sudo rm {}", "`sudo`")
        self.assert_denied("find . -exec grep -q a {} \\; -exec sudo rm {} +", "`sudo`")

    def test_quoted_heredoc_delimiter_with_punctuation(self):
        self.assert_denied("cat > f <<'END-X'\na\nEND-X\nsudo ls", "`sudo`")
        self.assert_allowed("cat > f <<'END-X'\nsudo ls\nEND-X")

    def test_restore_of_the_index_takes_other_options(self):
        self.assert_allowed("git restore --staged --source=HEAD~1 f")
        self.assert_allowed("git restore -S -s HEAD~1 f")
        self.assert_denied("git restore -SW f")

    def test_heredoc_read_by_a_container_or_eval_is_checked(self):
        for cmd in (
            "bash -c \"$(cat <<'EOF'\nls\nEOF\n); sudo ls\"",
            "docker exec -i c bash <<'EOF'\nsudo ls\nEOF",
            "bash -c \"$(cat <<'EOF'\nsudo ls\nEOF\n)\"",
            "eval \"$(cat <<'EOF'\nsudo ls\nEOF\n)\"",
        ):
            with self.subTest(cmd=cmd):
                self.assert_denied(cmd)
        self.assert_allowed("docker exec -i c tee a.md <<'EOF'\nsudo ls\nEOF")

    def test_shell_outside_the_heredoc_pipeline_does_not_read_it(self):
        for cmd in (
            "bash a.sh && git commit -m \"$(cat <<'EOF'\nfix(a): b\n\ngit push with a refspec is denied\nEOF\n)\"",
            "bash a.sh; cat > a.md <<'EOF'\nsudo ls\nEOF", "cat > a.md <<'EOF' && bash a.sh\nsudo ls\nEOF",
        ):
            with self.subTest(cmd=cmd):
                self.assert_allowed(cmd)
        self.assert_denied("cat > a.md <<'A' && bash <<'B'\ntext\nA\nsudo ls\nB", "`sudo`")

    def test_continued_lines_are_one_command(self):
        self.assert_denied("cd build && \\\n  sudo ls", "`sudo`")
        self.assert_denied("git add a && \\\n  git push --force origin main", "--force")
        self.assert_allowed("git push \\\n  origin main")

    def test_push_ignores_redirections(self):
        for tail in ("2>&1 | tail -3", "> /dev/null", ">/dev/null 2>&1", "2> $LOG", "&> a.log"):
            self.assert_allowed("git push origin main " + tail)
        self.assert_denied("git push origin feat/x 2>&1", "feature branch")
        self.assert_denied("git push origin 2>&1", "one branch")

    def test_combined_wrapper_options(self):
        self.assert_denied("find . -name b -print0 | xargs -0I {} sudo rm {}", "`sudo`")
        self.assert_denied("xargs -0n 1 sudo rm", "`sudo`")
        self.assert_denied("xargs -n1 sudo rm", "`sudo`")

    def test_very_deep_nesting_is_denied(self):
        for cmd in ("(" * 3000, "eval " * 1000):
            self.assert_denied(cmd, "nested too deeply")
        self.assert_allowed("eval " * 40 + "ls")

    def test_agy_camel_case_command_line(self):
        payload = {
            "hookEventName": "PreToolUse",
            "toolCall": {"id": "t1", "name": "run_command", "args": {"commandLine": "git push"}},
        }
        self.assertEqual(cg.evaluate(payload).get("decision"), "deny")

    def test_cli_roundtrip(self):
        script = os.path.join(os.path.dirname(__file__), "command_guard.py")
        for cmd, expected in (
            ("git status", {"decision": "allow"}),
            ("ssh aib@10.0.0.1", {"decision": "force_ask", "reason": "Confirm `ssh` command before running."}),
        ):
            proc = subprocess.run(
                [sys.executable, script],
                input=json.dumps(agy_payload(cmd)),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                check=True,
            )
            self.assertEqual(json.loads(proc.stdout), expected)


if __name__ == "__main__":
    unittest.main()
