---
name: orca-slice
description: Coordinate FDM jobs with installed Orca-family slicers, including Snapmaker and Store builds. Discover/select the app, slice headlessly when supported and review actual toolpaths without disrupting the desktop. Use fusion-print for CAD printability and fdm-calibrate for measured tuning.
---

# FDM slicing coordinator

Read `FDM-Slicing.md`, relevant `Project.md` intent/print state and the selected `Printers.json` record. Its exception rules and approval gates govern every job; do not infer preferences or ownership from installed profiles.

For a new slicing request, read the [workflow, hierarchy and flowchart](references/workflow.md). Discover installed apps before opening/probing any candidate:

```powershell
py -3 .agents/skills/orca-slice/scripts/slicer.py list
```

Ask which slicer to use and keep it for the job as the [slicer-choice preference](../../../FDM-Slicing.md#workflow-preferences) requires. Never silently substitute an old choice or running MCP endpoint. `--executable` includes portable installs; helpers require Python 3.11+.

Load the needed procedure:

- [Settings and verification](references/settings.md): audit inherited defaults while preserving tuned scopes, translate rules, resolve conflicts and verify effective values.
- [Current-device profiles](references/profiles.md): resolve selected native inheritance/includes into a job-local snapshot; historical profiles need revalidation.
- [Test jobs and readback](references/test-jobs.md): functional samples, supported native multi-plate delivery and independent slice verification.
- [Plate planning](references/plate-planning.md): compatible multimaterial grouping, early-finishing fillers, cooling groups and actual swaps/order/collision checks.
- [Print-in-place verification](../fusion-print/references/print-in-place.md): moving joint gaps, complete ceilings, support exclusion and deposited toolpath envelopes.
- [Layer height](references/layer-height.md): apply R12 adaptive height plus smoothing; verify the saved schedule, shell coverage, support compatibility and flow.
- [Support materials](references/support-materials.md): only when proposing/applying a second interface material or diagnosing weak swap layers.
- [Startup and UI access](references/startup.md): automatic startup-dialog dismissal, discovery/launch problems, Store activation, background controls and optional MCP. Check `dialog_cleanup` and resolve reported blockers before preview; a GUI's embedded MCP is not headless.

Slice and preview under `FDM-Slicing.md`'s execution and non-disruptive UI preferences, inspecting actual help/schema and effective settings. Before activation, follow [window reuse](references/startup.md#reuse-a-selected-slicer-window); use `--no-open` when a running instance needs a verified background handoff, otherwise `slicer.py slice --select ID ...` opens the result. Do not open the source first.

Use `printer-library` for portable machines/presets, `fusion-print` for CAD printability, `fdm-calibrate` for physical evidence and `slice-compare` for controlled variants.
