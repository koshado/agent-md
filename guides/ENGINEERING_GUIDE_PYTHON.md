# Engineering Guide: Offline ML in Python

A working guide for teams that train and evaluate models in Python and deploy them to robots through a native
runtime. It is distilled from well-reviewed books, peer-reviewed papers and standards; [Sources](#sources) lists
them and how they were vetted.

**How to read a principle.** Each one states the rule, then:
- **Why:** the failure it prevents.
- **How:** what to do in practice.
- **Example:** where code helps.
- **Limits:** where the rule stops applying.

Sources are in brackets. **[added]** marks points that come from field practice rather than a listed source.
Examples stay compatible with Python 3.8+ (add `from __future__ import annotations` when using `|` type hints on
older targets) and leave out the obvious imports (`numpy as np`, `pandas as pd`, `torch`, `yaml`, `pathlib.Path`).

## Scope

- **Target system:** offline Python. That means training, evaluation, dataset building, interactive annotation/review
  tools and workflow scripts. Nothing here runs on the robot, so speed matters for human responsiveness and iteration,
  not for hard deadlines.
- **What the models are for:** they are exported (for example TorchScript or ONNX) and run in a native runtime on the
  robot. That code is written and maintained separately.
- **The data:** it comes from real sensors. Datasets are often small, collected over few sessions, and mixed across
  sensor models and settings.
- **Where failures tend to happen:** in this kind of work, the costly ones are rarely a crash. They are silent:
  - the model sees different input on the robot than in training;
  - an evaluation leaks;
  - a model can't be rebuilt;
  - a pipeline setting quietly does nothing.

  That is why boundaries and evaluation come first here.

## Contents

1. [Boundaries with the deployed system](#1-boundaries-with-the-deployed-system)
2. [Data and evaluation](#2-data-and-evaluation)
3. [Pipeline code](#3-pipeline-code)
4. [Testing](#4-testing)
5. [Changing code safely](#5-changing-code-safely)
6. [AI-assisted development](#6-ai-assisted-development)
7. [Where principles pull against each other](#7-where-principles-pull-against-each-other)
8. [When the scope changes](#8-when-the-scope-changes)
9. [Sources](#sources)

---

## 1. Boundaries with the deployed system

### 1.1 Train on what the robot will see [Huyen; added]

**Why.** A model learns the exact input it was trained on: the resize interpolation, the colour order, the
normalisation, the projection from sensor data to image, the range scaling. If the robot builds that input even
slightly differently, nothing crashes. The model performs worse in the field than in evaluation, and the cause
is invisible from the metrics. This is training–serving skew, a common silent failure in robotics ML.

**How.**
- **The deployed code path is the reference.** Wherever possible, evaluate by running the robot's native
  preprocessing and inference offline on recordings, not a Python reimplementation of them.
- **Keep a parity test** wherever Python preprocessing stays, for example for training speed:
  1. Export the deployed path's tensors for a fixed set of recorded frames.
  2. Run the same frames through the Python code.
  3. Compare the two within a tolerance.

  Run it whenever either side changes.
- **Read facts from the data, never from names.** Don't infer the sensor model, range setting or resolution from a
  file name, a folder name or an image size. Naming conventions drift, and frames get resampled upstream.
- **Write the input contract into the model artifact,** so the robot can check it at load time (§1.5).

**Example.**
```python
import numpy as np

def test_preprocessing_matches_deployed(reference_frames, deployed_tensors):
    """deployed_tensors were written by the native runner for the same recorded frames."""
    assert len(reference_frames) > 0
    assert len(reference_frames) == len(deployed_tensors)
    for frame, expected in zip(reference_frames, deployed_tensors):
        np.testing.assert_allclose(preprocess(frame), expected, atol=1e-3)
```

**Limits.** Bit-exact parity across libraries is rarely possible. Choose a tolerance for each stage and treat any
drift beyond it as a bug, not noise.

### 1.2 Every shipped model can be rebuilt [Huyen; Slatkin; PEP 751]

**Why.** A model nobody can retrain can't be fixed, only replaced. Usually the model was trained from an
uncommitted working tree, an unrecorded dataset version or an unpinned environment.

**How.**
- **Store provenance in the artifact.** Each training run writes, into the model's metadata:
  - the commit and whether the tree was dirty (with the diff if so);
  - the dataset manifest's hash;
  - the full resolved configuration;
  - the seeds;
  - the versions of the key libraries.
- **Refuse dirty trees for runs that can ship.** A run that may ship refuses to start when `git status --porcelain`
  prints anything. That covers untracked files as well as changes; `git diff` alone misses a new, uncommitted
  module.
- **Keep the commit reachable.** Tag the commit of every shipped model, because squash merges and deleted branches
  otherwise lose it. Rebuilding also needs the dataset snapshot and the lock file, so the artifact records both.
- **Lock each environment** (`uv`, `pip-tools`, `poetry` or a container). Since 2025 Python has a standard lock-file
  format, `pylock.toml` (PEP 751). Tool support is still growing: pip can write it and install from it
  (experimental), PDM writes it, and uv exports it and can install from it (preview) while keeping `uv.lock` as its
  own format.
- **Version datasets like code.** Use an immutable snapshot plus a content-hashed manifest, so "the dataset" always
  means one exact set of files and labels.

**Example.**
```python
import subprocess

def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout

def git_state() -> dict:
    status = git("status", "--porcelain")  # tracked changes and untracked files
    return {
        "commit": git("rev-parse", "HEAD").strip(),
        "dirty": bool(status),
        "status": status,
        "diff": git("diff", "HEAD"),
        "untracked": git("ls-files", "--others", "--exclude-standard").split(),
    }
```

### 1.3 Configuration that nothing reads fails loudly [added; Sculley]

**Why.** A library's major-version upgrade can rename keyword arguments. If the library swallows unknown arguments
(through `**kwargs`, or with a warning nobody reads), the old names silently do nothing. The same happens with a
typo in a YAML key or a field the code stopped reading. A feature such as augmentation can stay switched off for
months, and every metric still looks plausible.

**How.**
- **Load configuration into validated models** (§3.1). An unknown or misspelt key, or a value of the wrong type,
  then stops the run.
- **Check third-party parameters before passing them on.** For a library call driven by configuration, compare the
  keys with the callable's signature, and raise on any key it doesn't accept.
- **Make warnings errors.** Turn that library's warnings into errors in training runs, so a "parameter ignored"
  warning stops the run: `warnings.filterwarnings("error", module="<library>")`. Filter by module or category;
  turning every warning into an error also trips on unrelated deprecation warnings.
- **Look at the output.** On every run, write one transformed batch to images and look at it. Pinned versions help,
  but they don't catch the problem on the day you upgrade.

**Example.**
```python
import inspect

def build(factory, params: dict):
    signature = inspect.signature(factory)
    if any(p.kind is p.VAR_KEYWORD for p in signature.parameters.values()):
        raise TypeError(f"{factory.__name__} takes **kwargs; check its parameters by hand")
    unknown = set(params) - set(signature.parameters)
    if unknown:
        raise TypeError(f"{factory.__name__} does not accept {sorted(unknown)}")
    return factory(**params)
```

**Limits.** This applies to configuration, which is read once at start-up. Bad individual samples are a different
case (§7).

### 1.4 Design for the deployment target from the start [Huyen]

**Why.** A model that trains well but can't run on the robot is wasted work. The usual blockers are an operator the
oldest inference runtime doesn't support, a memory footprint too large for the smallest board, and dynamic shapes
the runtime handles badly. All of them are cheap to check early and expensive to discover late.

**How.**
- Before training a new architecture, export an untrained version and load it in the **oldest** runtime version you
  deploy to. Keep that export-and-load step in CI.
- Check the exported model's outputs, not only that it loads. Run the eager model and the exported one on the same
  recorded frames, and compare within a tolerance. Tracing freezes control flow, and runtimes and operator-set
  versions differ on operators such as resize.
- Measure memory and latency on the smallest target, counting the other models that share it.
- Prefer fixed input shapes. Decide on quantisation before training, not after.

### 1.5 The model's inputs and outputs are a declared contract [Sculley; Mitchell 2019; Winters]

**Why.** Downstream code binds to whatever the model emits: class order, score ranges, output layout. Sculley calls
these *undeclared consumers*. Hyrum's Law says such dependencies form whether or not anyone documents them. Reorder
two classes and the robot misreads every detection, without an error.

**How.**
- Write the contract into the artifact's metadata. It is the machine-readable counterpart of the model card (§2.8):
  - the class names, in output order;
  - the output layout;
  - the score semantics;
  - the recommended threshold, chosen on the validation split (§2.1);
  - the input specification from §1.1.
- Embed it in the artifact itself, so it can't get separated from the weights. TorchScript takes it as an extra file
  when saving (`torch.jit.save(model, path, _extra_files={"metadata.json": json.dumps(metadata)})`); ONNX keeps it
  in `metadata_props` (`onnx.helper.set_model_props`).
- Consumers map classes by name, never by index. The deployed side reads the name list once at load time and maps it
  to its own types.
- Changing the contract (adding, removing or reordering classes, changing the input) bumps a version that the
  deployed side checks.

**Example.**
```python
metadata = {
    "contract_version": 3,
    "classes": ["background", "person", "vehicle"],  # output order
    "score": "sigmoid probability per class",
    "recommended_threshold": 0.45,  # chosen on the validation split
    "input": {"sensor_model": spec.sensor_model, "size_px": [spec.width_px, spec.height_px],
              "range_max_m": spec.range_max_m, "preprocessing_version": PREPROCESSING_VERSION},
    "provenance": {"git": git_state(), "dataset_sha256": manifest_hash, "lock_file_sha256": lock_hash,
                   "config": config.model_dump()},
}
```

### 1.6 Units, frames and time in data [Fowler (primitive obsession); added]

**Why.** A column called `range` or `stamp` doesn't say metres or millimetres, milliseconds or nanoseconds. Mixing
them gives plausible numbers and wrong models.

**How.**
- Put the unit in every name: `range_m`, `bearing_rad`, `stamp_ns`. Use SI by default.
- Keep timestamps as integer nanoseconds since the Unix epoch, end to end. Convert only for display.
- Use `typing.NewType` where values of the same base type must not mix (`SessionId`, `FrameId`).
- State frame conventions (which axis points where) once, in the dataset documentation (§2.8).

---

## 2. Data and evaluation

### 2.1 Split by what leaks [Huyen; Kapoor & Narayanan 2023]

**Why.** Adjacent frames from one recording are nearly identical. A random frame-level split puts near-duplicates
on both sides, and test scores measure memory, not generalisation. Kapoor & Narayanan's survey of published reports
found leakage affecting at least 294 papers across 17 fields; that is a lower bound, not a prevalence. In one of
their case studies, fixing the leakage removed the ML model's advantage over decades-old baselines.

**How.**
- **Split by session, recording, robot or site.** Check that the ID you group on really means one session: IDs
  assigned per file or per export often don't.
- **Use three splits, all by group: train, validation, test.** The threshold, the stopping epoch, the model choice
  and the hyperparameters all come from validation. The test set is read once per decision; tuning on it is itself
  leakage.
- **With few sessions,** one 80/20 split may put a single session, or no example of some class, in the test set.
  Use grouped cross-validation stratified by class (`StratifiedGroupKFold`) or leave-one-session-out, and check that
  every class appears in every fold.
- **Watch for the other leakage types in their taxonomy:**
  - preprocessing fitted on all the data before the split (normalisation statistics, vocabularies);
  - duplicates across splits;
  - temporal leakage: training on data recorded after the data you test on;
  - features that wouldn't exist at prediction time;
  - a test set drawn from a different distribution than deployment.
- **Fill in their "model info sheet"** for any model whose results will be relied on.

**Example.**
```python
from sklearn.model_selection import StratifiedGroupKFold

session_ids = np.asarray(session_ids)
folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=0)
for train_idx, test_idx in folds.split(frames, labels, groups=session_ids):
    assert not set(session_ids[train_idx]) & set(session_ids[test_idx])
    # carve the validation split out of train_idx the same way: by session
```

### 2.2 Check for shortcuts and confounds [Geirhos 2020; added]

**Why.** A network learns the easiest rule that separates its training labels. That rule may be something you
never meant it to use: the range at which objects of one class happened to be recorded, the sensor model, the site,
the time of day. Such shortcuts score well on a test set drawn the same way and fail in deployment. Small, mixed
datasets make them likely.

**How.**
- **Probe the data.** Train a simple model on the nuisance variables alone, without the sensor data.
  - If it scores well, the label is predictable from the nuisance, and your test set can't tell a shortcut from real
    signal: a model could score well by using the nuisance alone.
  - A high probe score doesn't prove the model uses the shortcut.
  - A low one doesn't clear it either, because shortcuts inside the data (background, texture, sensor artefacts)
    aren't in your list.
- **Test the model itself.** Score it within nuisance strata (per range band, per sensor model, per site), or on a
  set where nuisance and label are decorrelated. A model that separates the classes only across strata, and not
  within them, learned the shortcut.
- **Leave out what the split already controls.** Under a site-grouped split the test sites are unseen, so `site_id`
  tells the probe nothing.
- **Fix it mainly in the data:** collect each class across the nuisance variables, or balance them. Augmentation
  that varies the nuisance, or reweighting, can help too. A different architecture alone rarely removes a shortcut
  that the data offers.

**Example.**
```python
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

# Probe: is the label predictable from nuisance alone? (binary labels; IDs as small non-negative integers)
nuisance = ["range_m", "sensor_model_id", "hour_of_day"]  # site_id left out: the split is by site
probe = HistGradientBoostingClassifier(categorical_features=[False, True, False])
probe.fit(train[nuisance], train["label"])
print("nuisance-only AUC", roc_auc_score(test["label"], probe.predict_proba(test[nuisance])[:, 1]))

# Model: does it still separate the classes within each range band?
bands = pd.cut(test["range_m"], bins=[0, 5, 10, 20, 50])
for band, part in test.groupby(bands, observed=True):
    if part["label"].nunique() == 2:
        print(band, roc_auc_score(part["label"], part["model_score"]))
```

### 2.3 Slice the evaluation [Huyen]

**Why.** A good aggregate score hides slices where the model fails, such as far range, low light, one sensor model
or a new site. The robot meets those slices in the field.

**How.**
- Report every metric per slice (sensor model, range band, environment, lighting, site) next to the aggregate.
- Keep the slice definitions in code, so every evaluation uses the same ones.
- **Give every number an uncertainty [added].** With few sessions, per-slice metrics are noisy, and which sessions
  landed in the test set often moves the result more than the model change did. Bootstrap whole sessions, not
  frames, to get confidence intervals. Set a minimum slice size, below which a slice is reported as "too small to
  judge".
- A model that improves the aggregate but regresses a slice that matters, by more than its interval, isn't an
  improvement.

**Example.**
```python
def session_bootstrap_ci(df, metric, *, rng: np.random.Generator, n: int = 1000) -> tuple[float, float]:
    sessions = df["session_id"].unique()
    scores = []
    for _ in range(n):
        picked = rng.choice(sessions, size=len(sessions), replace=True)
        sample = pd.concat([df[df["session_id"] == s] for s in picked])
        scores.append(metric(sample))
    low, high = np.percentile(scores, [2.5, 97.5])
    return float(low), float(high)
```

### 2.4 Train more than one seed [D'Amour 2022; added]

**Why.** The same pipeline with a different random seed can produce models with equal test scores and very
different behaviour on shifted data. D'Amour et al. call this *underspecification*, and showed it in five domains.
One run's result may be luck.

**How.**
- Train three to five seeds for any decision that matters.
- Compare them per slice and under stress tests (noise, blur, shifts), not only in aggregate.
- Report the spread. A difference between two configurations that is smaller than the seed spread, or inside the
  session-bootstrap interval (§2.3), is not a difference.
- The number of seeds is a practical choice, not a figure from the paper: enough to see the spread, at a cost you
  can afford.

### 2.5 Behavioural tests for models [Ribeiro 2020]

**Why.** Accuracy says how often the model is right, not which behaviours it has. CheckList borrows test types from
software testing to check behaviours directly.

**How.** Write three kinds of test:
- **Minimum functionality:** simple, clear cases the model must get right.
- **Invariance:** a change that must not move the output, such as a small shift, sensor noise or a brightness change
  within the operating range.
- **Directional:** a change that must move the output in a known direction, such as occluding the object lowering
  the confidence.

Run them in the evaluation job for every candidate model, next to the metrics. They need a trained model and real
frames, so they don't belong in the fast unit-test suite (§4.1).

**Example.**
```python
def test_small_shift_keeps_detections(model, reference_frame):
    base = model(reference_frame)
    shifted = model(np.roll(reference_frame, shift=2, axis=1))
    assert match_rate(base, shifted, iou=0.5) >= 0.95
```

### 2.6 Evaluate at the operating point and at the level the system acts on [Huyen; added]

**Why.**
- Training logs often report the best F1 over all thresholds. The robot runs at one fixed threshold, so that number
  describes a model nobody deploys.
- Downstream stages change what an error costs. A tracker that needs several consecutive hits ignores a one-frame
  false positive, but a persistent false positive becomes a track that something acts on.

**How.**
- Choose the deployed threshold on the validation split (§2.1). Then read precision and recall at that threshold on
  the test split.
- Where a downstream stage filters errors, also score the output after that stage, by replaying recordings through
  it.

### 2.7 Watch the data, not only the metrics [Sambasivan 2021; Sculley]

**Why.** An interview study with practitioners (CHI 2021) describes *data cascades*: data problems that compound
downstream, show up late, and are often avoidable. Physical-world data is a common trigger. A model trained on clean
data meets dirt, shadows, bad lighting, a sensor knocked out of alignment, a new site or a firmware update. Cascades
caused by drift took the longest to surface, usually in production.

**How.**
- Look at raw samples regularly, especially new sessions.
- Record sensor configuration and firmware with every recording.
- Track simple input statistics per session (brightness, range distribution, point density), so that drift shows up
  as a number before it shows up as a failure.
- Treat labelling and data collection as engineering work, with owners and reviews.

**Limits.** The study is qualitative, so take the pattern from it, not percentages.

### 2.8 Document datasets and models [Gebru 2021; Mitchell 2019]

**Why.** Months later, nobody remembers how a dataset was collected, what it leaves out, or which slices a model was
tested on. Undocumented gaps become wrong assumptions.

**How.**
- **A datasheet per dataset:**
  - how and where it was collected;
  - the sensors and settings;
  - the labelling rules;
  - what it doesn't cover;
  - known label gaps.
- **A model card per model:**
  - intended use;
  - the training data;
  - results per slice;
  - known failure modes.
- The machine-readable parts go into the artifact's metadata (§1.5). The datasheet and model card are the
  human-readable parts.

### 2.9 Changing anything changes everything [Sculley]

**Why.** A model entangles all its inputs. A new normalisation constant, a different resize mode or a revised label
rule shifts the behaviour of the whole model, not only one feature.

**How.**
- Treat preprocessing constants and label rules as a versioned contract (§1.5).
- Change them in their own commit, and re-run the full evaluation, slices included.
- Never mix such a change with a model change in one experiment.

---

## 3. Pipeline code

### 3.1 Typed, immutable configuration [Ramalho; Sculley]

**Why.** Nested dictionaries (`cfg["model"]["lr"]`) accept any key, so typos create new keys silently. Sculley notes
that ML configuration often grows larger and harder to verify than the code itself (configuration debt).

**How.**
- **Validate on load.** Use a tool that checks keys *and* types, all the way down:
  - **Pydantic** models with `extra="forbid"`. Pydantic ignores unknown keys by default, so that setting is
    required. Each nested section is its own model with the same setting.
  - **Plain dataclasses** reject unknown top-level keys, but check no types. YAML reads `1e-3` as the string
    `"1e-3"`, a list stays a list in a tuple field, and nested sections stay plain dicts. If you use dataclasses,
    add a type check in `__post_init__` and build nested sections recursively.
- Freeze configs after loading, and review them like code.
- Avoid stacks of copy-pasted YAML with hidden overrides. Derive variants in code, and validate each variant again.

**Example.**
```python
from pydantic import BaseModel, ConfigDict

class TrainConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    learning_rate: float
    epochs: int
    input_size_px: tuple[int, int]
    seed: int = 0

config = TrainConfig.model_validate(yaml.safe_load(path.read_text()))  # unknown key or bad type -> ValidationError
sweep = [TrainConfig.model_validate({**config.model_dump(), "learning_rate": lr}) for lr in (1e-3, 3e-4)]
```
Pydantic's `model_copy(update=...)` skips validation. That is why the sweep validates a new dict instead.

### 3.2 Keyword-only arguments [Slatkin]

**Why.** Evaluation and training functions collect many numeric parameters. Positional calls make it easy to swap
two thresholds silently.

**How.** Put a `*` before the parameters that must be named.

**Example.**
```python
def evaluate(model, dataset, *, score_threshold: float, iou_threshold: float) -> Report: ...
```

### 3.3 `raise` for input, `assert` for invariants [Slatkin; McConnell]

**Why.** `assert` statements disappear under `python -O`. Input validation written with `assert` vanishes in
exactly the runs you didn't watch.

**How.**
- Validate outside input with an explicit `raise`, and say what was expected: files, recordings, configs and
  arguments from callers.
- Keep `assert` for conditions that only a bug in your own code can break.
- In tests, `assert` is the normal tool.

**Example.**
```python
if image.ndim != 3:
    raise ValueError(f"expected an HxWxC image, got shape {image.shape}")
```

### 3.4 Inject dependencies [Slatkin]

**Why.** Code that hard-codes paths, reads the clock, creates its own random generator or opens cloud storage can
only run in one place, and only with real data.

**How.** Pass paths, random generators, clocks and storage clients in as arguments. The same pipeline code then runs
in a unit test on tiny synthetic tensors, with no GPU and no dataset.

**Example.**
```python
def build_dataset(*, root: Path, rng: np.random.Generator, read_bytes=Path.read_bytes) -> Dataset: ...
```

**Limits.** A generator stored on a dataset is copied into every data-loader worker. All workers then draw the same
stream, and non-persistent workers replay it every epoch. Create each worker's generator inside the worker, from the
seed the loader gives it:
```python
def seed_worker(worker_id: int) -> None:
    info = torch.utils.data.get_worker_info()
    info.dataset.rng = np.random.default_rng(info.seed)  # differs per worker and per epoch; reproducible

loader = DataLoader(dataset, num_workers=4, worker_init_fn=seed_worker,
                    generator=torch.Generator().manual_seed(config.seed))
```

### 3.5 Stream large data [Ramalho]

**Why.** Recordings and datasets outgrow memory. Loading them into lists works on a sample and fails on the full
set.

**How.** Read with generators and iterators that yield one record at a time, and compose stages lazily.

**Example.**
```python
def frames(recording: Path) -> Iterator[Frame]:
    with open_recording(recording) as reader:
        for record in reader:
            yield decode(record)
```

### 3.6 Parallel work: processes first [Ramalho; PEP 779]

**Why.** In the default CPython build, the global interpreter lock (GIL) stops threads from running Python code in
parallel. NumPy, PyTorch and I/O release it, but pure-Python decoding and augmentation don't.

**How.**
- Use processes for CPU-bound Python work, for example data-loader workers or `multiprocessing`.
- Pass file paths to workers rather than data, so each worker opens its own reader. That avoids pickling large
  arrays between processes.
- Since Python 3.14, a free-threaded build without the GIL is officially supported, but it is optional, not the
  default. Rely on threads for CPU work only after checking that every compiled dependency supports that build.

### 3.7 Clean-up and aliasing [Ramalho]

**Why.** GPU memory, file handles and temporary directories leak when an exception skips the clean-up. Shared
references surprise people: mutable default arguments are created once and shared between calls, and NumPy slices
are views of the same memory.

**How.**
- Manage resources with `with` statements and `contextlib`.
- For user-authored files (annotations, labels, configs), write to a temporary file in the same directory, call
  `flush()` and `os.fsync()`, then `os.replace()` so a crash or interrupt never leaves a truncated file.
- Never use truthiness on NumPy arrays (`if not arr:` raises `ValueError` on multi-element arrays); check
  `arr is None or arr.size == 0`.
- Never use a mutable default argument; default to `None` and create the value inside.
- Call `.copy()` when you mean a copy of an array. For a nested dict or config, `.copy()` is shallow: use
  `copy.deepcopy`, or derive a new validated config (§3.1).

**Example.**
```python
def add_label(label, labels=None):
    labels = [] if labels is None else labels  # a new list per call, not one shared list
    labels.append(label)
    return labels
```

### 3.8 Type hints where code is shared [Ramalho]

**Why.** Dynamic typing breaks down as more people share the code: a wrong argument type surfaces as a confusing
error three calls deeper, or as a silently wrong result.

**How.**
- Add type hints and run `mypy` or `pyright` on shared modules first: dataset builders, evaluation, export. Extend
  the check as more code becomes shared.
- Use types to state intent: `NewType` for IDs, enums for fixed sets, dataclasses or validated models for records.

### 3.9 One pipeline, organised by purpose [Sculley; Slatkin]

**Why.** Ad-hoc conversion scripts per experiment grow into a *pipeline jungle*: most of the code is fragile data
plumbing, and nobody knows which path produced which dataset. A `utils.py` becomes a dumping ground with no single
job.

**How.**
- Keep one ingestion path and one dataset format.
- Organise code into packages named for their job (`datasets`, `evaluation`, `export`), with clear dependencies
  between them.
- Retire a one-off script once its job is folded into the pipeline.

### 3.10 Prune dead experiments [Sculley; Winters]

**Why.** `if use_v2_loss:` branches pile up. Each one doubles the paths through the code, and their interactions go
untested.

**How.**
- Once an experiment is decided, delete the losing branch in its own commit. A flag with only one value still in
  use is dead code.
- Prefer append-only, data-driven config structures over accumulating one-off boolean flags or hard-coding today's
  model list.
- Version control keeps the history. Each shipped model's tagged commit, dataset snapshot and lock file (§1.2)
  rebuild it.

### 3.11 Vectorise first; go native only when needed [Slatkin]

**Why.** Python loops over pixels or points are slow. Bindings to native code, on the other hand, are a second build
system to maintain.

**How.**
1. Profile.
2. Vectorise with NumPy or PyTorch.
3. Only then consider native extensions.

For parity with the robot (§1.1), running the deployed native binary offline is often simpler than maintaining
Python bindings to it.

### 3.12 Deep modules, no speculative abstraction [Ousterhout; Fowler]

**Why.** Many small classes that only make sense together, or a base class with one subclass, add indirection
without hiding anything. That is particularly tempting in ML code "for future experiments".

**How.**
- Give each module a narrow interface over substantial work, shaped for the uses you know of. Ousterhout calls
  these "somewhat general-purpose" modules.
- Add an abstraction (a base class, a plugin point, an option) when a second implementation exists, not before.
  Duplicate once; abstract on the third occurrence: the "rule of three", which *Refactoring* credits to Don Roberts.

### 3.13 Names say what a thing is [Ousterhout; McConnell]

**Why.** A name is the documentation every reader sees first. A vague one (`data`, `tmp`, `x`, `process()`) makes
each reader open the body to learn what it holds or does.

**How.**
- Name a variable for what it holds and a function for what it does or returns: `retry_limit`, not `x`;
  `can_edit_post(user, post)`, not `check()`.
- Booleans read as a yes/no question: `is_valid`, `has_labels`.
- Put the unit or frame in the name when the type doesn't carry it (§1.6): `range_m`, `stamp_ns`.
- One word per concept across the codebase: don't mix `get`, `fetch` and `load` for the same action.
- Short names only in short scopes: `i` in a three-line loop is fine; a module-level name or a parameter gets a full
  name.
- If no precise name comes to mind, the thing may be doing two jobs; split it.

### 3.14 Clear code first; comments say why [Fowler; Ousterhout; McConnell]

**Why.** A comment that repeats the code adds clutter and goes stale when the code changes. The comments worth
writing hold what the code can't show: a reason, a constraint, a trap. Coding agents now read most code before
people do; short comments and docstrings guide them and anyone who changes the code, and long ones bloat every file.

**How.**
- Before commenting what a line or block does, make the code say it: rename (§3.13), or extract a function named
  for the job, `can_edit_post(user, post)` in place of `# check if user can edit post`.
- Code that reads clearly gets no comment.
- Write a comment, one or two lines, for:
  - a non-obvious reason or trade-off: an unusual approach, an optimisation, a workaround for a library quirk;
  - a guard against a well-meant "fix": an ordering that matters, a copy that looks redundant, a seed that must stay;
  - a constraint the syntax doesn't show: a data quirk, a hardware limit, a maths rule.
- Docstrings follow PEP 257: the first line is an imperative summary ending in a period ("Return the beam bearing in
  radians."), and the whole docstring is at most three lines. It says what the function or class does for its
  callers: behaviour, and any raised error or side effect a caller wouldn't expect, never the steps. Names and type
  hints carry inputs, outputs and units (§1.6, §3.8), so no Args/Returns blocks.
- Public modules, classes and functions get a docstring; a private helper only when its logic is tricky.

```python
# What: repeats the code.
# wait 50 ms
time.sleep(0.05)

# Why: says what the code can't.
# the sonar driver drops frames when polled faster than 20 Hz
time.sleep(0.05)
```

---

## 4. Testing

### 4.1 Fast, hermetic and deterministic [Winters; Slatkin]

**Why.** Tests that need a GPU, the full dataset or network access get skipped. Tests that are flaky stop being
trusted.

**How.**
- Unit tests run on tiny synthetic tensors and fixtures (§3.4), with fixed seeds, in seconds, on a laptop CPU.
- Mark the few tests that need a GPU or real data, and run them separately.
- Where exact repeatability matters, accept the speed cost and:
  - seed everything;
  - set `torch.backends.cudnn.benchmark = False`;
  - set the environment variable `CUBLAS_WORKSPACE_CONFIG=:4096:8`;
  - call `torch.use_deterministic_algorithms(True)`. It raises an error on any operation without a deterministic
    version, which is the point.

  Results then repeat on the same hardware and library versions, not across them.

### 4.2 Test behaviour, not internals [Winters]

**Why.** Tests that reach into private functions break on every refactor.

**How.** Test public functions with realistic inputs. Name each test after the behaviour it pins
(`test_empty_recording_yields_no_frames`).

### 4.3 Characterisation tests before refactoring [Feathers]

**Why.** Untested pipeline code can't be refactored safely, because nothing tells you that the output changed.

**How.** Before refactoring a dataset builder or an evaluation script, save its outputs on a small fixed input:
- the produced files;
- their hashes;
- the metrics.

Afterwards, compare. Every difference is either a bug or an explained change.

### 4.4 Bug fixes start with a failing test; chosen semantics get pinned [Feathers; added]

**Why.**
- A fix without a reproducing test may not fix the bug, and the bug can return unnoticed.
- Choices that could go either way drift when not written down. Examples: how a partial label is counted, whether
  a box on the image border is kept.

**How.**
- Write the failing test, then fix.
- When you make a design choice, add a test that pins it.

### 4.5 Property-based tests for parsers and transforms [Claessen & Hughes 2000; tool: Hypothesis]

**Why.** Hand-written examples cover the cases the author thought of. Property-based testing, which originated with
QuickCheck, generates inputs and checks properties that must always hold.

**How.** Use Hypothesis for parsers of outside data (recordings, label files, configs) and for geometric transforms.
Useful properties:
- a parser never raises anything except its own documented error;
- encoding then decoding returns the input;
- a transform followed by its inverse returns the original within tolerance;
- box coordinates stay inside the image.

**Example.**
```python
from hypothesis import given, strategies as st

@given(st.binary())
def test_parser_rejects_bad_input_cleanly(blob):
    try:
        parse_record(blob)
    except RecordError:
        pass  # rejecting bad input is correct; any other exception fails the test
```

### 4.6 Test the tests [Petrović 2021; added]

**Why.** A test that passes whatever the code does gives false confidence. Coverage numbers don't reveal it.

**How.**
- **Mutation testing:** make small edits to the code (flip a condition, change a constant) and check that some test
  fails. Google runs this on changed code during code review. In Python, tools such as `mutmut` do the same.
- **Manual minimum:** after writing a test, change one expected value, see it fail, then restore it.

---

## 5. Changing code safely

### 5.1 Two hats [Fowler]

**Why.** A change that both restructures a pipeline and changes its results can't be reviewed. When metrics move,
you can't tell which half moved them.

**How.**
- Refactor and change behaviour in separate commits.
- A refactor must reproduce the previous outputs exactly (§4.3). Bugs found on the way are reported, then fixed in
  their own commit with their own test.

### 5.2 Small, single-purpose changes [Winters]

**Why.** Small changes get reviewed properly and bisect cleanly when a metric regresses.

**How.** One logical change per commit, each one passing tests. Mechanical changes (renames, reformatting, moving
files) go in a separate, behaviour-neutral commit.

### 5.3 Replace pipelines side by side [Fowler 2004 (strangler fig)]

**Why.** Swapping a dataset builder or a training harness in one step leaves no way to tell whether a metric change
comes from the new code or a bug in it.

**How.**
1. Run the new pipeline beside the old one on the same inputs.
2. Compare datasets, metrics and model outputs.
3. Switch consumers over one at a time.
4. Delete the old pipeline only when nothing uses it.

### 5.4 Delete; don't comment out [Winters]

**Why.** Commented-out code and unused scripts cost every reader time. Version control keeps them.

**How.** Delete obsolete code and scripts in their own commit. Mark a known limitation with a comment that names the
limit and the upgrade path.

### 5.5 Group values that travel together [Fowler]

**Why.** Long parameter lists invite swapped arguments. Values that always travel together (model path, device,
batch size, precision) hide a missing type.

**How.** Make a dataclass (`InferenceSettings`, `CameraIntrinsics`) and pass that.

### 5.6 Local conventions win; docs change with the code [added; McConnell]

**Why.** Inconsistency costs more than any single convention gains. A codebase's own standard has reasons a book
can't know.

**How.**
- On style and structure, follow the existing standard, even where this guide prefers otherwise. Raise a misfit as
  a proposal.
- On correctness (parity, leakage, reproducibility), don't silently follow either side: raise the conflict and
  settle it explicitly.
- Propose structural changes separately from fixes.
- Update docstrings, READMEs and datasheets in the same commit as the behaviour.

---

## 6. AI-assisted development

### 6.1 What the evidence says (as of 2026) [Paradis 2025; Perry 2023; Pearce 2022; DORA 2024, 2025]

Only peer-reviewed studies at leading venues, and the largest industry survey programme, are used here.

- **Speed (vendor-run):** in a randomised trial at Google (ICSE-SEIP 2025, 96 engineers, one enterprise-style
  task), AI tools significantly shortened the time spent. The effect was larger for engineers who code more hours
  per day. Google studied its own internal tools, so take the direction, not the size. The authors also warn that
  the result may not carry over to other tools, companies or periods.
- **Security and confidence:** in a controlled user study (ACM CCS 2023; 47 participants, about two-thirds of them
  undergraduates; OpenAI Codex; three of the five tasks in Python), participants with an AI assistant wrote less
  secure code in four of five tasks, and were *more* likely to believe their code was secure. Participants who
  trusted the assistant less, and gave it precise instructions and function signatures, wrote more secure code.
  That last point is an observation, not a tested effect.
- **Vulnerable patterns:** in scenarios built to invite common vulnerability classes, a code assistant often
  reproduced them (IEEE S&P 2022). The scenarios were chosen for that, so the pattern is the finding, not the rate.
- **Team delivery (surveys; correlational and self-reported):** in both 2024 and 2025, more AI adoption went with
  lower delivery stability, while throughput turned positive in 2025. Google's announcement of the 2025 report sums
  it up: "AI doesn't fix a team; it amplifies what's already there." DORA is run by Google Cloud, which sells AI
  tools.

**Reading across them:** the gains are real but depend on the task and the setting. Confidence rises faster than
quality, and stability needs the safety nets to keep up.

### 6.2 Practice

- **Measure, don't trust the feeling [Perry 2023; DORA 2025].** Judge AI use by outcomes you already track: lead
  time, defects, reverted changes, review time.
- **Keep the safety nets [DORA 2025].** Strong automated testing, mature version control and fast feedback are what
  turn AI output into gains. Everything in §4 and §5 matters more with AI, not less.
- **Keep changes small [DORA 2024, 2025; Winters].** Split generated work into small, single-purpose commits.
- **You own what you merge [added].** In ML code, check generated code against the silent-failure rules:
  - preprocessing parity (§1.1);
  - configuration that is actually read (§1.3);
  - splits by session (§2.1);
  - units in names (§1.6).

  Generated code tends to fill gaps with a plausible default: a random split, a guessed normalisation, a library
  argument that no longer exists.
- **Check tests independently [added; Petrović 2021].** When one prompt writes both the code and its tests, both can
  carry the same misunderstanding. Review the tests against the specification, see them fail first, and use
  mutation testing to find weak ones.
- **Specify precisely [Perry 2023, observational; added].** Give the tool exact instructions, function
  signatures, data shapes and units.
- **Write the rules where tools and people both read them [added].** Keep commands and evaluation protocols in the
  repository, and push checkable rules into deterministic scripts, hooks or CI (type checks, version-compat AST checks,
  parity tests, split-leakage checks) rather than long prose. Give coding agents a short, high-signal rules card of
  non-default conventions and recurring mistakes (such as `CODING_RULES.md`) instead of loading a full reference guide
  on every edit, and pair fast local checks with tiered review.

---

## 7. Where principles pull against each other

In the cases below, two principles in this guide pull in opposite directions. The table gives the resolution for
each.

| Tension | Resolution |
|---|---|
| "Fail loudly on configuration" (§1.3) vs "training should survive bad samples" | Configuration is read once and must be right, so any problem stops the run. A bad individual sample is skipped and counted. If the skipped fraction passes a set limit, the run stops: that is a data problem, not noise. |
| "Refuse dirty trees" (§1.2) vs fast experimentation | Exploratory runs may start from a dirty tree, provided the status and diff are stored with the results. A model from such a run never ships: retrain it from a clean, tagged commit and evaluate it again, since a retrain isn't identical. |
| "Prune dead experiments" (§3.10) vs "every shipped model can be rebuilt" (§1.2) | Each shipped model's tagged commit, dataset snapshot and lock file rebuild it from history. Deleting a retired branch from the current code loses nothing, provided the commit stays tagged. |
| "Fixed seeds for determinism" (§4.1) vs "train several seeds" (§2.4) | A fixed seed makes a single run repeatable; several seeds measure how much results depend on luck. Use both: each run records its seed, and decisions rest on several of them. |
| "Evaluate through the deployed path" (§1.1) vs Python preprocessing for training speed (§3.11) | Python preprocessing may stay in training, guarded by the parity test. Evaluation that informs a deployment decision runs through the deployed path. |
| "Stream data" (§3.5) vs "use processes" (§3.6) | Pass paths, not arrays, to workers. Each worker streams its own share. |
| "Immutable configs" (§3.1) vs hyperparameter sweeps | Sweeps build each variant as a new, validated config (§3.1); nothing mutates a shared config. |
| "Inject random generators" (§3.4) vs "fixed seeds" (§4.1) with data-loader workers | One base seed per run. Each worker derives its own generator from the seed the loader gives it, so runs repeat and workers differ. |
| "Behavioural tests" (§2.5) vs "fast, hermetic unit tests" (§4.1) | Behavioural tests need a trained model and real frames, so they run in the evaluation job for each candidate model. The unit suite stays fast and synthetic. |
| "Three splits" (§2.1) vs few sessions | Grouped cross-validation lets every session serve once as test data. The threshold is still chosen on validation folds, never on the test fold. |
| "`assert` only for invariants" (§3.3) vs tests full of `assert` | Test code isn't production code. `pytest` relies on `assert`, and tests never run under `-O`. |
| "No speculative abstraction" (§3.12) vs "design for deployment from the start" (§1.4) | Early export checks are a test, not an abstraction. They add no layers to the pipeline code. |
| "Local conventions win" (§5.6) vs any principle here | On style and structure, the codebase's standard wins, and a conflicting principle here is raised as a proposal. On correctness (parity, leakage, reproducibility), neither side wins silently: the conflict is raised and settled explicitly. |

---

## 8. When the scope changes

These techniques are sound, but pay off only in larger or different settings. Bring each one back when its trigger
holds.

| Technique | Source | Bring back when |
|---|---|---|
| `typing.Protocol` interfaces, explicit `__all__`, a custom exception hierarchy | Ramalho; Slatkin | The code becomes a library that other teams import |
| Strict type checking of the whole repository | Ramalho | Most modules are shared and stable |
| pybind11 or nanobind bindings to native code | Slatkin | Training needs native code inside the per-sample loop |
| Threads for CPU-bound Python on the free-threaded build | PEP 779 | Every compiled dependency supports that build |
| A full experiment-tracking or feature-store platform | Huyen | Several teams train on shared data and need shared lineage |

---

## Sources

### Vetting standard

- **Books:** Goodreads above 4.0 with a substantial number of ratings, by an author with recognised industry or
  academic standing.
- **Papers** must meet all three:
  1. **Peer-reviewed at a leading venue in their field,** for example:
     - ML: NeurIPS, ICML, ICLR, JMLR, Nature-family journals;
     - NLP: ACL; HCI: CHI;
     - software engineering: ICSE, IEEE TSE;
     - security: CCS, IEEE S&P;
     - programming languages: ICFP;
     - data and ML practice: FAccT, CACM, *Patterns*.
  2. **Widely cited for their age, or proven in use.** A modest citation count is accepted only when the work is in
     production or ships as a widely used tool. Counts are from OpenAlex, checked November 2026.
  3. **Useful beyond the paper.** The guide takes the concept and the study design, not the headline number. A
     number is quoted only together with its design: sample, task, and who ran it.
- **Not used as evidence:**
  - unreviewed preprints;
  - vendor-run studies of their own product, unless peer-reviewed at a leading venue. Such a study counts for its
    direction only, and the guide labels it vendor-run;
  - rates measured on test cases chosen to make the point. Such cases may illustrate a pattern, but their rate is
    never quoted.
- **Non-paper sources** (industry reports, standards) are accepted when they are an official standard, or report
  production use by an organisation with standing and agree with an independent signal.

### Books

| Key | Book | Goodreads | Author |
|---|---|---|---|
| Huyen | *Designing Machine Learning Systems* (2022) | 4.44 | Stanford CS 329S lecturer, formerly NVIDIA and Netflix |
| Ramalho | *Fluent Python*, 2nd ed. (2022) | 4.61 | PSF Fellow, ThoughtWorks |
| Slatkin | *Effective Python*, 3rd ed. (2024) | 4.26–4.40 | Principal Software Engineer, Google |
| Winters | *Software Engineering at Google*, Winters, Manshreck, Wright (2020) | 4.20 | Google Principal Engineer; chair of ISO C++ Library Evolution |
| Ousterhout | *A Philosophy of Software Design*, 2nd ed. (2021) | 4.22 | Stanford CS professor, ACM/IEEE Fellow |
| McConnell | *Code Complete*, 2nd ed. (2004) | 4.30 | Former editor-in-chief of *IEEE Software* |
| Feathers | *Working Effectively with Legacy Code* (2004) | 4.14 | Software architect specialising in large codebases |
| Fowler | *Refactoring*, 2nd ed. (2018) | 4.24 | Chief Scientist, ThoughtWorks |

### Papers

| Key | Paper | Venue | Citations | Why it passes |
|---|---|---|---|---|
| Sculley | "Hidden Technical Debt in Machine Learning Systems" (Google) | NeurIPS 2015 | 3,296 | Top venue, highly cited |
| Geirhos 2020 | "Shortcut learning in deep neural networks" | *Nature Machine Intelligence* 2 | 4,933 | Top journal; a conceptual perspective, so there's no headline number to inflate |
| Kapoor & Narayanan 2023 | "Leakage and the reproducibility crisis in machine-learning-based science" (Princeton) | *Patterns* 4(9) | 3,300 | Exceptionally cited for its age; a survey of other papers' errors, with no method of its own to promote |
| D'Amour 2022 | "Underspecification presents challenges for credibility in modern machine learning" (Google) | *JMLR* 23 | 925 | Top ML journal; results across five domains |
| Ribeiro 2020 | "Beyond Accuracy: Behavioral Testing of NLP Models with CheckList" | ACL 2020, Best Overall Paper | 2,094 | Top venue and award; the test types are a method, not a score |
| Sambasivan 2021 | "'Everyone wants to do the model work, not the data work': Data Cascades in High-Stakes AI" (Google) | CHI 2021 | ~1,180 (Semantic Scholar) | Top HCI venue. Qualitative, so only the pattern is used |
| Gebru 2021 | "Datasheets for Datasets" | *Communications of the ACM* 64(12) | 5,611 | Very highly cited; adopted in practice (dataset cards) |
| Mitchell 2019 | "Model Cards for Model Reporting" (Google) | FAT* (now FAccT) 2019 | 5,252 | Very highly cited; adopted in practice (model cards) |
| Claessen & Hughes 2000 | "QuickCheck: a lightweight tool for random testing of Haskell programs" | ICFP 2000 | Most Influential ICFP Paper award (2010) | The origin of property-based testing; Hypothesis is its Python descendant |
| Petrović 2021 | "Practical Mutation Testing at Scale: A view from Google" | IEEE TSE 48(10) | 101 | Top SE journal; in daily use in Google's code review |
| Paradis 2025 | "How much does AI impact development speed? An enterprise-based randomized controlled trial" (Google) | ICSE-SEIP 2025 | 107 | Peer-reviewed randomised trial, n = 96. Vendor-run (Google studying its own tools), so it counts for direction only |
| Perry 2023 | "Do Users Write More Insecure Code with AI Assistants?" (Stanford) | ACM CCS 2023 | 751 | Top security venue; independent academic user study, n = 47 |
| Pearce 2022 | "Asleep at the Keyboard? Assessing the Security of GitHub Copilot's Code Contributions" | IEEE S&P 2022 | 1,270 | Top security venue; only the pattern is used |

### Standards and industry sources

| Key | Source | Why it's used |
|---|---|---|
| PEP 751 | Python lock-file standard, `pylock.toml` (accepted 2025) | Official standard |
| PEP 779 | Supported status for free-threaded Python (accepted 2025; Python 3.14) | Official standard |
| DORA 2024, 2025 | *Accelerate State of DevOps 2024* (39,000+ respondents); *State of AI-assisted Software Development 2025* (~5,000) | Not peer-reviewed, but the longest-running, largest survey programme on delivery performance. Self-reported and correlational, so only directions are used. Run by Google Cloud, which sells AI tools |
| Fowler 2004 | "StranglerFigApplication", martinfowler.com (2004) | The origin of the strangler fig pattern; same author as *Refactoring* |

### Source review (2020–2026)

Each original source was checked for newer work on the same concepts. A newer source was added only after it was
checked against the original and at least one other source.

| Original source | Outcome | Cross-check |
|---|---|---|
| Huyen (2022) | Kept, refined | Kapoor & Narayanan 2023 (leakage), Geirhos 2020 (shortcuts) and D'Amour 2022 (underspecification) agree with and sharpen the advice on splits and evaluation. Huyen's *AI Engineering* (2025) covers foundation-model applications, outside this scope. |
| Ramalho (2022), Slatkin (2024) | Kept, refined | The GIL and lock-file points were updated from PEP 779 and PEP 751. |
| Sculley (2015) | Kept, supplemented | Still the reference. Data Cascades (2021) is consistent and adds the physical-world triggers. |
| Feathers (2004) | Kept, supplemented | Property-based testing (Claessen & Hughes) and mutation testing (Petrović 2021) are added alongside characterisation tests. |
| Fowler (2018), Winters (2020), Ousterhout (2021) | Kept | No better-supported newer source. *Tidy First?* (Beck 2023) was considered; its reviews are mixed and its rating couldn't be verified. |

**Dropped after vetting:**
- the GitHub Copilot speed study (Peng et al. 2023): vendor-run on its own product, unreviewed preprint, one small
  task;
- the METR trial and its 2026 update: unreviewed preprint, n = 16, which the authors now call historical;
- *Robust Python* (2021): only 115 ratings, and the ground it covers is already covered here;
- the Hypothesis paper (*JOSS*): that journal reviews software, not research claims, so Hypothesis is cited as a tool;
- percentages from the Data Cascades interviews, and DORA's modelled "−7.2% stability".

The directions behind those figures are kept where a vetted source supports them.
