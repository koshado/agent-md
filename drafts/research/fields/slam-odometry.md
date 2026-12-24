# SLAM and odometry

**Not researched yet.** Only the evaluation rules below, from general knowledge and not from one of our own studies.

- Repeat each run. SLAM with several threads gives a different result each time.
- Use one alignment for every method, and name it. Allow a scale change only for a single camera.
- Report the share of the path that was tracked. A method that loses track early must not look better for it.
