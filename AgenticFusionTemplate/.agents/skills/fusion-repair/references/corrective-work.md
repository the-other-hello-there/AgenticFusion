# Corrective work: observe, explain, plan, verify

Read after a user reports a fault, rejects a result or a required check fails. Apply this loop through the relevant CAD, slicing or lifecycle skill. Keep one durable record in `Project/Context/` linked from `Project.md`; extend an existing plan rather than creating competing records. Answer direct user questions before another tool action.

## Establish the failure and its cause

1. Record the authorized outcome, latest acceptance criteria, actual symptom, affected source/document/job revision and original evidence. Mark rejected acceptance and dependent conclusions invalid while retaining historical measurements. Separate the user's observation, your reproduction and your explanation; an unconfirmed explanation remains a hypothesis.
2. Identify the controlling sketch, dependency, setting, toolpath or application state. Compare plausible causes when evidence does not discriminate them. Choose a bounded measurement that would distinguish those causes before changing several variables. A successful unrelated check cannot explain or close the reported failure.
3. Write the planned change, expected numerical or visible result, tolerance/comparison and an observation that would disprove the hypothesis. State which requirements could regress, what needs rebuilding and how an unsuccessful mutation will be recovered. A simplified probe proves only what it exercises; CAD feasibility follows the [evidence distinctions](../../fusion-model/references/verification.md#define-what-a-passing-result-means).

For example, a fused joint may have inadequate CAD clearance, overlapping extrusion widths, support inside the gap or an unsupported ceiling. A wider CAD gap alone does not distinguish these causes. Inspect the relevant native geometry and slice before choosing the correction. Preserve the user's required appearance, motion and manufacturing scope.

## Attempt and measure

Make the smallest authorized correction at the controlling source. After a timeout or exception, establish actual state first (for Fusion, [failure recovery](../../fusion-model/references/verification.md#recover-after-a-failure-or-timeout)). Verify the predicted result and affected requirements against the current source and actual output, using the relevant skill's readback/preview procedure. Distinguish feasibility, live state, saved state and physical behavior.

Compare expected with observed results explicitly. If the prediction fails, acceptance remains rejected: return to the cause/plan, record what was disproved and choose the next discriminating measurement or genuinely different approach. Do not repeat the same attempt without new evidence, append features to conceal an upstream cause or relabel the symptom as repaired. If a correction exposes another requirement failure, keep both in the record and resolve their common cause or dependency.

After a successful comparison, check credible recurrence and boundary conditions for that failure class, including impacted dependencies and recovery when relevant. Retain the prevention control where the work is actually performed: a governing parameter, scoped setting, dependency update or required check. A log entry or new instruction alone is not evidence of corrected CAD, toolpaths or application behavior. A remaining external dependency stays explicitly pending.

## Failure ledger and escalation

Keep the active summary in `Project.md` and details in the linked plan. For each named goal record:

| Field | Record |
| --- | --- |
| Identity | Goal, requirement, revision/run, attempt and evidence links |
| Prediction | Hypothesis, discriminating check and expected result |
| Outcome | Actual values/view, failed criteria and prediction mismatch |
| Decision | Revise this step, revisit its design, change approach, or propose a different goal preserving the overarching requirements |
| Counters | Consecutive rejected execution attempts; rejected plans separately; last demonstrated success |

Honor project-defined retry limits, scope and explicit overrides; do not import another project's three-failure/five-plan counts. At a limit, or when repeats produce no new evidence, stop that approach and reassess alternatives. Do not evade a limit by renaming a goal or clearing its history. Reset its consecutive-failure counter only after its required success is demonstrated. A different goal must still advance the authorized outcome; obtain a decision if it changes the user's scope.

During long builds, prepare the next decision for success and each credible failure, including how far back the evidence would send the work. Do not mutate dependencies concurrently with the run. Resume from the recorded result rather than starting another full build automatically.

## Scope and handoff

Retain original requirements and pending work across questions, cleanup and agent switches. Record established causes, rejected alternatives, current counts, exact artifacts and the next discriminating action so either agent can continue. Use targeted rebuilds until integration checks are warranted. This loop supplies no permission to save or close unrelated work, restart applications, delete evidence, add paid calls or perform printer operations. Follow the existing authorization and lifecycle procedures.
