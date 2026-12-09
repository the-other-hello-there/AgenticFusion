---
name: orca-slice
description: Coordinate FDM jobs with installed Orca-family slicers, including Snapmaker and Store builds. Discover/select the app, slice headlessly when supported and review actual toolpaths without disrupting the desktop. Use fusion-print for CAD printability and fdm-calibrate for measured tuning.
---

# FDM slicing coordinator

Read `FDM-Slicing.md`, relevant `Project.md` intent/print state and the selected `Printers.json` record. Policy lives there; do not infer preferences or ownership from installed profiles. Design-intent exceptions need a recorded rule/reason. High infill requires user-declared final status; a second support-interface material requires approval of a concrete plan before application.

For a new slicing request, read the [workflow, hierarchy and flowchart](references/workflow.md). Discover installed apps before opening/probing any candidate:

```powershell
py -3 .agents/skills/orca-slice/scripts/slicer.py list
```

Ask which slicer to use, even with one result; an unambiguous app named in the request is already chosen. Retain the choice for follow-ups; ask again for a new job. Never silently substitute an old choice or running MCP endpoint. `--executable` includes portable installs; helpers require Python 3.11+.

Load the needed procedure:

- [Settings and verification](references/settings.md): audit inherited defaults while preserving tuned scopes, translate rules, resolve conflicts and verify effective values.
- [Current-device profiles](references/profiles.md): resolve selected native inheritance/includes into a job-local snapshot; historical profiles need revalidation.
- [Test jobs and readback](references/test-jobs.md): functional samples, supported native multi-plate delivery and independent slice verification.
- [Plate planning](references/plate-planning.md): compatible multimaterial grouping, early-finishing fillers, cooling groups and actual swaps/order/collision checks.
- [Print-in-place verification](../fusion-print/references/print-in-place.md): moving joint gaps, complete ceilings, support exclusion and deposited toolpath envelopes.
- [Layer height](references/layer-height.md): apply R12 adaptive height plus smoothing; verify the saved schedule, shell coverage, support compatibility and flow.
- [Support materials](references/support-materials.md): only when proposing/applying a second interface material or diagnosing weak swap layers. Prepare the plan before requesting its required approval.
- [Startup and UI access](references/startup.md): automatic startup-dialog dismissal, discovery/launch problems, Store activation, background controls and optional MCP. Check `dialog_cleanup` and resolve reported blockers before preview; a GUI's embedded MCP is not headless.

Use verified CLI preparation/slicing, then required layer/toolpath UI preview. Before activation, follow [window reuse](references/startup.md#reuse-a-selected-slicer-window); use `--no-open` when a running instance needs a verified background handoff. Otherwise `slicer.py slice --select ID ...` opens the result. Do not open the source first. Final preview remains required; explain indispensable earlier UI setup. Inspect actual help/schema and effective settings.

Preserve the user's cursor, focus, input and clipboard. Use APIs/background controls; if tools cannot comply, retain artifacts and the exact pending UI check. Opening a window does not establish preview completion.

Use `printer-library` for portable machines/presets, `fusion-print` for CAD printability, `fdm-calibrate` for physical evidence and `slice-compare` for controlled variants. Record verified job results/exceptions in `Project.md`; reusable user preferences in `FDM-Slicing.md`. Slicing/preview does not authorize printer upload, heating, movement or printing.
