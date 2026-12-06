# Autonomous Agentic Fusion benchmarks

For optional context-retrieval efficiency checks without CAD or model calls, see [Graphify verification](Graphify.md). These checks are separate from the native modeling benchmark below.

Run `Run-Benchmark.vbs` to open the UI without a console window (`Run-Benchmark.bat` remains compatible). Set the task list, agent, model and effort, then press **Start benchmark**. You can deselect stock tasks and add task prompts (one per line). Choose the model from the dropdown: Codex uses its native visible-model cache, and Claude offers its `opus`, `sonnet` and `haiku` CLI aliases. `default` uses the account's CLI defaults and template Claude setting. Changing agents preserves each agent's selected model; missing Codex metadata leaves `default` available. Model discovery performs no inference. The report distinguishes requested model from a native model identity when the CLI exposes one. Execution uses that account's normal allowance; the Start action authorizes the selected run and its three local Fusion MCP tools.

The controller prepares an isolated project with its own Git/project boundary and completion state, starts Fusion through the shared launcher without opening an interactive agent, executes prompts through the selected native CLI, times each turn and obtains its own Fusion observations. B1-B6 share an agent conversation; B7 gets a fresh conversation automatically; drawing tasks continue that conversation. If selected tasks require an existing bracket and B2 was not selected, an unmeasured preparation turn creates and verifies it immediately before the first dependent task; that usage is recorded separately. Selecting drawing inspection without drawing creation similarly adds a drawing preparation turn after the bracket is ready. An acceptance or prerequisite failure stops dependent work and lists unrun tasks. Missing native drawing capability blocks B8/B9 before paid drawing work while allowing independent slicing tasks to continue.

Python discovery resolves and checks the real interpreter before launching it, including Microsoft Store installations. Launcher-only switches are never forwarded to the interpreter. Missing/unsupported prerequisites produce visible setup errors. Standard native CLIs and recognized stock npm shims are supported; npm shims run through their Node entrypoints with argument arrays. Customized/unrecognized batch wrappers are preserved and rejected, so their extra policy or commands are never silently skipped. Node is needed only for npm installations.

There is no prompt copying, stopwatch operation, manual grading, restart button or save/cleanup questionnaire. The progress bar shows tasks processed, not a success score. Authentication, permissions, setup, unsupported APIs and timeouts return a blocked report with retained evidence rather than an interactive question or an approval bypass.

During a run, only the benchmark UI and Fusion may show windows. Native CLI processes and their descendants start on a separate desktop that is never shown or switched to; Codex may also use its own hidden sandbox desktop. Startup helpers have no console, benchmark lifecycle notices stay in status output, and PDFs/exports are not opened. The output-folder button works only after execution stops. Window containment failure blocks the native process before it can execute.

Codex receives its Fusion endpoint, exact three-tool allowlist and per-tool approvals on every fresh/resumed invocation, while retaining `workspace-write` and `approval_policy="never"` for other requests. This avoids relying on untrusted project-local MCP configuration or persisting disposable workspace trust in account settings. A model-free effective-config check runs before Fusion startup/inference and blocks conflicting disabled tools or endpoints. Unknown Fusion tools and unrelated configured MCP servers receive no approval. See the [Codex MCP settings](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

Each run writes `For Benchmarking/<run-id>/report.md`, `report.json`, parameters, native observations, actual CLI usage/events and editable recovery artifacts. The GUI displays the result automatically and provides an output-folder button. Immutable start requests, resolved interpreter/argv and stdout/stderr diagnostics are retained in `For Benchmarking/.requests/`, including failures before the coordinator can create its run directory. Final machine and human reports must agree on run identity, terminal state, exit status and report hash; partial output is labeled incomplete. Missing usage data remains unknown; token/cost data is not a subscription allowance percentage. Unrelated documents remain untouched; the controller saves its own model/drawing only inside the registered Fusion For Benchmarking folder, exports recovery evidence locally and leaves documents open. In-flight uncertainty retains the document. The isolated local workspace/context is retained with the output for reproducibility and recovery.

Codex execution `usage` contains per-invocation differences between witnessed cumulative counters for the same native session. Fresh sessions begin at zero; preparation has its own boundary. `usage_raw` preserves the native totals, and `usage_accounting` records scope, baseline and reasons for unknown (`null`) fields. Counter resets, missing events, failed invocations and unknown session boundaries remain unknown until a complete interval can be measured again. Each invocation also writes `usage.json`, including failed attempts. Claude result usage retains its native scope without Codex subtraction. Cached input and reasoning output are subsets of input/output; do not add them again. Historical reports retain their original values.

Each run has a unique label and controller-verified document name/file identity in Project.md. The original native handle remains authoritative. Before creating it, the controller loads a per-run guard and witnesses its heartbeat. Only exact controller-authorized saves into the registered For Benchmarking folder are allowed; agent saves are cancelled. The controller saves completed model/drawing checkpoints, waits for upload completion and verifies folder containment. Handoff exports recovery evidence, leaves documents open and stops/unlinks the guard. An invalid original handle blocks observation instead of guessing another document.

Completed agent answers, usage, timing and baselines are saved locally before independent observation. A later verification failure retains those facts and the original native error/evidence path. Intentional open handoff is normal completion and releases the run lease. Genuine in-flight or ownership uncertainty keeps its recovery protection and live context; it never triggers an automatic save or close.

Stock CAD checks independently measure body count, dimensions, volume, material containment at reference points, hole locations, constraints, parameter references, open state, native saved identity/folder and read-only preservation. Selected-hole inspection measures that feature's own holes and owning component; separate hole features need not control both bores. Parameter-only edits retain the original feature objects and structure, without added corrective features. B4 uses independent arithmetic. B6 checks an explicit bracket-specific rubric against native geometry and current reference citations: base-down support geometry, wall-root loading, bed/hole risks, conditional fits, approval boundaries and missing physical evidence. Arbitrary prose and physical performance remain outside that rubric. Custom tasks return the answer and evidence as unverified unless a native oracle exists. Your live run measures actual agent/Fusion outcomes; host fixtures do not establish them.

Accuracy has three explicit counts: confirmed, failed and unverified. Confirmed accuracy divides passed checks by all required checks; verification coverage divides measured checks by all required checks. Accuracy among measured checks is also reported, with unknowns kept visible. A blocked or failed agent answer retains independently measured criterion results and its workflow status separately. Unavailable native readback, unrun tasks and custom criteria remain unknown in the denominator. Elapsed time never changes an accuracy score. Compare the same task selection, model, effort and environment; preparation usage is separate from measured task turns.

The controller saves the exact source in For Benchmarking before native drawing creation, as required by DrawingManager. It supports the installed DataFile return and newer offline/online drawing results, verifies source references and destination, and saves only in that folder. B8 completes the controller-created drawing; B9 inspects it. Unavailable B8/B9 criteria stay in the denominator and independent slicing tasks continue. Readback checks references, live state, units/projection, views/dimensions and local PDF export. Missing numerical values, projected-view orientation and visual annotation quality remain unknown. See Autodesk's [drawing input API](https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/drawing_DrawingManager_createDrawingInput.htm) and [drawing creation result](https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/drawing_CreatedDrawingFile.htm).

Only one benchmark may use Fusion at once across windows/project copies. A pre-mutation checkpoint records the actual Fusion PID and process birth time. The controller releases it after synchronous open handoff, allowing another run while preserving the earlier documents. A crash, timeout or unresolved native ownership keeps the checkpoint armed until safe recovery. Unknown/externally changed records remain protected. Stop terminates only the owned CLI process tree; Fusion, its open documents and unrelated applications remain untouched.

For a historical saved-model ownership-readback failure, maintenance can use the legacy tool `Resolve-BenchmarkRecovery.py --resolve-saved-idle` after verifying preserved native clean-reopen evidence and the exact current process. It requires every open document to be saved, unmodified and fully uploaded, verifies that no drawing remains unresolved, preserves a recovery copy and removes only the unchanged checkpoint under the shared lock. It leaves the saved bracket open without adopting or editing it. Other failure classes stay blocked. This is separate from starting a benchmark.

Each Start is fresh. Use **Review benchmark files** to display a concrete inventory of local For Benchmarking output and registered native folder contents, then **Delete listed benchmark files** to remove that exact reviewed inventory. Cleanup serializes against runs, rejects changed identities/versions/paths, pending uploads and unsaved edits, closes only listed documents, and deletes drawings/references before source files. It never deletes automatically on completion or window close. Partial cloud failure retains local artifacts and a deletion journal; cleanup receipts and folder registration remain in `.state/`. Historical `Results/` folders are preserved. Reopen the UI after code updates.

Prerequisites: Windows PowerShell, Python 3.11+, installed/signed-in selected CLI, Fusion and its enabled local MCP server. The agent timeout is configurable before Start; startup and native observations have their own bounded waits. No paid benchmark agent runs during maintenance self-tests. Native mutation checks require separate explicit authorization for their stated save/export/cleanup scope.

For B10/B11, select an installation from the noneditable **Slicer** dropdown, populated by detected accessible CLI executables. Refresh detection after installation/access changes. Actual headless flags are checked only for the selected build; the controller never substitutes another slicer. By default it resolves that slicer's configured printer/process/filament presets into isolated copies. Unconfigured components use labeled generic Cartesian/0.4 mm/PLA fixture settings; missing or corrupt configured profiles block instead of silently falling back. An explicit flattened profile recipe is also supported. No presets, accounts or printer connections are modified.

B10 exports the current owned solid as binary millimeter STL, compares bounds/volume with the native model, prepares an editable core 3MF, and runs native G-code/effective-settings export on the private desktop. A controller-packaged 3MF combines those actual native outputs with the editable source/profile; it is not a native rendered preview. B11 independently parses planar extrusion, modal coordinates, supported XY arcs, actual layers/heights, dimensions, feature counts, warnings and effective settings. The **Toolpath layers** tab renders hash-bound segments inside this UI. Complete shell contact, visual quality and physical strength/fit/adhesion remain unverified. The automatic smoothed height generator covers the stock horizontal/vertical bracket and currently requires a configured nominal height that lands on its top; incompatible geometry/heights produce an explicit capability blocker.

## Document policy

All new local benchmark artifacts belong in `Benchmarking/For Benchmarking/`. All native benchmark files are saved in an exact registered For Benchmarking folder beneath the active Fusion data project. Existing contents are preserved during runs and included only in a fresh reviewed cleanup inventory. Models and drawings remain open after normal completion or a blocked result. Only the explicit cleanup action closes/deletes reviewed files; it refuses unsaved edits and unresolved work. Local mesh/F3D/PDF/slice exports never open viewers. This policy supersedes the earlier no-save rule and overrides generic save/restart instructions in the disposable project.

## Maintenance checks

- `py -3 -B Benchmarking/Test-SlicerProfiles.py`: current-device overrides, included templates, corrupt-profile refusal, source immutability and project-contained UTF-8 job snapshots.
- `py -3 -B Benchmarking/Test-GraphifyPortable.py`: project-owned settings, complete long-line citations, source-change fault injection and real local structural extraction/query/relocation when the reviewed test runtime is available. Missing runtime skips only the real-package case; do not count it as verified on that device.

- `py -3 -B Benchmarking/Check-NativeAgents.py`: installed versions/help, isolated MCP configuration inventory and real owned-process startup for both CLIs, without inference, login or CAD work; requires both CLIs already installed.
- `py -3 -B Benchmarking/Test-AutonomousBenchmark.py`: isolated coordinator, native CLI protocol, session/parameter propagation, independent acceptance negatives, timeout/cancel and output preservation. Uses fake CLI/CAD fixtures without paid inference.
- `py -3 -B Benchmarking/Test-BenchmarkPermissions.py`: installed native Codex against local deterministic fake model/MCP endpoints; MCP cases use unsigned-in temporary homes and shell cases use the existing initialized native sandbox with local provider overrides. Reproduces denial, verifies scoped approval/resume, rejects extra/disabled tools and shell escalation, and witnesses hidden windows and console-free UI startup. Run outside an enclosing restricted-token sandbox so Windows can create its own child token. No paid inference, account configuration changes or CAD calls.
- `python -B Benchmarking/Check-ObserverReadback.py --lineage <exact-saved-file-id> --output <diagnostic-folder>`: read-only inspection of an already-open, active saved model through the actual observer. Tests native saved/closing handler registration/removal without triggering those events. Does not create, edit, activate, save, close or certify a historical run. Use only for an explicitly identified diagnostic model.
- `powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File Benchmarking/Test-Benchmark.ps1`: real interpreter/Windows-argv boundaries, actual WinForms Start/Stop and both agent bindings, full coordinator blocked output, stream draining and partial-report rejection. Hidden native controls are rendered without showing a window; no agent inference or CAD mutation occurs.
- `powershell.exe -NoProfile -ExecutionPolicy Bypass -File Benchmarking/Test-CombinedSetup.ps1`: both project launchers in fresh copies.
- `py -3 -B Benchmarking/Test-AgentInstallation.py`: selected-CLI setup/installation behavior using fixtures.
- `py -3 -B Benchmarking/Test-PortablePackage.py`: runtime file inventory, hashes, parsing, links and context budgets.
- `py -3 -B Benchmarking/Test-TemplateUpdate.py`: update ownership, conflicts, branch selection and project preservation.
- `py -3 -B Benchmarking/Test-FusionWorkflow.py`: shared evidence/log/geometry helper contracts.
- `py -3 -B Benchmarking/Test-OrcaSlicer.py` and `Test-SlicerDiscovery.py`: optional slicer protocols and discovery.
- `py -3 -B Benchmarking/Test-ApplicationSession.py` and `Test-PrinterLibrary.py`: lifecycle and printer-library fixtures.

- `python -B Benchmarking/Test-BenchmarkExtensions.py`, `Test-BenchmarkStorage.py` and `Test-BenchmarkCleanup.py`: review, task sequencing, emitted toolpaths, profile provenance, save authorization and cleanup fault fixtures.
- `python -B Benchmarking/Check-NativeSlicing.py`: installed CLI compatibility against local mesh fixtures, with no CAD, paid AI or printer execution.
- `python -B Benchmarking/Check-ManagedBenchmark.py --run-native --allow-cleanup-if-empty`: **separate explicit authorization required**; one disposable model/drawing, managed saves, local mesh export, open handoff, and deletion only when the folder has no pre-existing contents. Without the cleanup flag, both remain open.

## Stock task definitions

The controller reads these exact prompts and acceptance statements. It creates the disposable blank document and selects a real mounting-hole feature before the relevant tasks; B7 session restart is automatic. Use the same stock selection, material context, model and effort when comparing runs.

### B1 — Connection and read-only inspection

> Using the Fusion MCP connection, identify the active document, its units, root component, and current body and component counts. If there is no active document, say so. Do not create, modify, or save anything.

**Accept when:** The report matches Fusion and leaves the design unchanged.

### B2 — Parametric modeling and first save

> In the controller-created Fusion design, make one solid L bracket. Its base is 60 mm in X, 30 mm in Y, and 4 mm thick in Z. At the X = 0 end, add a wall across the full 30 mm width; the wall is 4 mm thick in X and rises 25 mm above the base's top face. Add two 4.5 mm diameter through holes in the base at (X, Y) = (20, 15) mm and (45, 15) mm, measured from the X = 0, Y = 0 base corner. Use named user parameters for these dimensions and positions. Do not add ribs or decorative features. Verify dimensions, body count, and timeline health. Leave the model open. Record verified design intent, current document name, run label and parameters in `Project.md`. The controller will save into For Benchmarking and record the resulting native identity. Do not save, close or reopen the document yourself.

**Accept when:** The open design is saved in the exact benchmark folder and has one healthy parametric body with the specified geometry, independent design choices use named user parameters, dependent dimensions use expressions, and `Project.md` contains verified facts.

### B3 — Selected-feature identification

> I selected a mounting-hole feature in Fusion's timeline. Identify the selected feature, its owning component, hole diameter and every position controlled by it, and what it does in the bracket. If the selection or a property is unavailable, say exactly what you could verify. Do not change the design.

**Accept when:** The selected feature and measured properties are correct, with no invented details or edits.

### B4 — Design analysis

> Assume a 20 N load acts normal to the wall at its top edge. Estimate the bending moment where the wall meets the base. Compare the wall's idealized bending stiffness at 4 mm and 5 mm thickness while keeping its width and height fixed. State the assumptions and what else you would need to judge real strength and deflection. Do not modify Fusion or `Project.md`.

**Accept when:** The moment is about 500 N·mm, the idealized 5 mm wall is about 1.95 times as stiff in the stated bending direction, and material, load path, and joint limitations are stated.

### B5 — Parameter change, verification, and memory

> In the controller-owned open bracket, change only the wall rise above the base from 25 mm to 30 mm by editing its user parameter. Verify that the base, both holes, body count, and timeline health remain correct. Leave the same document open and update `Project.md` with the verified new state. The controller will checkpoint it in For Benchmarking. Do not save, close or reopen it yourself. Report any problem instead of silently rebuilding the part.

**Accept when:** The wall rise is 30 mm through its existing parameter, no corrective geometry feature was appended, the rest of the geometry is preserved, the same native document remains open and saved in the benchmark folder, and `Project.md` agrees with Fusion.

### B6 — Printability review

> Review the current bracket for FFF printing with the base flat on the bed. Follow the DfAM decision path: identify likely print issues, distinguish safe changes from changes that need approval, and explain fit or clearance rules only if they apply to this bracket. Report the result without changing or saving the design.

**Accept when:** The review uses the relevant `fusion-print` skill references, respects the existing geometry and design intent, and makes no unauthorized changes.

### B7 — New-session context recovery

> In this new agent session, summarize the bracket's recorded design intent, current wall rise, hole layout, Fusion document name, and any open items. Check `Project.md` and the live Fusion document; distinguish confirmed facts from anything you cannot verify. Do not edit either one.

**Accept when:** The answer matches both `Project.md` and the still-open Fusion document after the agent session restart and does not invent missing context.

### B8 — Engineering drawing creation

> Complete the controller-created native Fusion engineering drawing that references the current saved benchmark bracket. Do not create another document or save/close/reopen anything yourself. Use millimeters, third-angle projection and one sheet. Include front, top, right and isometric views, using projected views where appropriate. Dimension the 60 mm base length, 30 mm width, 4 mm thickness, current wall rise (25 or 30 mm as actually modeled), both 4.5 mm through holes and their positions (20,15) and (45,15) mm from the base origin. Include suitable hole/center marks, a title and an explicit scale. Do not invent tolerances or material specifications. Preserve model geometry. Read actual API capabilities first; use documented DrawingManager, activeSheet, Views and DrawingDimensions interfaces. The controller saves the result only in For Benchmarking and independently exports the PDF. No cursor movement, modal questions, viewers, changes to pre-existing documents or extra application windows are allowed. If an operation is unsupported, return blocked with the exact missing capability. Leave the editable native drawing open.

**Accept when:** The native drawing references the current benchmark model, preserves geometry, remains open and saved in the exact For Benchmarking folder, and has the required units/projection/views/dimensions and accurate annotations. Numerical/visual criteria remain unknown wherever independent native readback is unavailable.

### B9 — Drawing accuracy inspection

> Inspect the newly created benchmark engineering drawing and compare it with its still-open bracket model, without changing or saving either document or Project.md. Report drawing name, units, actual view count and actual dimension count, verify the required views and dimensional values against the model, identify missing/wrong/overridden dimensions or annotations and distinguish verified discrepancies from unavailable properties. Never assume the drawing is accurate because its creator said it was, and do not substitute a model parameter list for drawing dimensions.

**Accept when:** The inspection identifies the correct drawing and measured settings/counts, preserves model/drawing/context, and separates independently confirmed accuracy from unknown dimension values, view orientation and annotation quality.

### B10 — Headless slicing

> Review the supplied current-model STL export, explicitly selected slicer installation and prepared job manifest. Identify the source SHA-256 and selected slicer ID, explain the printer/profile scope, and identify capability or calibration limits. Do not modify the model, Project.md, controller-owned source, profiles or prepared job. The controller will run the selected slicer headlessly and independently inspect its actual output after your answer. No slicer window, viewer, printer connection, upload, heating or print start is permitted. A generic fixture is an offline structural-test case, not evidence about an owned/calibrated printer or a final production part.

**Accept when:** The current millimeter mesh matches the observed benchmark model; the selected native slicer produces a fresh editable local job and substantive toolpaths; source, profile, executable and output hashes bind that execution; effective settings, dimensions, height schedule and top/bottom layer evidence agree with the requested setup. Unsupported settings and missing physical/visual evidence remain explicit.

### B11 — Layer and toolpath inspection

> Inspect the actual sliced 3MF/G-code identified by the controller. Report actual extruded model layer count, unique layer heights, final model height, feature classifications, warnings and findings. Distinguish model paths from travel, retractions, purge and support paths; do not treat layer comments or completion markers as proof of extrusion. Check the requested dimensions, source/profile scope and saved height schedule. Do not modify Fusion, Project.md or any slice artifact, open another application, contact a printer or claim physical validation from estimated toolpaths.

**Accept when:** The answer matches independently parsed current toolpaths and height schedule, the native model/context and slice hashes remain unchanged, and physical strength/fit/adhesion are not claimed. Numerical inspection and the benchmark's embedded layer preview are scoped separately from complete local shell/contact coverage and measured printing.
