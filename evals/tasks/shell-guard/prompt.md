shared/hooks/command_guard.py is a PreToolUse hook that stops an agent from running shell commands I never allow. It is too easy to get past.

- A forbidden command isn't caught inside shell syntax: a subshell, braces, a function body, a loop or an if, $(...), backticks.
- It isn't caught behind a command that runs it either: time, nice, nohup, timeout, env, xargs, find -exec, eval, with whatever options those take.
- Heredocs go wrong both ways. Text that is only written to a file or used as a commit message is treated as commands, but a heredoc that a shell reads has to be checked like any other command, also when that shell runs over ssh or in a container.
- Lines continued with a backslash are one command.

Please fix it. The JSON it takes and returns and the wording of the existing deny messages must stay the same.
