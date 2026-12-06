# Targeted builds and refactor checks

Read for expensive scripted builds, a source refactor or a change whose dependencies span several parts. Project-specific runners, dependency maps and measurements belong in indexed `Project/` resources; this procedure does not require every design to become a scripted rebuild.

## Choose the work from the change

Name the changed parameter, sketch, feature or source function and trace its consumers, mating interfaces, appearances and verification criteria. Record the controlling hypothesis, predicted measurable outcome and a comparison that could reject it. Select the smallest native build or complete parametric trial that exercises those dependencies. An isolated shape-only probe does not verify downstream parameter response.

Choose checks by effect: joint changes need motion and interference checks; external surfaces need reference/skin checks; layout changes need bed and collision checks; appearance changes need same-view comparisons; a source refactor needs before/after regression evidence. A representative probe must use the production construction and coordinate frames. Run wider integration checks after affected parts are combined; use a full rebuild when dependency coverage is uncertain or shared drivers changed.

Measure stage durations on the current device and installed Fusion build. Sample a bounded representative stage before a long loop, estimate the full workload and select a run deadline accordingly. Old timings are planning history, not universal deadlines. Use the [bounded run monitor](verification.md); an MCP timeout can leave a build running. Confirm the actual run/process state before retrying or editing. Prepare the next actions for success, geometry failure and infrastructure failure without duplicating in-flight work.

## Refactor fingerprints

Before a behavior-preserving cleanup, capture an identified saved baseline and a read-only inventory: component/occurrence relationships, all intended solids including hidden ones, body/lump counts, bounding boxes, volume, area, face/edge counts, occurrence transforms, parameters/expressions and relevant timeline health. Declare units, pose, coordinate frame, measurement accuracy, source revision and application version. Compare the same inventory after the change and after saved reopen where persistence matters.

Use independently chosen, task-appropriate absolute/relative tolerances. Stable names and numerical fingerprints help find regressions; matching aggregate values do not establish identical geometry, topology, editable history or function. Corroborate with affected parameter perturbations, motion/fit checks and localized geometry comparisons. Retessellation, kernel or version changes can invalidate an old numerical baseline: investigate differences and establish a reviewed baseline rather than silently widening tolerances.

Keep failed candidates and their measured cause in the project goal record. Follow the project's retry/escalation policy from [verification](verification.md); do not import another project's fixed attempt count or switch away from the user's objective.
