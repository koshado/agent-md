# Coding rules and recurring mistakes

Agent-facing coding rules for our repos: target constraints, non-default conventions, and real mistakes caught in past
reviews and field checks. For deeper design background and vetted references, see `ENGINEERING_GUIDE_CPP.md` and
`ENGINEERING_GUIDE_PYTHON.md` (human reference; not required reading per edit).

## Boundaries, config and numbers
- **Check finiteness before range checks or casts.** `x > 0` accepts `+inf` (YAML `.inf` reached `std::lround(NaN)` in
  `FlsPolarDecoder`) and `!(x < 0)` accepts `NaN`. Call `std::isfinite()` / `math.isfinite()` on external floats first,
  and check range before narrowing `double` to `float`.
- **Verify parser behaviour at config boundaries.** `bxmw::get_param` throws on type mismatch instead of returning an
  error; `tinyxml2::QueryDoubleAttribute` uses `sscanf` and accepts trailing garbage (`"1.5abc"`). Catch parser
  exceptions at the boundary, reject trailing text, and fail loudly on unknown config keys or silent `**kwargs`
  (Albumentations 2.x silently disabled augmentation on renamed keys).
- **Match precision and preprocessing across repos.** Don't store a shared parameter as `float` in one repo and `double`
  in another when outputs must agree (`Core.h` vs `FlsPolarDecoder`). Treat the deployed C++ path as the reference for
  model inputs, and keep a parity test wherever Python preprocessing stays.
- **Read facts from data or metadata, never names or sizes.** Don't infer sensor model, beam spacing, range or
  resolution from filenames, folders or image dimensions. Put units and frames in names (`range_m`, `stamp_ns`,
  `pose_in_map`).
- **Avoid key collisions when merging sources.** When combining dicts across inputs (`inputs.update(...)`), namespace
  keys by source so two inputs can't overwrite each other.

## Buffers, state and compute (C++)
- **Stay within the oldest deploy target.** Keep shared C++ code C++17 (no `std::span`, `std::jthread`, `std::expected`,
  concepts); check `PACKAGES.md` before using newer compiler or library APIs.
- **Size framing and wire buffers above one max message.** Setting `buffer_size == max_msg_bytes` leaves no headroom for
  headers or a second queued message and caused spin/disconnect at 4 MiB in `OculusNode`/`TcpUdpClient`.
- **No silent truncation on fixed-cap outputs.** When a bounded draw list, queue or output buffer fills up, log
  (throttled) and prioritise rather than quietly dropping other classes (`structures` draw list once crowded out anomaly
  boxes).
- **Throttle per-frame error logs and keep causes exact.** Log the first drop and count the rest; never reuse a
  misleading message for an unrelated `nullptr` or disabled-feature path.
- **Avoid exact-count or single-tick triggers.** Don't gate one-shot actions on `completed == 1` (a missed tick skips it
  forever). Use `>=` paired with a latched flag.
- **Budget CPU loops on perception and planning paths.** Inference is not the only bottleneck on embedded boards; check
  operation counts before writing brute-force searches (for example, hundreds of candidate fits x hundreds of contour
  points per frame).
- **Check full geometry and explicit frames.** Clearance and reach checks must cover all segments/sections, not one
  height or slice, and state whether a floor or standoff applies in vehicle frame or sensor/camera frame.

## Python, interactive tools and scripts
- **Keep Python 3.8 compatible by default.** No `zip(..., strict=True)`, `str.removeprefix`/`removesuffix`, `match`, or
  `dict | dict`. Add `from __future__ import annotations` before using `X | Y` type annotations. (`review_prep.py`
  enforces this unless `--py-target` overrides it.)
- **Never test NumPy array truthiness.** `if not arr:` raises `ValueError` on multi-element arrays (caught in
  `beex2video.py`). Write `if arr is None or arr.size == 0:`.
- **Make user-data writes atomic and failure cleanup clean.** For annotations, labels or configs, write to a temp file
  in the same directory, `flush()` + `os.fsync()`, then `os.replace()`. On failure, remove `.partial` files before
  logging/returning, and include a unique key (such as a hash) so same-named runs don't overwrite each other's logs.
- **Interactive UI tools (Qt):** keep user-attention actions (frame step, draw, tag) instant; preload or background
  heavy I/O. Reset transient input state (active drag, Space/modifier keys, shifted digits like `!@#$%`) on menus, focus
  loss and frame steps. Release large pixmaps/dialogs explicitly rather than relying on deferred `deleteLater()` across
  synchronous rounds.
- **Shell, git and hook parsers:** handle unquoted heredocs, embedded newlines, single `&`, abbreviated flags, and git
  renames (check both `old_path` and `new_path` on `R` status).

## Design and tests
- **Don't pile on flags or hard-code current configs.** Prefer append-only, data-driven config structures over adding
  another boolean flag or special-casing today's model list. Delete losing experiment flags once decided.
- **Test every new behaviour and failure path so the test fails if the logic breaks.** Don't let fixtures or stateful
  fakes mask the new path (cumulative mock state, stubbed grids or fake planners that skip it); skip dedicated tests
  for trivial null/empty guards that have no independent failure mode.
- **Test refusal and boundary paths.** Cover non-finite floats, wrong YAML types, empty inputs, and rename/delete cases.
- **Default to zero code comments; never write validating or review-process comments.** Allow a 1-line comment only for
  a non-obvious external/hardware/protocol fact not visible in code. Never write justifying comments (`// safe because
  caller checks X`, `// intentional`) or review meta-comments (`// BLOCKER scenario (a)`, `// fixed finding #2`), which
  bias AI agents and reviewers.

---
*Maintenance: when a mistake class repeats across reviews or field checks, add a one-line rule here, or add a static
check to `shared/scripts/review_prep.py` if it can be checked deterministically.*
