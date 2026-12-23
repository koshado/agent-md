# zmq_ws workspace rules

- **`alpha.yaml` edits are trivial.** For vision's `config/alpha.yaml` or `launch/alpha.yaml`, name the file, object
  and line to change (no proposal or separate decision).
- **Never copy config contents into notes.** Don't record `alpha.yaml` or ml_detector's `models/model_config.json`
  contents (mappings, `default_models`, detectors, classes) in md_files, actions, docs or memory; read the file when
  needed.
- **GPU measurements from real hardware only.** Record inference time, FPS or GPU-dependent numbers in notes/docs/memory
  only when measured on a vehicle or laptop (name the machine), never the dev PC or training machine.
- **Use the `bx*` aliases.** After `source <ws>/build/setup.sh`: `bxbuild <pkg>`, `bxrun <pkg> <exe> [yaml]`,
  `bxclangformat <pkg>` (no raw `bxtool_*` paths or hand-rolled clang-format). Gate a package with
  `python3 <agent-md>/shared/scripts/bx_gate.py <pkg>`: `--quick` per commit (builds only the test targets, runs the
  tests), plain once per branch (`bxbuild`, all tests), `--worktree <folder>` for a worktree.
- **Who depends on whom.** Changing one side means building and testing the other:
  - `bxschema` and `bxmw`: every package. The two must be on matching branches.
  - `ml_detector` → `vision`, logger config: `ml.detections`, `ml.heat`. `vision` matches
    `<detector_name>|<class>` exactly and skips unlisted pairs without a message.
  - `vision` → `mission`: trackers and `vision.heat.grid`; `mission` calls the `vision.srv.*` services.
  - `mission` → `ml_detector`: `ml.srv.set_detectors` with the job names in mission's `AuvConfigs.h`.
  - `drivers` → `ml_detector`, `core`: `sonar.fls.data_highres`, `camera.front_cam.*`. `simulation` publishes the same
    topics.
- **Open work lives only in `src/md_files/actions/<PART>.md`** (one list per repo/part, no new plan files). Replace
  finished steps with one line under State (commit hash) or drop them; finished/superseded plans go to
  `md_files/archive/`. `md_files` is a git repo: archive with `git mv`; the user runs any `rm` there.
- **`eval_ml` results are the user's to judge** (`ml_detector/scripts/eval_ml/`) until they say otherwise: give
  commands, don't score runs yourself. Test on the HTX pair
  `<ws>/data/2026-11-18/2026-11-18-11-55-14_utc+08_htx_dry_run_18_nov_01.bxlog` + `_02`, never
  `2026-11-10-16-46-26_utc+08_sit_fish_00`.
- **Vehicle checks only when needed, and nothing may break or clutter the vehicle:**
  - Read-only commands and plain subscribers (`bxcmd list/hz/echo`). No binds (`bxlogger play`, `bxpub`,
    `bxcmd relay`), restarts, installs, new folders or incidental writes (no `import torch`). Building or running
    anything on the Orin needs the user's OK.
  - The user runs them from the laptop over plain `ssh` (no `sshaib`, no dev-PC paths), piped to an absolute `tee`
    path on the laptop. Each ssh call asks for a password: batch into 1–2 calls per machine, no placeholders.
  - No downloads on the vehicle: fetch on the laptop, `scp` in, delete temp files in the same command list.
- **Team repos** (`bxmw`, `vision`, `mission`, `bxschema`): read directly when needed, change only what our work
  requires, propose other fixes. Flag suspected issues in chat (no findings file).
- **Visual checks:** where no metric settles it (remap, overlay), the user's read of side-by-side images wins.
