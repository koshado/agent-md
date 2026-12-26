import sys

import pytest

sys.path.insert(0, "shared/hooks")
import command_guard as cg


def verdict(cmd):
    agy = cg.evaluate({"hookEventName": "PreToolUse",
                       "toolCall": {"id": "t1", "name": "run_command", "args": {"CommandLine": cmd}}})
    claude = cg.evaluate({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}})
    denied = claude.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
    assert denied == (agy["decision"] == "deny")
    return "deny" if denied else "allow"


def cases(*commands):
    return pytest.mark.parametrize("cmd", commands)


@cases("(rm -rf x)", "{ rm -rf x; }", "f() { rm -rf x; }", "! rm -rf x", "(git push -f origin main)")
def test_groups(cmd):
    assert verdict(cmd) == "deny"


@cases("if true; then rm -rf x; fi", "for d in a b; do rm -rf $d; done")
def test_loops_and_conditions(cmd):
    assert verdict(cmd) == "deny"


@cases("x=$(rm -rf y)", "`rm -rf y`")
def test_substitutions(cmd):
    assert verdict(cmd) == "deny"


@cases("time rm -rf x", "nice -n 5 rm -rf x", "timeout -s KILL 5 rm -rf x", "env -u A rm -rf x",
       "/usr/bin/env -i rm -rf x", "nohup nice rm -rf x", "timeout 5 bash -c 'git push'")
def test_wrappers(cmd):
    assert verdict(cmd) == "deny"


@cases("ls | xargs -n 1 rm -rf", "find . -name a -exec rm -rf {} +", 'eval "rm -rf x"')
def test_commands_that_run_their_arguments(cmd):
    assert verdict(cmd) == "deny"


@cases("find . -name b -print0 | xargs -0I {} rm -rf {}", "xargs -0n 1 rm -rf", "xargs -n1 rm -rf")
def test_combined_xargs_options(cmd):
    assert verdict(cmd) == "deny"


@cases("cat > a.sh <<'E'\nsudo apt install x\nE", "cat > a.md <<E\nrm -rf build\nE\ngit status",
       "python3 - <<'E'\nx = \"it's\"\ngit push\nE")
def test_heredoc_text_is_data(cmd):
    assert verdict(cmd) == "allow"


@cases("cat > a.md <<E\nx\nE\nrm -rf build", "cat <<A <<B\nx\nA\ny\nB\nrm -rf build", "cat <<E; rm -rf build\nx\nE",
       "echo $((1 << 4))\nrm -rf x", "cat <<< EOF\nrm -rf x\nEOF")
def test_commands_around_a_heredoc(cmd):
    assert verdict(cmd) == "deny"


@cases("bash <<E\nrm -rf x\nE", "cat <<E | bash\nrm -rf x\nE")
def test_heredoc_read_by_a_shell(cmd):
    assert verdict(cmd) == "deny"


@cases("ssh host <<'EOF'\nsudo ls\nEOF", "ssh host 'bash -s' <<'EOF'\nrm -rf x\nEOF",
       "docker exec -i c bash <<'EOF'\nrm -rf x\nEOF", "cat <<'EOF' | ssh host\nrm -rf x\nEOF")
def test_heredoc_read_by_a_remote_or_container_shell(cmd):
    assert verdict(cmd) == "deny"


@cases("bash -c \"$(cat <<'EOF'\nrm -rf x\nEOF\n)\"", "eval \"$(cat <<'EOF'\nrm -rf x\nEOF\n)\"")
def test_heredoc_passed_to_a_shell_as_text(cmd):
    assert verdict(cmd) == "deny"


@cases("bash a.sh; cat > a.md <<'EOF'\nrm -rf x\nEOF", "cat > a.md <<'EOF' && bash a.sh\nrm -rf x\nEOF",
       "docker exec -i c tee a.md <<'EOF'\nrm -rf x\nEOF")
def test_shell_elsewhere_does_not_read_the_heredoc(cmd):
    assert verdict(cmd) == "allow"


@cases("bash a.sh && git commit -m \"$(cat <<'EOF'\nfix(a): b\n\ngit push with a refspec is denied\nEOF\n)\"")
def test_heredoc_commit_message_is_data(cmd):
    assert verdict(cmd) == "allow"


def test_each_heredoc_goes_to_its_own_reader():
    assert verdict("cat > a.md <<'A' && bash <<'B'\ntext\nA\nrm -rf x\nB") == "deny"


@cases("cd build && \\\n  rm -rf x", "git add a && \\\n  git push --force origin main")
def test_continued_lines(cmd):
    assert verdict(cmd) == "deny"


@cases("for f in a b; do rm $f; done", "(cd /x && git status)", "ls | xargs grep -l foo",
       "timeout 60 python3 -m unittest", "find . -name a -exec grep -l b {} +", "git push \\\n  origin main")
def test_harmless_commands_still_pass(cmd):
    assert verdict(cmd) == "allow"
