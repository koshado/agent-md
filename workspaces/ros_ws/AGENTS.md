# ros_ws workspace rules

- **Open work lives only in `src/md_files/actions/<PART>.md`**, one list per repo or part. A new item goes into its
  part's list, never a new plan file. When a step finishes, replace it with one line under State (commit hash) or drop
  it; git and the repo docs are the history. Finished or superseded plans go to `md_files/archive/`. md_files is a
  git repo: archive with `git mv`; the user runs any `rm` there.
- **Where no metric settles it, the user's visual check decides.** For results judged by eye (a remap, an overlay),
  the user's read of the side-by-side images wins; don't argue it away with a formula that "should" be right.
