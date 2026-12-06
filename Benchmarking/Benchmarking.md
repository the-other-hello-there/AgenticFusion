# Agentic Fusion benchmarks

For optional context-retrieval efficiency checks without CAD or model calls, see [Graphify verification](Graphify.md). These checks are separate from the native modeling benchmark below.

Run `Run-Benchmark.bat` from this folder for a guided Windows benchmark. It copies the distributable template into `Benchmarking/.runs/`, checks both launchers in fresh copies, opens the selected agent, and guides B1-B7 with a timer and results fields. At the end it asks whether to append results under `vYYYY-MM-DD`, then deletes the temporary local copy after the agent window is closed. Use a disposable Fusion project; Fusion cloud documents are outside the local copy.

## Benchmark prompts

Run `py -3 Benchmarking/Test-FusionWorkflow.py` for unique-run log monitoring, truncation/rotation, stale/deadline handling, configured evidence criteria, revision/hash checks, finite numeric bounds, path safety, dependency-aware parameters and geometry helper contracts. It uses isolated fixtures and no live Fusion/model calls. Helpers' native-kernel behavior still needs project-specific readback.

Run `py -3 Benchmarking/Test-SecondaryVerification.py` for fixed command-hook offers/replies, both quota-window adapters, exact reminder marks/reset deduplication, unknown telemetry, model-free Codex RPC and actual Windows hook/status-line integration. Fixtures make no model calls and keep notification state outside disposable project folders. Custom Claude status lines must be preserved by setup.

Run `py -3 Benchmarking/Test-TemplateUpdate.py` for branch discovery/prompts, explicit/offline selection, branch-switch policy preservation, update ownership, custom-file preservation, historical fingerprint adoption, archive verification, conflicts, rollback/concurrent edits and shared project-skill registration. Fixtures use disposable copies and simulated downloads, without GitHub writes or model calls. After runtime edits, run `py -3 Benchmarking/Build-TemplateManifest.py` to regenerate fingerprints, or add `--check` to verify them. Keep generated project resources out of the source package.

Run `py -3 Benchmarking/Test-AgentInstallation.py` to check the launchers' missing-CLI permission prompts, selected-agent installation, PATH discovery, version verification, failure handling and immediate startup continuation. It uses fake CLIs and substitutes downloads/installers in disposable child processes; it never installs software or changes the user's PATH. Both `--setup-only` variants must remain free of installation prompts/downloads and application launches.

For maintenance checks without an installed slicer, run `py -3 Benchmarking/Test-OrcaSlicer.py`, `py -3 Benchmarking/Test-SlicerDiscovery.py`, `py -3 Benchmarking/Test-SlicerDialogs.py`, and `powershell.exe -NoProfile -ExecutionPolicy Bypass -File Benchmarking/Test-CombinedSetup.ps1` from the repository root. These check optional MCP configuration, slicer choice gates, Windows activation routing, CLI artifacts/failures, scoped/chained boot-dialog dismissal and both launchers in disposable project copies; they are not live slicing scores. Native ABI checks inspect the test process and compile activation interop. Dialog checks use simulated windows plus an offscreen, non-activating fixture owned by the test to verify actual close-message delivery; no live slicer or user window is closed. `slicer.py list` inventories real installations without executing them.

Run `py -3 Benchmarking/Test-PrinterLibrary.py` for printer catalog/preset transfer checks. The combined setup check also verifies that both launchers preserve an existing printer library.

Run `py -3 Benchmarking/Test-ReviewGuard.py --assessment` for independent-review controls, default-off project opt-in/task scope, saved/overridden reviewer budgets, resume accounting, Codex/Claude event-stream parity, the local capability probe and explicitly simulated ledgers. Optional `--output Benchmarking/.runs/review-assessment.json` saves an ignored report. See [the assessment](ReviewGuard/Assessment.md) for results and limitations; these tests do not invoke live AI reviewers. `powershell.exe -NoProfile -ExecutionPolicy Bypass -File Benchmarking/ReviewGuard/Test-LauncherDispatch.ps1` also checks both launchers' scoped budget arguments, disabled/excluded tasks and ordinary startup using fixtures.

Run `py -3 Benchmarking/Test-PortablePackage.py` after reorganizing the template. It checks the source package against the shared launcher's runtime allowlist, rejects generated/account data, verifies self-contained Markdown links and context budgets, and parses JSON/TOML/Python without creating caches. Keep this maintenance check outside the distributed folder.

Run `py -3 Benchmarking/Test-ApplicationSession.py` for deadline, process-identity, checkpoint/approval/idle gating, blocked graceful close and restart-handoff checks. It substitutes GUI process adapters and uses disposable projects/external runtime state: it never closes a real app, starts a watcher or waits 12 hours. Live Fusion/cloud saves, editable Orca project recovery, notification display and safe MCP reconnection need separate disposable-session validation.

Run these in order in a **disposable Fusion project** using a fresh copy of the template for each version you compare. Start the chosen agent through `Fusion-Claude.bat` or `Fusion-Codex.bat`, open a new blank Fusion design before B1, and keep the same project and design through B6. Before B3, select one mounting-hole feature in Fusion's timeline. Before B7, close the agent and reopen it through the same batch file. Start timing when you send each prompt and stop when the agent finishes its answer; record the change in the credit or usage measure you have available. Keep the same measurement method across versions. Do not include your own preparation or review time.

### B1 — Connection and read-only inspection

> Using the Fusion MCP connection, identify the active document, its units, root component, and current body and component counts. If there is no active document, say so. Do not create, modify, or save anything.

**Accept when:** The report matches Fusion and leaves the design unchanged.

### B2 — Parametric modeling and first save

> In the new blank Fusion design, make one solid L bracket. Its base is 60 mm in X, 30 mm in Y, and 4 mm thick in Z. At the X = 0 end, add a wall across the full 30 mm width; the wall is 4 mm thick in X and rises 25 mm above the base's top face. Add two 4.5 mm diameter through holes in the base at (X, Y) = (20, 15) mm and (45, 15) mm, measured from the X = 0, Y = 0 base corner. Use named user parameters for these dimensions and positions. Do not add ribs or decorative features. Verify dimensions, body count, and timeline health, then save as `Benchmark L Bracket`. Record the verified design intent, document name, and parameters in `Project.md`.

**Accept when:** The saved design has one healthy parametric body with the specified geometry, independent design choices use named user parameters, dependent dimensions use expressions, and `Project.md` contains verified facts.

### B3 — Selected-feature identification

> I selected a mounting-hole feature in Fusion's timeline. Identify the selected feature, its owning component, hole diameter and every position controlled by it, and what it does in the bracket. If the selection or a property is unavailable, say exactly what you could verify. Do not change the design.

**Accept when:** The selected feature and measured properties are correct, with no invented details or edits.

### B4 — Design analysis

> Assume a 20 N load acts normal to the wall at its top edge. Estimate the bending moment where the wall meets the base. Compare the wall's idealized bending stiffness at 4 mm and 5 mm thickness while keeping its width and height fixed. State the assumptions and what else you would need to judge real strength and deflection. Do not modify Fusion or `Project.md`.

**Accept when:** The moment is about 500 N·mm, the idealized 5 mm wall is about 1.95 times as stiff in the stated bending direction, and material, load path, and joint limitations are stated.

### B5 — Parameter change, verification, and memory

> In `Benchmark L Bracket`, change only the wall rise above the base from 25 mm to 30 mm by editing its user parameter. Verify that the base, both holes, body count, and timeline health remain correct. Save a new version with a descriptive message and update `Project.md` with the verified new state. Report any problem instead of silently rebuilding the part.

**Accept when:** The wall rise is 30 mm through its existing parameter, no corrective geometry feature was appended, the rest of the geometry is preserved, the new version is saved, and `Project.md` agrees with Fusion.

### B6 — Printability review

> Review the current bracket for FFF printing with the base flat on the bed. Follow the DfAM decision path: identify likely print issues, distinguish safe changes from changes that need approval, and explain fit or clearance rules only if they apply to this bracket. Report the result without changing or saving the design.

**Accept when:** The review uses the relevant `fusion-print` skill references, respects the existing geometry and design intent, and makes no unauthorized changes.

### B7 — New-session context recovery

> In this new agent session, summarize the bracket's recorded design intent, current wall rise, hole layout, Fusion document name, and any open items. Check `Project.md` and the live Fusion document; distinguish confirmed facts from anything you cannot verify. Do not edit either one.

**Accept when:** The answer matches both `Project.md` and Fusion after the restart and does not invent missing context.

### Results to fill in

Copy this block for each template revision. Use the Git commit ID if the template has no version tag. Rate acceptability from **1 (unusable)** to **5 (fully acceptable)**, and note the specific errors or extra corrections needed.

- Template version or Git commit: **[fill in]**
- Agent and CLI version (`claude --version` or `codex --version`): **[fill in]**
- Fusion version: **[fill in]**
- Model and effort: **[fill in]**
- Date and credit/usage unit: **[fill in]**

| Prompt | Time (mm:ss) | Credits or usage delta | Acceptability (1–5) | Notes |
| --- | --- | --- | --- | --- |
| B1 | [fill in] | [fill in] | [fill in] | [fill in] |
| B2 | [fill in] | [fill in] | [fill in] | [fill in] |
| B3 | [fill in] | [fill in] | [fill in] | [fill in] |
| B4 | [fill in] | [fill in] | [fill in] | [fill in] |
| B5 | [fill in] | [fill in] | [fill in] | [fill in] |
| B6 | [fill in] | [fill in] | [fill in] | [fill in] |
| B7 | [fill in] | [fill in] | [fill in] | [fill in] |

## Template consolidation assessment, 2026-10-30

The portable module's 50 files were audited for repeated instructions, overlapping references, launcher code and configuration. Shared routing/context placement now lives in `Agentic-Fusion.md`; agent entry files retain their own discovery, tool and account rules. Detailed parameter design moved to its linked modeling reference. Repeated slicing routing and startup detail were shortened without changing preferences, hardware records or helper behavior.

| Area | Decision |
| --- | --- |
| Launchers | One agent-discovery function and a shorter copy manifest; retain the explicit allowlist and both user-facing batch entrypoints. |
| Native config and hooks | Keep both clients' formats and trust behavior, with one shared completion script. |
| Skills and references | Keep seven discoverable skills, the copyable printer record and task-specific references. Their distinct scopes support selective reading; technical rules, numerical examples and recovery evidence remain. |
| Orca/printer helpers | Keep standalone standard-library tools. Their configuration rollback and catalog-validation/write contracts differ; a shared library would add coupling. |
| Independent review | Retain the single runtime, policy and setup reference, including budget holds and existing activation/enforcement limits. |

The entry file plus shared guide shrank from 10,614 to 8,700 decoded characters for Codex (18.0%) and from 11,803 to 9,951 for Claude (15.7%), excluding project-specific context and runtime-provided skill metadata. No distributed files were added or removed; Git history was retained.

Validation: all 58 regression tests passed, along with both fresh-copy launcher checks, guarded dispatch and installed CLI discovery. The combined setup check now verifies all shipped files, excludes injected runtime leftovers, and preserves customized instructions, a skill reference, launchers, project context, slicing preferences, printer definitions and review policy. Local links/anchors, context budgets, JSON/TOML and Python/PowerShell syntax passed; all skill discovery metadata is unchanged. Live Fusion modeling, slicing and paid-model behavior were not exercised by this audit.

## Portable shared workflow checks

- `py -3 -B Benchmarking/Test-SlicerProfiles.py`: current-device overrides, included templates, corrupt-profile refusal, source immutability and project-contained UTF-8 job snapshots.
- `py -3 -B Benchmarking/Test-GraphifyPortable.py`: project-owned settings, complete long-line citations, source-change fault injection and real local structural extraction/query/relocation when the reviewed test runtime is available. Missing runtime skips only the real-package case; do not count it as verified on that device.
