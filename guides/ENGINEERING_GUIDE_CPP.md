# Engineering Guide: Robotics C++

A working guide for teams that write performance-sensitive C++ for robots. It is distilled from well-reviewed books,
peer-reviewed papers, standards and talks by recognised practitioners; [Sources](#sources) lists them and how they
were vetted.

**How to read a principle.** Each one states the rule, then:
- **Why:** the failure it prevents.
- **How:** what to do in practice.
- **Example:** where code helps.
- **Limits:** where the rule stops applying.

Sources are in brackets. **[added]** marks points that come from field practice rather than a listed source.

## Scope

- **Target system:** perception and autonomy processes on a robot.
  - They run in soft real time, at roughly 1–30 Hz per input, and exchange messages through a middleware.
  - Most of the time goes to sensor decode and model inference, often on a GPU, rather than to CPU inner loops.
  - The same code builds for several targets, including older embedded boards with an old compiler, a small cache
    and memory shared between CPU and GPU.
- **Not covered in depth:** hard real-time control loops (hundreds of Hz to kHz, hardware deadlines). The techniques
  they need are listed in [When the scope changes](#10-when-the-scope-changes).
- **Where failures tend to happen:** in systems like this, the costly ones are rarely in a CPU hot loop. They happen
  at boundaries:
  - between how a model was trained and how it runs;
  - between a sensor and the code that reads it;
  - between processes;
  - between a library version and a build target.

  That is why boundaries come first here, and micro-optimisation late.

## Contents

1. [Boundaries](#1-boundaries)
2. [Design and architecture](#2-design-and-architecture)
3. [Correctness and interfaces](#3-correctness-and-interfaces)
4. [Performance (soft real time)](#4-performance-soft-real-time)
5. [Concurrency](#5-concurrency)
6. [Testing](#6-testing)
7. [Changing code safely](#7-changing-code-safely)
8. [AI-assisted development](#8-ai-assisted-development)
9. [Where principles pull against each other](#9-where-principles-pull-against-each-other)
10. [When the scope changes](#10-when-the-scope-changes)
11. [Sources](#sources)

---

## 1. Boundaries

### 1.1 The deployed code path is the reference for model input [Huyen; Mitchell 2019; added]

**Why.** A model learns the exact input it was trained on: the resize interpolation, the colour order, the
normalisation, the projection from sensor data to image, the range scaling. If the robot builds that input even
slightly differently, nothing crashes and nothing logs an error. The detector gets worse, and nobody notices
until a field test misses objects. This is training–serving skew, a common silent failure in robotics ML.

**How.**
- **Make the C++ preprocessing runnable offline:** a command-line runner that reads a recording and produces exactly
  the tensors and outputs the robot would. Evaluation runs through this runner, so the scores describe what ships,
  not a Python approximation of it.
- **Test parity.** Where training code preprocesses in Python, keep a parity test: a fixed set of recorded frames
  goes through both paths, and the tensors are compared within a tolerance. Run it whenever either side changes.
- **Give the model artifact its input contract as metadata,** in the spirit of model cards:
  - sensor model and settings;
  - resolution;
  - projection or beam layout;
  - range and scale;
  - normalisation;
  - a preprocessing version.

  At start-up, compare it with the live sensor configuration and refuse to run on a mismatch. A loud start-up
  failure is far cheaper than a quietly wrong detector.
- **Map the model's outputs by name, once.** The artifact lists its class names in output order. At load time, map
  each name to your own enum and fail on any name you don't know. Never rely on a hard-coded output index: a
  retrained model may order its classes differently.
- **Never infer a fact from a file name, a folder name or an image size.** Naming conventions drift and frames get
  resampled upstream. Read the fact from the data or its metadata.

**Example.**
```cpp
// Run once at start-up, before the first frame.
std::optional<std::string> incompatibility(const ModelInputSpec& model, const SensorConfig& live) {
  if (model.sensor_model != live.sensor_model)
    return "model trained for " + model.sensor_model + ", sensor is " + live.sensor_model;
  if (model.width_px != live.width_px || model.height_px != live.height_px)
    return "resolution differs from the training data";
  if (std::abs(model.range_max_m - live.range_max_m) > kRangeToleranceM)
    return "range setting differs from the training data";
  return std::nullopt;  // compatible
}
```

**Limits.** Bit-exact parity across libraries is rarely possible. Choose a tolerance for each stage and treat any
drift beyond it as a bug, not noise.

### 1.2 Contracts between processes are typed, declared and loud [Winters (Hyrum's Law); Sculley]

**Why.** Hyrum's Law: with enough consumers, every observable behaviour of a producer gets depended on, whatever the
documentation promises. Examples are accidental sort orders, default field values and naming patterns. Sculley
adds *undeclared consumers*: processes that read an output its producer doesn't know about. Together they mean a
producer change breaks something far away, often without an error.

**How.**
- **Declare every message in a schema language** (Protobuf, FlatBuffers). Use enums, not strings, when the set of
  values is fixed. Plain structs go on the wire only with an explicit version field and a fixed layout: their
  padding and layout differ between compilers and targets (§1.5).
- **Evolve schemas by adding fields.** Never renumber or reuse a field, and never change what a value means on the
  wire, even when renaming it in code.
- **Ignore fields you don't know.** A newer producer adds them, and an older consumer must keep working.
- **An invalid or unknown value in a field you use:** log the first one, count the rest, and skip the message.
  Never guess what the producer meant.
- **Keep a liveness signal.** A consumer must notice a producer that has gone silent, through a heartbeat or the age
  of the newest message (§4.4), and switch to a defined safe behaviour when the data goes stale.
- **Never key behaviour off a name prefix or suffix, a payload's byte length, a vector's order or a magic index.**
  If the behaviour matters, give the meaning its own field.
- **Document or remove accidental behaviour** (output sorted by score, a zero meaning "unknown") before someone binds
  to it.

**Example.**
```cpp
// Implicit: behaviour hangs on a naming convention nobody declared.
const bool is_lidar_by_name = msg.source.rfind("lidar_", 0) == 0;

// Declared: the schema carries the fact, and a new sensor kind is a compile-time change.
const bool is_lidar = msg.source_kind == SourceKind::Lidar;
```

**Limits.** At start-up, bad configuration should stop the process; at run time, a bad message is skipped. See §3.3
and §9.

### 1.3 Units and time live in the type or the name [Fowler (primitive obsession); Gregory]

**Why.** A `double` doesn't say whether it is metres or millimetres, degrees or radians, and an `int64_t` stamp
doesn't say whether it counts milliseconds or nanoseconds. Unit and frame mix-ups compile, run and produce plausible
nonsense.

**How.**
- Every name that carries a unit says it: `range_m`, `bearing_rad`, `exposure_ms`, `stamp_ns`. SI by default.
- Pick **one timestamp unit and epoch** for the whole system, for example `int64_t` nanoseconds since the Unix
  epoch. Convert only at the edges, where a driver or a display demands something else.
- **Logic runs on data time.** Timeouts on data, rates and staleness are computed from message stamps, read through
  an injected clock interface. Live, that clock returns the synchronised wall clock; in replay, it returns the stamp
  of the message being processed. Results then don't depend on how fast a replay runs (§1.4).
- **The monotonic clock (`std::chrono::steady_clock`) is for the process itself:** measuring its own compute time,
  and watchdogs. It never jumps, but its values mean nothing on another machine or in a replay.
- **Cross-machine stamps are only as good as clock sync.** Run PTP or chrony on every machine, and monitor the
  offset.
- Name frames explicitly: `pose_in_map`, `T_map_from_sensor`. Every value with an axis convention states it, in its
  name or its declaration's comment.
- Use a strong type (`std::chrono::duration`, `struct StampNs { int64_t value; };`) at a boundary where units have
  actually been mixed.

**Example.**
```cpp
// The process's own compute time: the monotonic clock.
const auto start = std::chrono::steady_clock::now();
processFrame(frame);
reportComputeTime(std::chrono::steady_clock::now() - start);

// Staleness of data: data time, through an injected clock
// (live: the synchronised wall clock; replay: the stamp of the message being processed).
bool isStale(const Message& msg, const Clock& clock) {
  return clock.now_ns() - msg.stamp_ns > kMaxAgeNs;
}
```

**Limits.** Wrapping every scalar in its own type costs readability. Strong types earn their place at boundaries
and in APIs; inside a function, a disciplined name usually does the job.

### 1.4 Record, replay, characterise [Gregory; Feathers]

**Why.** Field time is scarce, and field bugs are rare and often depend on timing. A bug you can't reproduce at
your desk takes weeks to fix.

**How.**
- **Record raw inputs with their original stamps,** not only processed outputs.
- **Feed live and recorded data through the same interface,** so a process can't tell them apart.
- **Make replay deterministic.** In replay, process every message in order on a simulated clock (§1.3), with no
  dropping: this is a different queue policy from live operation (§5.4).
- **Characterise before you change.** Before a refactor or port, save the outputs on a fixed set of recordings, and
  compare them after the change. Compare exactly what is deterministic, and use per-stage tolerances for the rest:
  GPU inference isn't bit-reproducible across engine builds, kernel choices or targets. Pin the engine build and its
  determinism settings for replay.
- **Turn every field bug into a test:** a clipped recording plus a replay test that fails before the fix.
- **Keep a small, fixed set of reference recordings,** so that results stay comparable over months.

**Limits.** A deterministic replay doesn't exercise timing under load. Keep a separate replay at real-time speed for
latency and drop behaviour.

### 1.5 Dependencies and build targets [Winters; Reddy; added]

**Why.** Robotics code ships to several boards whose compilers and system libraries differ by years. Two things
that work on a developer machine fail only on a robot: a newer API, and an ABI mismatch between libraries.

**How.**
- **Build on the oldest target.** Shared code must compile and run with the oldest compiler, language standard and
  library versions you deploy to. Check those versions before using a newer API.
  - Everything compiled for a target stays within that target's standard, not only public headers. If any target
    lacks C++20, shared code stays C++17: no `std::span`, `std::jthread` or concepts.
  - CUDA compilers cap the standard too: nvcc before CUDA 11 supports at most C++14, so headers included from `.cu`
    files compile as C++14 on such targets.
  - For a newer library type, use a small backport and alias it into your own namespace (for example
    `template <class T, class E> using expected = tl::expected<T, E>;`), so the later switch to `std::` is one line.
- **Isolate heavy dependencies.** The inference runtime, the vision library and the middleware are each included by
  one module that owns them. Everything else sees your own types. An upgrade, or a difference between targets, then
  touches one place. The owning module also catches the library's exceptions, so they never reach per-frame code
  (§3.3).
- **Treat ABI as a deployment risk.** Watch for:
  - the libstdc++ dual-ABI flag (`_GLIBCXX_USE_CXX11_ABI`);
  - two versions of the same library on one machine;
  - vendor SDKs that install their own copy of a common library.

  At start-up, log the versions of the libraries actually loaded, and fail early on a mismatch.
- **Keep dependencies few.** Each one is upgrade, licence and build work on every target. Test-only and header-only
  dependencies cost less, but they still count.

---

## 2. Design and architecture

### 2.1 Complexity is the enemy; programming is integrated over time [Ousterhout; Winters]

**Why.** Code that works today is easy. The hard part is code that stays changeable across years, many engineers
and several library upgrades. Complexity shows up in three ways:
- **Change amplification:** one change edits many files.
- **Cognitive load:** how much someone must hold in their head to change one thing safely.
- **Unknown unknowns:** not knowing what else a change breaks. This one is the worst.

**How.**
- Spend a steady share of time, roughly 10–20%, on design and clean-up. Tactical "just make the demo work" changes
  compound into debt.
- Optimise for the next reader. Prefer obvious code to clever code.
- When a change needs edits in many places, fix the boundary that caused that before adding more.

### 2.2 Deep modules and information hiding [Ousterhout]

**Why.** A module is worth having when its interface is much simpler than what it hides. Shallow modules (thin
wrappers, one-line forwarding classes) add indirection, build time and cognitive load, and hide nothing. Leaked
internals couple modules secretly: two modules that both know a tensor layout, a packet format or a mutex must
change together.

**How.**
- Give a module a narrow interface over substantial work. Keep internal formats (tensor layouts, wire formats, file
  formats, locks) behind it.
- Make the interface somewhat general-purpose: shaped by the uses you know of, not only by the one caller you are
  writing for. This is about the interface's shape, not about adding implementations or options (§2.10).
- Prefer fewer, deeper classes to many small ones that only make sense together.

**Example.**
```cpp
// Deep: callers never see the runtime, the tensor layout, batching or thresholds.
class ObjectDetector {
 public:
  explicit ObjectDetector(const ModelFile& model);   // may throw at start-up (§3.3)
  std::vector<Detection> detect(const Image& image);  // never throws
};
```

### 2.3 Pull complexity down [Ousterhout]

**Why.** If every caller has to handle a sensor's quirk (an unusual beam layout, a range setting that changes the
scale, a timestamp offset), each caller handles it slightly differently and some forget.

**How.** Handle a quirk once, in the lowest layer that knows about it, usually the code that reads the sensor.
Everything above gets data in one consistent form. The implementer carries the complexity once, so the callers don't
carry it many times.

### 2.4 Define errors out of existence, carefully [Ousterhout; added]

**Why.** Special cases multiply branches and bugs. Ousterhout suggests designing semantics so that edge cases are
handled naturally. Robotics adds a constraint: a value that looks valid but isn't is worse than an error.

**How.**
- **Do define away cases where the result stays true.** "No detections" is an empty list, not a null. "No
  obstacles in range" is an empty set.
- **Never clamp an out-of-range sensor reading into a plausible one,** and never continue with a degenerate value
  such as a zero-size image or a NaN pose. Report it (§3.3) and skip that input.

### 2.5 Levels and acyclic dependencies [Lakos; McConnell]

**Why.** In large C++ codebases, how files and libraries depend on each other (physical design) decides build
times, testability and reuse more than how classes relate. A dependency cycle means nothing in it can be built,
tested or reused on its own.

**How.**
- **Arrange components in levels.** Low levels (maths, geometry, data types) never include high ones (processes,
  middleware glue, UI). An interface sits below the code that implements or uses it, together with the data types it
  carries.
- **Enforce the levels in the build, not in review.** A CMake check or a script that fails on an upward include
  keeps the rule true. Every exception is listed with a reason.

### 2.6 Core logic is free of framework [Ousterhout; Feathers]

**Why.** If detection, tracking or planning code calls the middleware, reads files or parses the command line
itself, it can only be tested by running the whole system. It also can't be reused in an offline tool.

**How.** A process is a thin adapter:
1. Receive a message.
2. Convert it to plain data.
3. Call the logic.
4. Convert the result and publish it.

The logic takes plain data and narrow interfaces, and returns plain data. File I/O, middleware clients and argument
parsing stay in the entry point.

### 2.7 Cohesion, coupling and misplaced boundaries [McConnell; Fowler]

**Why.** Two smells show that a boundary is in the wrong place:
- **Divergent change:** one module changes for several unrelated reasons.
- **Shotgun surgery:** one logical change touches many modules.

**How.** Group code that changes together and works on the same data. When either smell appears, move the boundary
before adding the next feature.

### 2.8 Value semantics and the lightest polymorphism that works [Iglberger]

**Why.** Deep inheritance hierarchies of heap-allocated objects cause pointer chasing, fragile base classes and
unclear ownership. Each kind of polymorphism has a cost, so pick the cheapest one that breaks the dependency you
actually need to break.

**How.**

| Need | Use |
|---|---|
| A few calls per frame across a coarse boundary (a model, a driver, a plugin) | A virtual interface. The call cost is negligible at that rate. |
| A closed set of alternatives (message kinds, states, commands) | `std::variant` + `std::visit`. No heap allocation, and a missing case is a compile error. |
| A hot inner loop where a profile shows the dispatch cost | Templates (static polymorphism). |

Prefer values and composition to inheritance. Prefer free functions when an operation needs no private state.

### 2.9 Named objects, not implicit protocols [Core Guidelines; added]

**Why.** Behaviour selected by a vector's order, a magic index, an `int` code or a flag polled from another object
works until someone reorders, inserts or reuses a value. Then it breaks silently.

**How.**
- A value from a fixed set is an `enum class`.
- A `switch` over it has no `default`, so `-Wswitch` (made an error) flags every place a new value isn't handled.
- A table indexed by the enum is checked against it with `static_assert`.

**Example.**
```cpp
enum class Sensor : uint8_t { Camera, Lidar, Sonar };

const char* name(Sensor sensor) {
  switch (sensor) {  // no default: a new enumerator is a compile warning, made an error
    case Sensor::Camera: return "camera";
    case Sensor::Lidar:  return "lidar";
    case Sensor::Sonar:  return "sonar";
  }
  return "invalid";  // only reachable through a cast from a bad integer
}
```

If you need a table indexed by the enum, mark the last enumerator with an alias and check the table against it. An
alias has the value of an existing enumerator, so switches need no extra case for it. A separate `Count`
enumerator would force every switch without `default` to handle it.
```cpp
enum class Sensor : uint8_t { Camera, Lidar, Sonar, Last = Sonar };  // keep Last on the final value
constexpr std::array<const char*, 3> kSensorNames{"camera", "lidar", "sonar"};
static_assert(kSensorNames.size() == static_cast<size_t>(Sensor::Last) + 1, "kSensorNames out of step with Sensor");
```

### 2.10 No speculative abstraction [Fowler; added]

**Why.** An interface with one implementation, a factory for one product or an option nobody sets adds indirection
for a future that rarely comes. When that future does come, it usually needs a different shape.

**How.**
- Add an interface when a second implementation exists. A test fake counts as one.
- Add a configuration option when someone needs to change the value.
- Duplicate once; abstract on the third occurrence: the "rule of three", which *Refactoring* credits to Don
  Roberts.

**Limits.** This rule is about adding layers, implementations and options. It doesn't ask for interfaces shaped
around a single caller: §2.2 still applies.

---

## 3. Correctness and interfaces

### 3.1 Ownership is visible in the type [Meyers; Core Guidelines]

**Why.** A raw pointer says nothing about who frees the object or how long it lives. In long-running robot
processes, lifetime bugs are among the hardest to reproduce.

**How.**
- **Default to values.** When the heap is needed, use `std::unique_ptr`.
- **Use `std::shared_ptr` for genuinely shared ownership.** A typical case is an immutable frame fanned out to
  several consumers: `std::shared_ptr<const Frame>`.
- **Pass non-owning `T&` or `const T&`** to code that only uses an object. No naked `new` or `delete`.

### 3.2 Interfaces that are hard to misuse [Reddy; Core Guidelines]

**Why.** Every caller is a chance to call the function wrongly. The interface should make the wrong call fail to
compile, or at least look wrong.

**How.**
- `const`-correct everywhere.
- Mark single-argument constructors `explicit`.
- Replace boolean flag arguments with `enum class`: `setMode(Mode::Fast)`, not `setMode(true)`.
- Give each public declaration a comment that states its contract: units, frames, valid ranges, ownership, lifetime
  and threading.

### 3.3 Handle outside input; assert inside invariants [McConnell]

**Why.** There are two different kinds of "wrong", and they need different handling:
- **Expected in the real world:** a dropped packet, a corrupt file, a sensor reading out of range.
- **Can only be a programmer's bug:** a violated invariant, a NaN where the maths guarantees none.

Mixing them either crashes the robot on noise, or hides bugs behind error handling.

**How.**
- **Outside input gets handled:** sensor frames, messages, files, configuration.
  - Validate it, including every size before reading.
  - Check `std::isfinite()` on external floats before range checks or narrowing casts: `x > 0` passes `+inf` (YAML
    `.inf`) and `!(x < 0)` passes `NaN`.
  - Verify third-party parser behaviour: some throw on type mismatch, and C-style parsers (`sscanf`, `tinyxml2`) accept
    trailing text after a number.
  - Report it once.
  - Return an empty or error result.
- **A broken internal invariant stops the process,** because continuing on a corrupted state is unsafe. Use an
  always-on check that logs and calls `std::abort()`. Plain `assert` is compiled out when `NDEBUG` is defined, which
  CMake's Release and RelWithDebInfo builds do, so keep it only for expensive checks wanted in debug builds.
- **Third-party libraries throw.** Inference runtimes and vision libraries report errors as exceptions. The module
  that owns the library (§1.5) catches them per frame and returns an error result, so the "never throws" promise
  above it holds.
- **A process that stops must come back.** A supervisor (systemd or a process manager) restarts it, and its
  consumers switch to a safe behaviour while it is gone (§1.2).
- **Start-up and run time differ:**
  - At start-up (configuration, model loading, library versions), fail fast. A constructor may throw, and `main`
    catches it.
  - In per-frame code, never throw. Return, report, and keep serving the next frame.
- **Log a recurring failure once,** then count it and report the count periodically. One line per frame floods the
  log and hides everything else.

**Example.**
```cpp
// Always on, including release builds.
#define ALWAYS_CHECK(cond)                   \
  do {                                       \
    if (!(cond)) {                           \
      logFatal(__FILE__, __LINE__, #cond);   \
      std::abort();                          \
    }                                        \
  } while (false)
```

### 3.4 Error results are types [C++23 `std::expected`; Core Guidelines]

**Why.** Sentinel values (`-1`, `0`, an empty string meaning "failed") are easy to forget to check, and they
collide with real values.

**How.**
- Use `std::optional<T>` for "maybe absent" with no reason needed.
- Use `std::expected<T, Error>` (C++23) for a recoverable failure that carries a reason. On older standards, use a
  backport such as `tl::expected`, aliased into your own namespace (§1.5).
- Either way, the failure path is in the signature.

**Example.**
```cpp
// expected = std::expected on C++23, or your alias of tl::expected on older standards
expected<Calibration, std::string> parseCalibration(const std::string& text);

const auto calibration = parseCalibration(text);
if (!calibration) {
  reportOnce(calibration.error());
  return;
}
apply(*calibration);
```

### 3.5 Preconditions now, contracts later [C++26 P2900]

**Why.** C++26 adds language contracts (`pre`, `post`, `contract_assert`). The committee adopted them in 2025 and
still debates them, and compiler support is new. Code that has to build on older compilers can't use them yet.

**How.** Write preconditions as named checks at the top of a function, so they map one-to-one onto `pre(...)`
later. Use the always-on check from §3.3 for them: a plain `assert` vanishes in release builds, so it has nothing to
carry over. Don't scatter the same checks through the function body.

### 3.6 No mutable globals; explicit start-up order [Core Guidelines; Gregory]

**Why.** Mutable globals and singletons stop code from being tested in isolation, and from running two instances in
one simulation. They also make threading reasoning global. Static initialisation order across files is unspecified,
so a global that uses another global can crash before `main`.

**How.**
- Collaborators come in through constructors.
- Subsystems start and stop in an explicit order, written down in one place (usually `main` or a composition root).
- Constants are `constexpr`. Truly global services, such as a logger, are configured once at the top of `main`.

### 3.7 `const` member functions are safe to call concurrently [Meyers]

**Why.** Callers assume that a `const` method can be called from several threads without locking. A `mutable` cache
inside a `const` method breaks that assumption silently.

**How.** Either avoid `mutable` state, or guard it with a mutex or an atomic. Document any class that is not safe
for concurrent `const` use.

### 3.8 Compile-time checks and named constants [Core Guidelines; McConnell]

**Why.** A check the compiler runs can't be skipped, and a magic number in a function body hides its unit and its
reason.

**How.**
- Prefer `static_assert` and `constexpr` to runtime checks and comments: table sizes, derived constants, layout
  assumptions.
- Give every tunable number a name, a unit and one home:
  - a file-local `constexpr` for one file's values;
  - a config struct passed to the constructor for a component with many knobs;
  - runtime configuration for values operators change.

### 3.9 Header hygiene [Reddy]

**Why.** In a large codebase, headers decide build times. One heavy include in a widely used header recompiles
everything.

**How.**
- Headers are self-contained, and include what they use.
- Forward-declare types that appear only by reference or pointer.
- Use Pimpl only at coarse boundaries, and only when build times hurt. It adds an allocation and an indirection.

### 3.10 Shift left: warnings, sanitizers and hardening flags [Winters; OpenSSF]

**Why.** A bug the compiler or a sanitizer catches on a developer machine costs minutes. The same bug found on a
robot costs days.

**How.**
- Treat warnings as errors on changed code. Use a formatter and `clang-tidy`.
- Run AddressSanitizer and UndefinedBehaviorSanitizer on replayed recordings. It's cheap, and they catch lifetime
  and overflow bugs that unit tests miss. Run ThreadSanitizer whenever threading changes.
- Start from the OpenSSF *Compiler Options Hardening Guide for C and C++* for warning and hardening flags. Drop only
  the flags a measurement says you can't afford.

### 3.11 Ship a hardened standard library [Google 2024; C++26 P3471; OpenSSF]

**Why.** Out-of-bounds access is undefined behaviour: in the field, it shows up as random corruption far from its
cause. The old habit was to run release builds unchecked for speed. Production data now says the checks cost far
less than assumed:
- Google enabled libc++ hardening (LLVM's standard library, in its "fast" mode, built with a modern Clang) across
  its C++ fleet. It reports an average cost of 0.30% and over 1,000 bugs found (its own production figures).
- Chromium has shipped hardened libc++ since 2022.
- LLVM documents its "fast" hardening mode as meant for production.
- C++26 defines a hardened implementation of the standard library as an option. Whether, and how, an implementation
  provides it is up to the vendor.

**How.**
- Turn the library's bounds and null checks on in release builds:
  - `-D_GLIBCXX_ASSERTIONS` for libstdc++ (also part of `-fhardened` on GCC 14+);
  - `-D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST` for libc++ (LLVM 18+).
- A failed check terminates the process at the bug, instead of corrupting state.

**Limits.**
- No comparable fleet figure exists for libstdc++'s `_GLIBCXX_ASSERTIONS`, or for old compilers. Measure the cost
  on your oldest target before relying on the 0.3%.
- In per-pixel or per-point inner loops a check can block vectorisation. Measure there, and fix it in that loop
  (§4.10). Don't turn hardening off globally.

### 3.12 Names say what a thing is [Ousterhout; McConnell]

**Why.** A name is the documentation every reader sees first. A vague one (`data`, `tmp`, `x`, `process()`) makes
each reader open the body to learn what it holds or does.

**How.**
- Name a variable for what it holds and a function for what it does or returns: `retryLimit`, not `x`;
  `canEditPost(user, post)`, not `check()`.
- Booleans read as a yes/no question: `isValid`, `hasJpegImage`.
- Put the unit or frame in the name when the type doesn't carry it (§1.3): `rangeM`, `stampNs`.
- One word per concept across the codebase: don't mix `get`, `fetch` and `load` for the same action.
- Short names only in short scopes: `i` in a three-line loop is fine; a member or a parameter gets a full name.
- If no precise name comes to mind, the thing may be doing two jobs; split it.
- Case style follows the repo's standard (§7.7).

### 3.13 Clear code first; comments say why [Fowler; Ousterhout; McConnell]

**Why.** A comment that repeats the code adds clutter and goes stale when the code changes. The comments worth
writing hold what the code can't show: a reason, a constraint, a trap. Coding agents now read most code before
people do; short comments guide them and anyone who changes the code, and long ones bloat every file.

**How.**
- Before commenting what a line or block does, make the code say it: rename (§3.12), or extract a function named
  for the job, `canEditPost(user, post)` in place of `// check if user can edit post`.
- Code that reads clearly gets no comment.
- Write a comment, one or two lines, for:
  - a non-obvious reason or trade-off: an unusual approach, an optimisation, a workaround for a library or driver
    quirk;
  - a guard against a well-meant "fix": an ordering that matters, an object that isn't thread-safe, a check that
    looks redundant;
  - a constraint the syntax doesn't show: a hardware limit, a protocol detail, a maths rule.
- A public declaration's comment states its contract (§3.2) in at most three lines: what it does for callers, never
  the steps, and what types and names can't carry (a drop policy, threading, a call-order rule). Ownership and units
  go in the types and names (§3.1, §1.3). A private helper gets one only when its logic is tricky.

```cpp
// What: repeats the code.
// wait 50 ms
std::this_thread::sleep_for(50ms);

// Why: says what the code can't.
// the sonar driver drops frames when polled faster than 20 Hz
std::this_thread::sleep_for(50ms);
```

---

## 4. Performance (soft real time)

### 4.1 Estimate while designing; measure before tuning [Dean & Ghemawat; Ousterhout; McConnell]

**Why.** Knuth's "premature optimisation is the root of all evil" is usually quoted without its second half: don't
pass up the critical 3%.
- Code written with no thought for performance ends with a *flat profile*: no single hotspot, only many small costs.
  No profiler can fix that cheaply.
- Micro-tuning by guesswork, on the other hand, makes code harder to read for gains nobody measured.

**How.**
- **While designing, estimate on the back of an envelope.** Count per frame:
  - copies and allocations;
  - bytes moved;
  - host-to-GPU transfers;
  - inter-process hops.

  Multiply by rough unit costs. Choose the faster alternative when it costs little readability.
- **While tuning, measure first.** Keep a benchmark before and after each optimisation, and revert the ones that
  don't measurably help.

**Example.** A 1280×720 RGB frame is about 2.8 MB. At 30 Hz, each full copy moves about 83 MB/s. Three copies plus a
host-to-GPU upload per frame is cheap on a desktop and noticeable on a small board with shared memory. The estimate
takes a minute and tells you whether the copies matter.

**Limits.** An estimate chooses data layout and algorithms. It doesn't justify abstractions "for performance"; that
takes a measurement (§2.10).

### 4.2 Measure on the target, GPU and memory first [Gregg; added]

**Why.** A desktop profile misleads you about an embedded board: different cache sizes, memory bandwidth, GPU and
thermal limits. When inference dominates, CPU micro-tuning moves nothing.

**How.**
- Profile on the board, with the vendor's GPU and system tools plus `perf`.
- Look at GPU time, GPU memory and transfers before CPU time, but still budget operation counts on CPU perception and
  planning searches (for example, brute-force candidate sweeps over hundreds of contour points per frame).
- Microbenchmarks prevent regressions, but check that their input resembles real frames.

### 4.3 Look at every resource, and at waiting [Gregg]

**Why.** A missed frame isn't always a thread computing too long. Often it is a thread waiting: on IPC, a GPU
synchronisation, a disk write or a lock.

**How.**
- **USE method:** for each resource, check utilisation, saturation (queueing) and errors. The resources are:
  - CPU cores;
  - GPU;
  - memory (often shared between CPU and GPU on embedded boards);
  - storage;
  - network and IPC.
- **Off-CPU analysis:** trace where threads block, not only where they burn cycles.

### 4.4 Measure end-to-end latency across processes [Bédard 2022]

**Why.** In a message-passing system, per-process timings don't add up to what the robot experiences. Queues, hops
and scheduling between processes add latency that no single process sees.

**How.**
- Carry the source timestamp in every message, and log the message's age at each consumer. That alone shows where
  time goes. Across machines, the age is only as accurate as clock sync (§1.3).
- For detail, use a low-overhead tracer built on kernel tracing (LTTng) to follow each message through every hop.
  Such tracers are designed to stay on in field builds. The ros2_tracing authors measured a few microseconds per
  message; check that on your own target.

### 4.5 Batch GPU work [Acton]

**Why.** "Where there is one, there are many." Real-time systems rarely process one item; they process streams and
sets. Each GPU call has a fixed launch and synchronisation cost.

**How.** Run tiles, patches or crops through one inference call, not one call each. Do the batching inside the
module that owns inference: it collects a frame's crops and runs them together. Widen the public API to take
batches only when a second caller actually needs it (§2.10).

### 4.6 Move large buffers; don't copy them [Meyers]

**Why.** Images, point clouds and tensors are megabytes each. A hidden copy per frame is real bandwidth.

**How.**
- Give large types move constructors, and mark them `noexcept`. Otherwise `std::vector` copies them on
  reallocation.
- Pass by `const&` to observe, and by value plus `std::move` to take ownership.
- Never `return std::move(local);`: it blocks return-value optimisation.
- Remember that `std::move` is only a cast. It does nothing unless a move constructor or assignment receives the
  result.

### 4.7 Reuse buffers; know your allocations [Gregory; Dean & Ghemawat]

**Why.** General-purpose allocation has unpredictable latency and fragments memory over long runs. Allocating an
image-sized buffer every frame also churns the cache.

**How.**
- Allocate frame-sized buffers once and reuse them.
- Let APIs accept a caller-provided output buffer.
- Take an allocation profile before deciding allocations don't matter.
- Reach for custom allocators, pools or `std::pmr` only when a profile shows allocator time.

### 4.8 Contiguous data [Carruth; Nystrom; Dean & Ghemawat]

**Why.** CPUs stall for hundreds of cycles on a cache miss. Node-based containers (`std::map`, `std::list`) chase
pointers. Asymptotic complexity hides that cost at the small N common in robotics.

**How.**
- For small N, prefer `std::vector` with a linear scan, or a sorted `std::vector` with binary search.
- For larger N, `std::unordered_map` before `std::map`. A flat hash map is faster still, but C++17 has none in its
  standard library; use one only if a library you already depend on provides it (§1.5).
- Prefer indices to pointers.
- Keep pixel, beam and point data in contiguous buffers.

**Limits.** For a dozen objects per frame, layout hardly matters; don't restructure code for it.

### 4.9 Caches and lookup tables depend on the target [Meyers (`constexpr`); Nystrom (dirty flag); added]

**Why.** A `constexpr` constant is free. But a large precomputed table, or a cached result, competes for cache. On a
small embedded CPU, recomputing can be faster than fetching a table that doesn't fit in cache.

**How.** Before adding a table or a cache to a hot path, benchmark it on the smallest target. Recompute only when an
input changes (the "dirty flag" pattern), and keep the cached data small.

### 4.10 Bounds checks are cheap; fix the exceptions locally [Google 2024; added]

**Why.** Fleet-wide libc++ hardening cost about 0.3% (self-reported, §3.11), partly because compilers remove
redundant checks. Turning safety off globally for speed is no longer justified; measure the cost on your own
targets and toolchain.

**How.**
- Keep the checks on by default.
- In a per-pixel or per-point loop where a profile shows a cost, fix that loop: iterate with a range, or check the
  bounds once before the loop.
- Review every such unchecked spot like any other risky code.

### 4.11 Help the optimiser in hot loops [Carruth]

**Why.** Possible pointer aliasing stops the compiler from keeping values in registers or vectorising.

**How.**
- In a verified hot loop, copy members into locals.
- Avoid writing through pointers that may alias the data being read.
- Use internal linkage (an anonymous namespace), so the optimiser sees every caller.
- `const` on a pointer or reference promises the optimiser nothing about aliasing. `__restrict` (a GCC and Clang
  extension) does, and it is a promise you must keep.
- Confirm the effect with a microbenchmark before keeping the change.

---

## 5. Concurrency

### 5.1 Design around ownership, not locks [Williams]

**Why.** Shared mutable state behind mutexes scales badly in reasoning: every reader must know every lock. Data
that has one owner at a time needs no lock.

**How.** A worker owns its data and hands results over through a mailbox, a future or a bounded queue. Pass
immutable snapshots, such as `std::shared_ptr<const Result>`, rather than sharing mutable object graphs.

### 5.2 RAII for threads and locks [Williams]

**Why.** A thread that isn't joined calls `std::terminate`. A lock released by hand is eventually not released.

**How.**
- Use `std::scoped_lock` or `std::unique_lock`.
- Join every thread in a destructor (or use `std::jthread` on C++20).
- Declare a thread member *last*. Members are constructed in declaration order, so the thread starts only after the
  data it uses exists. A `std::jthread` (or a joining wrapper) declared last is also destroyed, and so joined,
  first. A plain `std::thread` must be stopped and joined explicitly in the owner's destructor.

### 5.3 Deadlock rules [Williams]

**Why.** Deadlocks come from a few repeated patterns, and each one has a simple rule against it.

**How.**
- Never call a callback or another subsystem while holding a lock.
- Keep critical sections short: no I/O, logging or heavy maths inside them.
- Take multiple locks together with `std::scoped_lock`, or always in one global order.

### 5.4 Bounded queues with an explicit drop policy [Nystrom; added]

**Why.**
- An unbounded queue turns a slow consumer into growing latency and, eventually, an out-of-memory crash.
- For a stateless perception stage, a stale frame is worth less than no frame: processing old data delays the
  newest information.

**How.**
- Every queue has a bound and a stated policy. For inputs to stateless perception stages, prefer *latest-only*:
  keep the newest item and drop the rest.
- Stateful consumers need every message: trackers, odometry, anything that integrates over time. Give them a
  bounded FIFO, and raise an alarm on overflow instead of dropping silently.
- Count drops and report the rate periodically. A drop is expected; an unseen drop rate is not.
- Set middleware queue depths on purpose, not by default.
- Size framing and wire buffers strictly larger than one maximum message (headroom for headers and a second queued
  message); an exact-fit buffer can spin or disconnect at peak payload size.
- Never silently truncate mixed-priority fixed-cap outputs (such as draw lists): log when full and prioritise rather
  than letting one source crowd out another.
- In deterministic replay (§1.4), switch the policy to "process everything", so results are reproducible.

**Example.**
```cpp
template <typename T>
class LatestValue {
 public:
  void put(T value) {
    std::scoped_lock lock(mutex_);
    if (value_) ++dropped_;
    value_ = std::move(value);
  }
  std::optional<T> take() {
    std::scoped_lock lock(mutex_);
    std::optional<T> out = std::move(value_);
    value_.reset();
    return out;
  }
  uint64_t dropped() const { std::scoped_lock lock(mutex_); return dropped_; }

 private:
  mutable std::mutex mutex_;
  std::optional<T> value_;
  uint64_t dropped_ = 0;
};
```

### 5.5 Consistent snapshots [Nystrom; Williams]

**Why.** A consumer that reads while a producer writes sees half-old, half-new state.

**How.**
- **Within one thread,** double buffering works as Nystrom describes: write into a back buffer, and swap it with
  the front buffer at a frame boundary.
- **Across threads,** a plain swap is a data race: after the swap, the producer writes into a buffer a reader may
  still be reading. Publish an immutable snapshot instead:
  - the producer builds a new `std::shared_ptr<const T>` and swaps it in under a mutex;
  - each reader copies the pointer and keeps its snapshot alive for as long as it needs it.
- A triple buffer is the alternative when allocating per update is too expensive.

**Example.**
```cpp
template <typename T>
class Snapshot {
 public:
  void publish(std::shared_ptr<const T> next) {
    std::scoped_lock lock(mutex_);
    current_ = std::move(next);
  }
  std::shared_ptr<const T> get() const {
    std::scoped_lock lock(mutex_);
    return current_;
  }

 private:
  mutable std::mutex mutex_;
  std::shared_ptr<const T> current_;
};
```

### 5.6 Don't oversubscribe the cores [Williams]

**Why.** More busy threads than cores cause context switches, cache eviction and jitter.

**How.** Count every thread: your own, plus the GPU runtime's and the middleware's. Size worker pools to the cores
that are actually free.

### 5.7 Cooperative cancellation [C++20]

**Why.** Killing a thread mid-work leaves locks held and state half-written.

**How.**
- A worker checks a stop request between units of work and exits cleanly: `std::jthread` with `std::stop_token` on
  C++20, or a `std::atomic<bool>` stop flag on older standards.
- Shutdown order is the reverse of start-up (§3.6).

---

## 6. Testing

### 6.1 Hermetic and deterministic [Winters]

**Why.** A flaky test stops being trusted, and an untrusted test suite stops catching regressions.

**How.**
- No hardware, network or live middleware in unit tests.
- Fixed seeds, injected fake clocks.
- If logic can only be tested on a live robot, it is in the wrong layer (§2.6).

### 6.2 Test behaviour through public interfaces [Winters]

**Why.** Tests that reach into internals break on every refactor. Then refactoring gets avoided.

**How.** Test through the same interface callers use. Name each test after the behaviour it pins
(`EmptyFrame_ReturnsNoDetections`), not after the function it calls.

### 6.3 Seams for code that touches hardware [Feathers]

**Why.** Robotics logic is entangled with drivers and clocks. A seam lets you substitute them without editing the
code under test.

**How.**
- **Object seam:** an interface plus a fake. Use it for most logic.
- **Link seam:** link a simulator `.cpp` in place of a driver `.cpp`. It has zero runtime cost in production.
- **Template seam:** `template <typename Clock>`. Use it only where a hot path can't afford a virtual call.

### 6.4 Characterisation tests before touching untested code [Feathers]

**Why.** Code without tests can't be refactored safely, because nothing tells you that behaviour changed.

**How.** Before changing such code, pin its current outputs on representative inputs, recordings included. Then
change the structure, and keep the outputs the same, or justify every difference. "The same" means exact where the
code is deterministic, and within the tolerances of §1.4 where it isn't.

### 6.5 Bug fixes start with a failing test; chosen semantics get pinned [Feathers; added]

**Why.**
- A fix without a reproducing test may not fix the bug, and the bug can come back unnoticed.
- Design choices that could go either way drift when nobody wrote them down. Examples: what happens when one branch
  fails, or whether a match ignores orientation.

**How.**
- Write the failing test first, then fix.
- When you make a design choice, add a test that pins it, so that changing it later is a deliberate act.

### 6.6 Replay tests [Gregory; added]

**Why.** Unit tests don't cover real sensor noise, timing, or interactions between processes.

**How.** Run whole processes on reference recordings (§1.4), and compare their outputs with saved results, within
the tolerances of §1.4. This is the safety net for refactors, ports and dependency upgrades.

### 6.7 Property-based tests and fuzzing at trust boundaries [Claessen & Hughes 2000; tools: FuzzTest, libFuzzer]

**Why.**
- Hand-written test inputs cover the cases the author thought of. Parsers of outside data fail on the ones nobody
  thought of.
- Property-based testing generates inputs and checks properties that must always hold. It originated with QuickCheck
  and now exists in about 40 languages.
- Coverage-guided fuzzing steers the generated inputs towards new code paths.

**How.**
- Every parser of outside input (messages, files, configuration, recordings) gets a fuzz test. Useful properties:
  - it never crashes or reads out of bounds;
  - encoding then decoding returns the input;
  - an invalid input is rejected, not half-read.
- Run fuzzers under AddressSanitizer.
- FuzzTest (Google) writes such tests next to GoogleTest tests.

**Example.**
```cpp
#include "fuzztest/fuzztest.h"

void ParseNeverCrashes(const std::string& bytes) {
  (void)parseMessage(bytes);  // may return an error; must never crash or read out of bounds
}
FUZZ_TEST(MessageParser, ParseNeverCrashes);
```

### 6.8 Test the tests [Petrović 2021; added]

**Why.** A test that passes no matter what the code does gives false confidence. Coverage numbers don't reveal this.

**How.**
- **Mutation testing:** make small edits to the code (flip a condition, change a constant) and check that some test
  fails. Google runs this on changed code during code review. Each mutant that survives points at a test that checks
  too little.
- **Manual minimum:** after writing a test, change one expected value, see the test fail, then restore it.

---

## 7. Changing code safely

### 7.1 Two hats [Fowler]

**Why.** A commit that both restructures and changes behaviour can't be reviewed or bisected. When the robot
misbehaves, you can't tell which half caused it.

**How.**
- Refactor and change behaviour in separate commits.
- A port or refactor keeps behaviour. Bugs found on the way are reported, then fixed in their own change with their
  own test (§6.5).
- Dead code found on the way is reported too; removing it is its own change.

### 7.2 Small, single-purpose changes [Winters]

**Why.** Small changes get reviewed properly, bisect cleanly and conflict less.

**How.**
- One logical change per commit, each one building and passing tests.
- Mechanical changes (renames, reformatting, header moves) go in a separate, behaviour-neutral commit before the
  change that needs them.

### 7.3 Replace subsystems with a strangler fig [Fowler 2004]

**Why.** Rewriting a subsystem in one go means a long branch, a big-bang switch-over and no way back.

**How.**
1. Build the new subsystem beside the old one.
2. Move consumers over one at a time, checking parity on recordings (§1.4).
3. Delete the old one only when nothing uses it.

### 7.4 Sprout and wrap [Feathers]

**Why.** Adding another conditional to a large, untested function makes it worse, and leaves the new logic
untested too.

**How.** Put new logic in a new function or class with its own tests (sprout), or wrap the old function (wrap). The
old code is touched only at the call site.

### 7.5 Delete; don't comment out [Winters]

**Why.** Dead code, commented-out blocks and unused flags cost every reader time, forever. Version control keeps the
history.

**How.** Delete obsolete code paths, in their own commit. Mark a known limitation with a comment that names the
limit and the upgrade path, not with dead code.

### 7.6 Group data that travels together [Fowler]

**Why.** Long parameter lists invite swapped arguments, and values that always travel together (`x, y, z, qx, qy,
qz, qw`) hide a missing type.

**How.** Make a struct (`Pose`, `CameraIntrinsics`, `ModelInputSpec`) and pass that.

### 7.7 Local conventions win; docs change with the code [added; McConnell]

**Why.** Inconsistency costs more than any single convention gains. A codebase's own standard has reasons a book
can't know.

**How.**
- On style and structure, follow the existing standard, even where this guide or a book prefers otherwise. Raise a
  misfit as a proposal; don't work around it.
- On correctness (contracts, error handling, safety checks, parity with training), don't silently follow either
  side: raise the conflict and settle it explicitly.
- Propose structural changes separately from fixes.
- Update comments and documentation in the same commit as the behaviour.

---

## 8. AI-assisted development

### 8.1 What the evidence says (as of 2026) [Paradis 2025; Perry 2023; Pearce 2022; DORA 2024, 2025]

Only peer-reviewed studies at leading venues, and the largest industry survey programme, are used here.

- **Speed (vendor-run):** in a randomised trial at Google (ICSE-SEIP 2025, 96 engineers, one enterprise-style
  task), AI tools significantly shortened the time spent. The effect was larger for engineers who code more hours
  per day. Google studied its own internal tools, so take the direction, not the size. The authors also warn that
  the result may not carry over to other tools, companies or periods.
- **Security and confidence:** in a controlled user study (ACM CCS 2023; 47 participants, about two-thirds of them
  undergraduates; OpenAI Codex), participants with an AI assistant wrote less secure code in four of five tasks,
  and were *more* likely to believe their code was secure. Participants who trusted the assistant less, and gave it
  precise instructions and function signatures, wrote more secure code. That last point is an observation, not a
  tested effect.
- **Vulnerable patterns:** in scenarios built to invite common vulnerability classes, a code assistant often
  reproduced them (IEEE S&P 2022). The scenarios were chosen for that, so the pattern is the finding, not the rate.
- **Team delivery (surveys; correlational and self-reported):** in both 2024 and 2025, more AI adoption went with
  lower delivery stability, while throughput turned positive in 2025. Google's announcement of the 2025 report sums
  it up: "AI doesn't fix a team; it amplifies what's already there." DORA is run by Google Cloud, which sells AI
  tools.

**Reading across them:** the gains are real but depend on the task and the setting. Confidence rises faster than
quality, and stability needs the safety nets to keep up.

### 8.2 Practice

- **Measure, don't trust the feeling [Perry 2023; DORA 2025].** Judge AI use by outcomes you already track: lead
  time, defects, reverted changes, review time.
- **Keep the safety nets [DORA 2025].** Strong automated testing, mature version control and fast feedback are what
  turn AI output into gains. Everything in §6 and §7 matters more with AI, not less.
- **Keep changes small [DORA 2024, 2025; Winters].** AI makes large diffs cheap to write but not cheap to review.
  Split generated work into the same small, single-purpose commits as hand-written work.
- **You own what you merge [added].** Review generated code against the boundary rules in §1: units and timestamps,
  declared contracts, no silent fallbacks, nothing inferred from names. Generated code tends to fill gaps with a
  plausible default, which is how silent failures start.
- **Check tests independently [added; Petrović 2021].** When one prompt writes both the code and its tests, both
  can carry the same misunderstanding. Review the tests against the specification, see them fail first (§6.8), and
  use mutation testing to find weak ones.
- **Specify precisely [Perry 2023, observational; added].** Give the tool exact instructions, the function
  signatures and the constraints: units, error policy, threading, target standard. Be more careful with cross-cutting changes in a large codebase
  whose unwritten conventions the tool can't see.
- **Write the rules where tools and people both read them [added].** Keep architecture rules and build/test commands in
  the repository, and move every checkable rule into deterministic scripts, hooks or compiler flags (§2.5 levels, §3.10
  warnings and hardening) rather than long prose. Give coding agents a short, high-signal rules card of non-default
  conventions and recurring mistakes (such as `CODING_RULES.md`) instead of loading a full reference guide on every
  edit, and pair fast local checks with tiered review.

---

## 9. Where principles pull against each other

In the cases below, two principles in this guide pull in opposite directions. The table gives the resolution for
each.

| Tension | Resolution |
|---|---|
| "Fail loudly" (§1.1, §1.5, §3.3) vs "never throw in per-frame code, log once" (§3.3) | It depends on when. Start-up problems (configuration, model metadata, library versions) stop the process. Problems with per-frame input skip that input, log the first occurrence, and count the rest. |
| "Latest-only queues drop frames" (§5.4) vs "deterministic replay" (§1.4) | The queue policy is a mode. Live operation drops and counts; deterministic replay processes everything. Timing behaviour gets its own real-time-speed replay. Stateful consumers never drop: they get a bounded FIFO with an overflow alarm. |
| "Use the monotonic clock" (§1.3) vs "deterministic replay" (§1.4) and "fake clocks in tests" (§6.1) | Logic uses data time through an injected clock. The monotonic clock only measures the process's own compute time and drives watchdogs. |
| "Batch GPU work" (§4.5) vs "no speculative abstraction" (§2.10) | Batch inside the module that owns inference. The public API takes batches only once a second caller needs them. |
| "Make interfaces somewhat general-purpose" (§2.2) and "invest in design" (§2.1) vs "no speculative abstraction" (§2.10) | Shape an interface for the uses you know of, so it stays deep. Don't add implementations, options or layers for uses you don't know of. |
| "Invariant failures and hardening checks abort" (§3.3, §3.11) vs "keep serving frames" (§3.3) | Aborting on a bug is correct; serving from a corrupted state isn't. Availability comes from a supervisor restarting the process, and from consumers switching to a safe behaviour while it is gone (§1.2, §3.3). |
| "Diff outputs before and after a change" (§1.4, §6.4) vs non-deterministic GPU inference | Compare exactly what is deterministic, and the rest within per-stage tolerances. Pin the engine build for replay. |
| "Estimate while designing" (§4.1) vs "no speculative abstraction" (§2.10) and "measure before tuning" (§4.1) | An estimate picks data layout and algorithms, which cost nothing extra to get right early. It never justifies an extra abstraction layer or a cache; those need a measurement (§4.9). |
| "Hardened checks on" (§3.11) vs "measure hot loops" (§4.10) | Checks stay on globally. Only a loop that a profile shows to be costly gets a local, reviewed exception. |
| "Define errors out of existence" (§2.4) vs "never continue with a degenerate value" (§2.4, §3.3) | Define away only cases where the result stays true (an empty list). Bad sensor values are reported and skipped, never clamped. |
| "Use `shared_ptr` sparingly" (§3.1) vs "pass immutable snapshots between threads" (§5.1) | Shared immutable data fanned out to several consumers is exactly the case `std::shared_ptr<const T>` is for. Sparingly means: not as a default for single ownership. |
| "Keep dependencies few" (§1.5) vs backports and fuzzing tools (§3.4, §6.7) | Small, header-only or test-only dependencies are acceptable when they replace hand-written code. They are still listed and pinned like any other dependency. |
| "Strong types for units" (§1.3) vs "no speculative abstraction" (§2.10) | Strong types go where units have actually been mixed, and at API boundaries. Inside functions, unit-suffixed names are enough. |
| "Port keeps behaviour" (§7.1) vs "fix bugs with a failing test" (§6.5) | Both hold, in order. The port lands unchanged; then each bug found on the way is fixed in its own commit with its own test. |
| "Local conventions win" (§7.7) vs any principle here | On style and structure, the codebase's standard wins, and a conflicting principle here is raised as a proposal. On correctness (contracts, error handling, safety checks, parity), neither side wins silently: the conflict is raised and settled explicitly. |

---

## 10. When the scope changes

These techniques are sound, but pay off outside soft-real-time perception. Bring each one back when its trigger
holds.

| Technique | Source | Bring back when |
|---|---|---|
| `mlockall`, page pre-touch, `isolcpus`, core pinning, real-time scheduling | Gregg | You own a hard-deadline loop: control at hundreds of Hz to kHz, or a hardware interface with deadlines |
| Lock-free SPSC ring buffers, acquire/release atomics, avoiding priority inversion | Williams | A real-time thread must hand data to a non-real-time one |
| False sharing, `alignas(64)` padding | Williams | A profile shows cache-line contention between threads |
| Job systems and task graphs instead of one thread per subsystem | Gregory | A process runs many parallel workloads, such as several models or sensors at once |
| Stack/linear/pool allocators, `std::pmr`, object pools | Gregory; Nystrom; Lakos | A profile on the target shows allocator time, or fragmentation over long runs |
| Struct-of-arrays, hot/cold data splits | Acton; Nystrom | The CPU processes thousands of elements per tick |
| Spatial partitioning (grids, k-d trees, BVHs) | Nystrom | Geometric queries over thousands of points or obstacles |
| Top-down microarchitecture analysis | Gregg | A CPU kernel dominates once the GPU work is optimised |
| CRTP and policy-based static polymorphism | Iglberger | A profile shows virtual dispatch in an inner loop |
| Inspecting generated assembly, optimisation remarks | Carruth | Proving that an abstraction in a hot loop costs nothing |
| Pimpl everywhere, strict forward-declaration discipline | Meyers; Reddy | Incremental builds become a real wait |
| ABI-stable shared libraries (vtable order, layout rules) | Reddy | You ship binary libraries or plugins to other teams |
| C++26 contracts in code | P2900 | Every target's compiler supports them |

---

## Sources

### Vetting standard

- **Books:** Goodreads above 4.0 with a substantial number of ratings, by an author with recognised industry or
  academic standing.
- **Papers** must meet all three:
  1. **Peer-reviewed at a leading venue in their field,** for example:
     - ML: NeurIPS, ICML, ICLR, JMLR, Nature-family journals;
     - software engineering: ICSE, IEEE TSE;
     - security: CCS, IEEE S&P;
     - programming languages: ICFP, PLDI;
     - robotics: IEEE RA-L, ICRA, IROS;
     - data and ML practice: FAccT, CACM.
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
- **Non-paper sources** (industry reports, guides, standards) are accepted when they are an official standard, or
  report production use by an organisation with standing and agree with an independent signal. Their figures are
  marked as self-reported.

### Books

| Key | Book | Goodreads | Author |
|---|---|---|---|
| Winters | *Software Engineering at Google*, Winters, Manshreck, Wright (2020) | 4.20 | Google Principal Engineer, C++ library lead; chair of ISO C++ Library Evolution |
| Ousterhout | *A Philosophy of Software Design*, 2nd ed. (2021) | 4.22 | Stanford CS professor, creator of Tcl, ACM/IEEE Fellow |
| McConnell | *Code Complete*, 2nd ed. (2004) | 4.30 | Former editor-in-chief of *IEEE Software* |
| Feathers | *Working Effectively with Legacy Code* (2004) | 4.14 | Software architect specialising in large codebases |
| Fowler | *Refactoring*, 2nd ed. (2018) | 4.24 | Chief Scientist, ThoughtWorks |
| Meyers | *Effective Modern C++* (2014) | 4.57 | C++ consultant and author for 25+ years |
| Iglberger | *C++ Software Design* (2022) | 4.47 | Creator of the Blaze maths library |
| Reddy | *API Design for C++*, 2nd ed. (2024) | 4.06 | Former lead engineer at Pixar, IEEE Fellow |
| Gregory | *Game Engine Architecture*, 3rd ed. (2018). A 4th edition (2026, two volumes, C++ up to C++23) exists, not yet rated | 4.41 | Lead programmer, Naughty Dog |
| Nystrom | *Game Programming Patterns* (2014) | 4.48 | 8 years at EA, engineer at Google |
| Williams | *C++ Concurrency in Action*, 2nd ed. (2019) | 4.27 | Co-author of the standard threading proposals |
| Gregg | *Systems Performance*, 2nd ed. (2020) | 4.49 | Former Netflix performance architect, Intel Fellow |
| Huyen | *Designing Machine Learning Systems* (2022) | 4.44 | Stanford CS 329S lecturer, formerly NVIDIA and Netflix |

### Papers

| Key | Paper | Venue | Citations | Why it passes |
|---|---|---|---|---|
| Sculley | "Hidden Technical Debt in Machine Learning Systems" (Google) | NeurIPS 2015 | 3,296 | Top venue, highly cited |
| Mitchell 2019 | "Model Cards for Model Reporting" (Google) | FAT* (now FAccT) 2019 | 5,252 | Very highly cited; model cards are adopted in practice |
| Bédard 2022 | "ros2_tracing: Multipurpose Low-Overhead Framework for Real-Time Tracing of ROS 2" | IEEE RA-L 7(3) | 99 | Top robotics journal; modest count, but the tool ships with ROS 2. Its overhead figure is the authors' own measurement |
| Petrović 2021 | "Practical Mutation Testing at Scale: A view from Google" | IEEE TSE 48(10) | 101 | Top SE journal; modest count, but in daily use in Google's code review |
| Claessen & Hughes 2000 | "QuickCheck: a lightweight tool for random testing of Haskell programs" | ICFP 2000 | Most Influential ICFP Paper award (2010) | The origin of property-based testing, ported to about 40 languages |
| Paradis 2025 | "How much does AI impact development speed? An enterprise-based randomized controlled trial" (Google) | ICSE-SEIP 2025 | 107 | Peer-reviewed randomised trial, n = 96. Vendor-run (Google studying its own tools), so it counts for direction only |
| Perry 2023 | "Do Users Write More Insecure Code with AI Assistants?" (Stanford) | ACM CCS 2023 | 751 | Top security venue; independent academic user study, n = 47 |
| Pearce 2022 | "Asleep at the Keyboard? Assessing the Security of GitHub Copilot's Code Contributions" | IEEE S&P 2022 | 1,270 | Top security venue. Its scenarios were chosen to invite vulnerabilities, so only the pattern is used |

### Standards, talks and industry sources

| Key | Source | Why it's used |
|---|---|---|
| Core Guidelines | *C++ Core Guidelines*, Stroustrup and Sutter (living document) | Written by the creator of C++ and the ISO committee chair |
| C++ standards | C++20 (`jthread`, `stop_token`), C++23 (`std::expected`), C++26 (P3471 library hardening, P2900 contracts) | Official standard |
| Acton | "Data-Oriented Design and C++", CppCon 2014 | Former engine director, Insomniac Games |
| Carruth | "Efficiency with Algorithms, Performance with Data Structures" (2014), "Understanding Compiler Optimization" (2015), CppCon | Google, LLVM/Clang lead |
| Lakos | CppCon talks on physical design and allocators | Bloomberg, ISO C++ WG21 member |
| Dean & Ghemawat | "Performance Hints", abseil.io/fast/hints (2023, updated 2025) | Google Senior Fellows; gives advice rather than measured claims; agrees with Ousterhout and Carruth |
| Google 2024 | "Retrofitting spatial safety to hundreds of millions of lines of C++", Google Security Blog (Nov 2024); "Practical Security in Production", *ACM Queue* 2025 | Production deployment, self-reported; consistent with Chromium (hardened since 2022) and the LLVM hardening documentation |
| OpenSSF | *Compiler Options Hardening Guide for C and C++* (2023, updated 2025) | Linux Foundation working-group consensus guide |
| DORA 2024, 2025 | *Accelerate State of DevOps 2024* (39,000+ respondents); *State of AI-assisted Software Development 2025* (~5,000) | Not peer-reviewed, but the longest-running, largest survey programme on delivery performance. Self-reported and correlational, so only directions are used. Run by Google Cloud, which sells AI tools |
| Fowler 2004 | "StranglerFigApplication", martinfowler.com (2004) | The origin of the strangler fig pattern; same author as *Refactoring* |

### Source review (2020–2026)

Each original source was checked for newer work on the same concepts. A newer source was added only after it was
checked against the original and at least one other source.

| Original source | Outcome | Cross-check |
|---|---|---|
| Winters (2020) | Kept | Still the reference for Hyrum's Law, hermetic tests and small changes. DORA 2024/2025 independently support small batches. |
| Ousterhout (2021) | Kept | Dean & Ghemawat independently argue for keeping optimisations inside deep modules with narrow interfaces. |
| McConnell (2004) | Refined | "Measure first" holds for tuning. Dean & Ghemawat add estimating while designing, which agrees with Ousterhout's "design around the critical path". Error-handling mechanics updated with `std::expected` and contracts. |
| Feathers (2004) | Kept, supplemented | Property-based testing (Claessen & Hughes), fuzzing and mutation testing (Petrović 2021) are added alongside seams and characterisation tests. |
| Fowler (2018) | Kept | *Tidy First?* (Beck 2023) makes the same structure-versus-behaviour split, but its reviews are mixed and its rating couldn't be verified. |
| Meyers (2014) | Kept for the points used | Move semantics and ownership are unchanged since C++14; newer features come from the standards. *Embracing Modern C++ Safely* (2021) was not added: reviews rate it 3/5. |
| Gregory (2018) | Kept, newer edition noted | The concepts used here don't depend on the edition; the 4th edition (2026) isn't rated yet. |
| Nystrom, Acton, Carruth | Kept | Dean & Ghemawat agree on contiguous storage, indices over pointers and fewer allocations. |
| Williams (2019) | Kept, supplemented | C++20 cancellation added from the standard. |
| Gregg (2020) | Kept, supplemented | End-to-end message tracing added (Bédard 2022). |
| Core Guidelines | Kept, supplemented | Library hardening, with fleet-scale cost data, reverses the "release builds run unchecked" habit. |

**Dropped after vetting:**
- the GitHub Copilot speed study (Peng et al. 2023): vendor-run on its own product, unreviewed preprint, one small
  task;
- the METR trial and its 2026 update: unreviewed preprint, n = 16, which the authors now call historical;
- headline figures without a study design behind them: DORA's modelled "−7.2% stability" (self-reported survey
  data), and Google's "30% fewer segfaults" (self-reported, with no description of how it was measured).

The directions behind those figures are kept where a vetted source supports them.
