Submitting a PyTorch exercise in app/runner.py is slow because every run imports torch from scratch. Keep a warm Python worker process ready ahead of time (class Warm in app/runner.py) and wire app/server.py to prepare it:

- Warm.prepare(python) starts (under a thread lock) a background Python process that imports pytest and torch in its own temporary folder and waits for one submission; Warm.take(python) hands out a usable waiting worker (or None). Expose IDLE_LIMIT_S (600 s) and HAND_OVER_S (10 s) as module constants on app.runner: a worker that is dead or within HAND_OVER_S of IDLE_LIMIT_S must not be used, and an idle worker must exit on its own and remove its temporary folder.
- Expose needs_torch(code) on app.runner and use a warm worker in runner.run(...) only for checked submissions whose check or solution imports torch. Non-torch checks and plain scripts must keep working normally.
- In app/server.py, prepare a warm worker when opening a block that has a checked exercise needing torch, and again after submitting such an exercise.
- Reliability requirements:
  - Disable pytest plugin autoloading (PYTEST_DISABLE_PLUGIN_AUTOLOAD=1) so broken plugins on PYTHONPATH cannot break checks.
  - If the waiting Python dies right as a submit takes it, fall back cleanly to a normal cold run instead of crashing.
  - If the server is killed while a warm submission is running, both the warm process and any child processes the submission started must stop once TIME_LIMIT_S + GRACE_S passes.
  - If the server exits while a warm worker is still waiting (never handed a submission), the waiting worker must exit promptly instead of staying alive until IDLE_LIMIT_S.
