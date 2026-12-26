The roadmaps (ROADMAP_CORE.md and ROADMAP_COMPLETE.md) now have ## Study Order sections listing numbered stages (1. **Stage title** ...) and backticked block ids, and I also want to run checked C++ exercises. Update the app to support both:

1. Study order (app/roadmap.py, app/store.py, app/server.py):
- Parse ## Study Order from a roadmap with roadmap.study_order(text), returning stages whose title is "Stage <n>: <title>" and whose blocks list holds the backticked block ids in order.
- In Store:
  - stages() returns the stages across both roadmaps as (stage_title, [(course, block), ...]). If a study-order entry names a block id that does not exist, raise KeyError whose message names both that block id and the roadmap filename (e.g. "<id>, listed under Study Order in <filename>").
  - path() returns an ordered dict {block_id: stage_title} for every block in the study order.
  - next_block() follows the study order (still preferring the first unticked block that already has exercise work, and ignoring unlisted optional blocks).
- In Api:
  - home() adds "stages": [{"title": ..., "blocks": [{"id", "key", "course", "study", "hours", "done"}, ...]}, ...].
  - Block summaries add "stage" (the stage title or None). Course cards replace "supplementary" with "optional" (True when none of the course's blocks are in the study order). block() sets "order" to list(path) when the block is in the study order, or the course's block ids otherwise.

2. C++ exercises (app/runner.py, app/store.py):
- Support .cpp exercises (language == "cpp", solution.cpp, check.cpp) and a cpp scratch file.
- Compile with g++ -std=c++17 -Wall -Wextra -Wpedantic -Werror -g -pthread -isystem /usr/include/eigen3 and by default -fsanitize=address,undefined -fno-sanitize-recover=all. If check.cpp contains a "// build: <flags>" line, replace the default sanitizer flags with <flags> (for example -fsanitize=thread).
- With a check, compile with -DCHECK check.cpp -lgtest -lgtest_main and run with --gtest_output=xml:report.xml (under setarch -R so g++ sanitizers don't abort under wide ASLR). Without a check, compile solution.cpp and run it directly.
- Keep the GoogleTest suite name in each reported case name ("<Suite>.<Test>"), and only mark passed=True when the program exited 0 and ran at least one case (so memory leaks, ASan/UBSan/TSan errors, or compiler warnings/errors fail with the diagnostic in output even if every GoogleTest assertion passed).
