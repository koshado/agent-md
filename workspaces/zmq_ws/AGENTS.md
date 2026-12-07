# zmq_ws workspace rules

- **alpha.yaml edits are trivial.** When work needs a change to vision's `config/alpha.yaml` or `launch/alpha.yaml`,
  name the file, the object and the line to change. No proposal, no separate decision.
- **Never copy config contents into notes.** Don't record what `alpha.yaml` or ml_detector's
  `models/model_config.json` holds (key-to-`.dat` mappings, `default_models`, detector blocks, class lists) in
  md_files, actions lists, docs or memory. They change often; read the file when the value matters.
- **Record GPU-dependent measurements only from real-world hardware.** Model inference time, FPS and other numbers
  that swing with the GPU, driver or load go into md_files, actions lists, docs or memory only when measured on a
  vehicle or the laptop, never on the dev PC or a training machine. Name the machine with the number.
- **Use the bx aliases.** After `source <ws>/build/setup.sh` (workspace path in `WORKSPACE.md`): `bxbuild <pkg>`, `bxrun <pkg> <exe> [yaml]`,
  `bxclangformat <pkg>`. No raw `bxtool_*` paths or hand-rolled clang-format. Only on bxmw `dev_stable` without a
  sourced `setup.sh`: `python3 src/bxmw/scripts/toolkit/bxtool_*.py` from the workspace root.
- **Open work lives only in `src/md_files/actions/<PART>.md`**, one list per repo or part. A new item goes into its
  part's list, never a new plan file. When a step finishes, replace it with one line under State (commit hash) or drop
  it; git and the repo docs are the history. Finished or superseded plans go to `md_files/archive/`. md_files is in no
  git repo, so the user runs any `mv`/`rm` there.
- **eval_ml results are the user's to judge** (ml_detector `scripts/eval_ml/`) until they say otherwise: give the
  commands, don't score the run yourself. Test runs use the HTX pair
  `<ws>/data/2026-11-18/2026-11-18-11-55-14_utc+08_htx_dry_run_18_nov_01.bxlog` + `_02`, never
  `2026-11-10-16-46-26_utc+08_sit_fish_00`.
- **Vehicle checks only when the task needs them**, and nothing may break or clutter the vehicle:
  - Read-only commands and plain subscribers (`bxcmd list/hz/echo`). No binds (`bxlogger play`, `bxpub`,
    `bxcmd relay`), restarts, installs, new folders or incidental writes (no `import torch`). Building or running
    anything on the Orin needs the user's go-ahead.
  - The user runs them from the laptop over plain ssh (no `sshaib` aliases, no dev-PC paths), output piped to an
    absolute `tee` path on the laptop. Each ssh call asks for a password, so batch checks into one or two calls per
    machine. No placeholders in runnable blocks.
  - No package downloads on the vehicle: fetch on the laptop and `scp` in. A fix deletes its temp files in the same
    command list.
- **Team repos** (bxmw, vision, mission, bxschema): read their code directly when a task needs it. Change only what
  our work needs; propose other fixes instead of making them. GROUND-RULES repos follow their own process unless the
  user says to use ours. Something in a team repo that looks wrong: flag it to the user in chat, and the user decides
  what to do with it. No findings file.
- **Where no metric settles it, the user's visual check decides.** For results judged by eye (a remap, an overlay),
  the user's read of the side-by-side images wins; don't argue it away with a formula that "should" be right.
