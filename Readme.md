# Agentic Fusion

A portable Windows folder for Autodesk Fusion's local MCP server with **Claude Code or Codex**. Copy [`AgenticFusionTemplate/`](AgenticFusionTemplate/) for each project; either launcher prepares shared files and starts Fusion and the chosen agent.

**Download this branch's standalone template:** [AgenticFusionTemplate ZIP](https://github.com/the-other-hello-there/AgenticFusion/releases/download/template-downloads/AgenticFusionTemplate-experimental-feature-self-benchmarking.zip?download=1). The ZIP contains only `AgenticFusionTemplate/`; it is refreshed automatically after changes are pushed to this branch.

## Dependencies

| Dependency | Needed for | Setup |
| --- | --- | --- |
| Windows with Command Prompt, Windows PowerShell (`powershell.exe`) and .NET | Launchers, application housekeeping, Windows slicer discovery/activation and the benchmark runner | The scripts use these Windows components directly. |
| Windows Script Host (`wscript.exe`), optional | Console-free benchmark UI entrypoint | Use `Run-Benchmark.vbs`; the PowerShell batch entrypoint remains available when Script Host is disabled. |
| Autodesk Fusion desktop application, signed in, with its local MCP server enabled | CAD inspection, modeling and verification | Install Fusion and enable its MCP server as described below. |
| Claude Code or Codex CLI, with an account for the selected agent | Agent sessions | Install either or both. The corresponding launcher offers its official installer when the selected CLI is missing, then opens the agent for sign-in. |
| Node.js | Existing npm installations of an agent CLI | Unnecessary for native CLI installations. Benchmarking accepts recognized stock npm launchers and preserves custom batch-wrapper policy by stopping before execution. |
| Internet access | Agent installation/sign-in/services and Fusion cloud access | Fusion's local MCP connection uses loopback HTTP; the applications' online services are separate. |
| Python 3.11 or newer, with the Windows `py` launcher for the documented commands | Autonomous benchmarking; optional template updates, slicing/printer-library helpers and Python maintenance checks | Ensure `py -3` selects a supported interpreter. The shipped Python helpers use only the standard library. |
| An installed OrcaSlicer variant or Bambu Studio, plus verified printer/nozzle/material profiles | Optional FDM slicing and UI preview | Select from discovered installations. Headless slicing depends on the chosen build's CLI capabilities. |
| A slicer build exposing a compatible MCP server | Optional OrcaMCP tools | Required only for that integration path; ordinary discovery and CLI slicing use the installed slicer's own capabilities. |
| `graphifyy==0.9.126`, Python 3.11.5–3.14 | Optional Graphify context discovery | Install only when requested, preferably in `Project/.graphify/venv`. Do not run `graphify install`; the template supplies one shared skill. Local structural extraction needs no model/API key; semantic extraction requires an explicitly approved backend. |

Git is needed to clone or maintain this repository, rather than to run a copied project. The template has no `pip` or `npm` package installation step; it can also use agent CLIs already installed through npm. Python and a slicer are optional for ordinary Fusion startup.

Project-authored mesh/photo analyses may optionally use NumPy, SciPy, OpenCV, Shapely or plotting tools. They are needed only for the chosen analysis method; the shipped helpers use the Python standard library.

## Install Fusion and an agent

1. Install the [Fusion desktop application](https://help.autodesk.com/view/fusion360/ENU/?caas=caas%2Fsfdcarticles%2Fsfdcarticles%2FHow-to-download-Fusion-360.html) and sign in. The local MCP server runs in the desktop application.
2. Choose `Fusion-Claude.bat` or `Fusion-Codex.bat`. If its selected CLI is missing, the launcher asks permission to download and run that agent's official Windows installer for your user account. Only `y` or `yes` permits installation; Enter or No stops startup before Fusion opens. After installation it refreshes PATH, checks `--version`, and continues the same launch. An existing installation of the other agent does not change this choice. You can also install manually:
   - **Claude Code:** use Anthropic's [Windows setup guide](https://code.claude.com/docs/en/setup). In PowerShell: `irm https://claude.ai/install.ps1 | iex`. Open a new terminal and check `claude --version`.
   - **Codex CLI:** use OpenAI's [Windows deployment guide](https://learn.chatgpt.com/docs/enterprise/windows-deployment). In PowerShell: `irm https://chatgpt.com/codex/install.ps1 | iex`. Open a new terminal and check `codex --version`.
3. Sign in when the chosen agent first opens. Its credentials stay in its normal user profile, outside the project template.

The launchers reuse existing native or npm installations and honor `CODEX_INSTALL_DIR` when configured for Codex. A failed download, installation or version check stops startup before Fusion opens and points to the selected agent's manual setup guide.

Before opening the agent, each launcher checks for template updates on the project's recorded branch and for a newer release of its own agent CLI (Claude Code or Codex). The checks are read-only and only ask: `[y/N]` defaults to No, unavailable input declines and nothing is updated without an explicit `y`. An accepted template update uses the normal updater (local edits held, backups kept); an accepted CLI update uses `claude update`, npm for npm installs, or the official Codex installer. Missing Python, network failures and held updates only warn; `--setup-only` and benchmark Fusion-only starts skip both checks.

## Enable Fusion MCP

In Fusion, open **Preferences > General > API** and enable **Fusion MCP Server (runs locally on this device)**. Note the port; its default is **27182**. Open the design you want to inspect or edit. See [Autodesk's connection instructions](https://help.autodesk.com/view/fusion360/ENU/?guid=ADSKMCP_FusionDesktopMcp_connecting_to_the_fusion_mcp_server_html).

Both project configurations target `http://127.0.0.1:27182/mcp`: Claude uses `.mcp.json`, and Codex uses `.codex/config.toml`. If Fusion displays another port, change `$McpPort` near the top of `Fusion-Claude.bat` in your project copy. This shared launcher then updates **both** project MCP entries when either batch file runs. Changing only a JSON or TOML URL will be undone by the next launcher run.

## Start a project

1. Copy the **inner** [`AgenticFusionTemplate/`](AgenticFusionTemplate/) folder anywhere and rename the copy for your project. Keep its supplied files, `.agents/`, and `.codex/` together; leave the repository `.git/` behind.
2. Run `Fusion-Claude.bat` or `Fusion-Codex.bat`. Either launcher creates missing `Project.md`, prepares both agents' MCP configurations, starts Fusion if needed, waits up to 120 seconds for its server, and opens the selected agent. Codex may ask you to trust the project before loading its MCP configuration.
3. In `Project.md`, keep the `Current state` section concise and record verified design intent, interfaces, parameters, document names, decisions, and open items. The two agent entry files direct their agents to read that section and the short shared Fusion guide.

Claude loads `.agents/` through `--plugin-dir`; Codex discovers the same physical skill files in `.agents/skills/`. Use the Claude launcher to load its plugin. Both agents load detailed references only when needed; `CLAUDE.md` does not auto-import all of `Project.md`.

Both agents play a short Windows tone when their main agent finishes a response. Claude's plugin and Codex's project hook call the same `.agents/scripts/task-complete.ps1`; no instruction text or model call is involved. Codex requires project trust and a one-time review of the hook through `/hooks` before it runs. Start either agent through its launcher from the project folder.

Drag an existing project folder onto either template launcher to copy missing files, including both launchers, without replacing context. In a copied folder, run `./Fusion-Claude.bat --setup-only` or `./Fusion-Codex.bat --setup-only` to prepare files without opening Fusion or an agent, prompting for installation or downloading software; both use the same setup routine.

Setup preserves existing launchers and instruction files and copies missing skills only; use the updater below to refresh existing template resources. Keep `CLAUDE.md` limited to startup and routing instructions: full-file imports such as `@Project.md` and `@Agentic-Fusion.md` can exceed the instruction budget. Keep current facts in `Project.md` and index deeper context/history under `Project/Context/`; preserve existing history folders and their links.

The launcher warns above the 40,000-character `Project.md` target. For Claude, it detects legacy full-file imports and stops before their combined text exceeds the observed 150,000-character instruction limit. It never rewrites existing context.

### Project-specific skills and context

Either agent may create useful project-specific skills and context as work requires. Keep their authored content under `Project/`: canonical skill folders in `Project/skills/project-<name>/`, notes/evidence in `Project/Context/`, and deeper history in `Project/Context/History/`. Root `Project.md` stays the current-state record and navigation index, with links to those resources. Existing CAD/export folders and project-added files/skills remain in place.

The launchers initialize the project-resource index and sync small discovery entries in `.agents/skills/`, so Codex and Claude's existing `agentic-fusion` plugin can discover the same canonical project procedures. The generated entries mirror frontmatter and link to `Project/skills/`; they do not copy the procedure. Python, symlink privileges and global agent configuration changes are unnecessary for registration. Existing or manually edited entries are preserved on name collisions.

Use the shared `project-resources` skill, or run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .agents/scripts/project-resources.ps1 -Action NewSkill -Name interface-checks -Description 'Verify this design-specific interface and its measured fit.'
# Complete the procedure in Project/skills/project-interface-checks/SKILL.md, then:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .agents/scripts/project-resources.ps1 -Action Sync
```

Read relevant project procedures through `Project.md` and keep their relative scripts/references based on the canonical skill folder. Restart the agent if its skill catalog has not refreshed. New context files should also be linked from `Project.md`; `Sync` adds missing links for `Project/Context/` files.

### Optional context discovery with Graphify

Both agents share the optional [Graphify skill](AgenticFusionTemplate/.agents/skills/graphify/SKILL.md). Known files, mandatory rules, current state and applicable skills are read directly. Graph queries help discover relationships across unfamiliar requirements, decisions and history; original sources remain authoritative and Fusion MCP supplies live CAD state. Missing, stale or incomplete graphs fall back to the existing project index and text search.

From a copied project, run `python .agents/skills/graphify/scripts/graph_context.py init`, review `scope`, then follow the skill's [maintenance procedure](AgenticFusionTemplate/.agents/skills/graphify/references/maintenance.md). Default `refresh` extracts local code/document structure and cited text passages without model calls. It does not infer semantic decisions or certify engineering requirements. A semantic refresh requires explicit inference approval and a named backend/model, and may consume separately billed API allowance or local compute. Query with `query "your context question" --budget 1200`, or use a project-defined named query. Outputs are bounded; neither launcher installs, extracts, watches or queries automatically.

Scope configuration stays project-owned in `Project/Graphify.json`; runtime selection, bounded retrieval and named questions live in `Project/Graphify.settings.json`. Derived snapshots, graphs and persistent caches stay in ignored `Project/.graphify/`, separate from canonical context and updater ownership. Recreate environments and refresh location-dependent state after moving to another device/folder. The helper checks source coverage/freshness before queries. Human-readable links, canonical skill registration, historical evidence and project exceptions are retained. See [verification and benchmarking](Benchmarking/Graphify.md) for checks and a repeatable comparison; no LLM token savings are assumed.

### Update an existing project

From the copied project folder, run `.\updater.bat --check` to preview or `.\updater.bat --project-dir .` to apply. The updater lists [this repository's available branches](https://github.com/the-other-hello-there/AgenticFusion/branches) and prompts for a number or branch name. Enter accepts the suggested branch: the last successful selection, the installed template's published branch, or main for older copies. Choose the matching experimental branch to retain its features. Agents and scripts can pass the user's choice explicitly with `--branch`; `--list-branches` returns the available names as JSON. A missing/deleted branch or unavailable input never silently switches to another branch.

The selected branch is pinned to one commit and the downloaded template is verified against its fingerprint manifest. The updater requires Python 3.11+ and PowerShell, without Git or additional packages. Interactive launches run a read-only `--check` against the project's recorded branch and ask before applying; setup-only runs never check, and no update restarts applications.

To upgrade a project that lacks `updater.bat` or still uses `Update-Template.bat`, download and extract the [main-branch ZIP](https://github.com/the-other-hello-there/AgenticFusion/archive/refs/heads/main.zip), open its inner `AgenticFusionTemplate/` folder, and run the updater there with the existing project's path. An offline source is also supported:

```powershell
.\updater.bat --project-dir 'C:\Designs\Existing project' --check
.\updater.bat --project-dir 'C:\Designs\Existing project'
.\updater.bat --branch 'experimental-feature/secondary-agent-verification' --check
.\updater.bat --branch 'experimental-feature/secondary-agent-verification'
.\updater.bat --list-branches
.\updater.bat --project-dir 'C:\Designs\Existing project' --source 'C:\Downloads\AgenticFusion-main\AgenticFusionTemplate'
```

The updater implementation, manifest and guide live in `.updater/`, beside the root `updater.bat`. Updater state, incoming candidates and recovery files stay in that folder. The fresh updater reads older ownership metadata and preserves old recovery history; see the [layout migration instructions](AgenticFusionTemplate/.updater/README.md#upgrade-the-former-updater-layout).

`Project.md`, project skills/context, CAD/exports and unknown added files stay outside upstream ownership. Existing printer definitions, slicing preferences, independent-review policy and MCP/agent settings are preserved, including across branch changes. The selected branch is remembered only after a successful update; preview, cancellation and failed updates do not change it. `--source` uses an offline template without prompting or network access and cannot be combined with `--branch`. Template resources update only when they match a recorded or known historical stock fingerprint. A locally edited template file or unknown path collision holds the entire update and stages incoming candidates under `.updater/incoming/`; it never silently overwrites those edits. Arbitrary code/instruction conflicts need a deliberate merge.

Verified updates retain recovery copies and a journal under `.updater/backups/`. Write failures trigger rollback; concurrent user edits are retained and reported. `--check` does not change the project. Apply updates at a saved checkpoint and restart agent sessions afterward to reload their instructions and skills. See the [updater guide](AgenticFusionTemplate/.updater/README.md) for ownership, recovery and discovery details.

### Optional Graphify discovery

The shared [Graphify skill](AgenticFusionTemplate/.agents/skills/graphify/SKILL.md) provides optional cross-file discovery. Use an existing fresh index when it helps; direct source reads and `Project.md` remain authoritative. Structural extraction and queries need no model calls. Semantic extraction and runtime installation require their existing explicit authorization; ordinary startup does not build an index or install Graphify globally.

New project settings use query depth **1**, budget **3000** and maximum output **12000 characters**. Existing `Project/Graphify.settings.json` files remain project-owned: opt in by editing them and refreshing the graph, since a settings change marks it stale. Per-query `--depth`, `--budget` and `--max-chars` overrides remain available within depth 1–3, budget 200–4000 and output 500–12000 characters. Use `--depth 2` for a broader search. Every full cleanup ends with an automatic structural refresh and freshness check for projects that already use Graphify; it never starts paid extraction or installation. See [maintenance and settings](AgenticFusionTemplate/.agents/skills/graphify/references/maintenance.md) for initialization, freshness and refresh commands.

### Optional slicer discovery and startup

The shared `orca-slice` skill discovers installed OrcaSlicer variants, including Snapmaker Orca and Windows Store packages, plus Bambu Studio. On each new slicing request, the agent asks which discovered app to use, prepares/slices headlessly when that build supports CLI, then reviews the completed result in that same app's required layer/toolpath preview. Reuse a verified project window when one is already open. A slicer explicitly named in the request counts as the choice. No special MCP build is required. The helpers use Python 3.11+ and Windows PowerShell; ordinary Fusion startup remains independent of Python and any slicer.

From a project copy, ask either agent to slice a model, or inventory installations yourself:

```powershell
py -3 .agents/skills/orca-slice/scripts/slicer.py list
# Interactive terminal: choose a slicer, slice a verified prepared project headlessly,
# then open the sliced result for UI preview. The output path must be new.
# For an existing window, use --no-open until a safe background handoff is verified.
py -3 .agents/skills/orca-slice/scripts/slicer.py slice --input 'Print Jobs\prepared.3mf' --embedded-profiles --plate 1 --output 'Print Jobs\job-sliced.3mf'
```

Discovery reads installation folders, PATH, registry, shortcuts and current-user Store/package registrations without launching slicers. For an unregistered portable installation, add `--executable 'D:\Tools\Orca\orca-slicer.exe'`, or set `ORCA_SLICER_PATH` on this machine. In agent shells, the agent runs `list`, asks you, then passes the chosen ID using `--select`. Store apps use their application identity and file activation rather than a guessed WindowsApps path or default file association.

Slicing prefers the selected build's verified CLI until preview. The core CLI helper records logs/hashes and verifies exported toolpaths before requesting activation. Check [window reuse](AgenticFusionTemplate/.agents/skills/orca-slice/references/startup.md#reuse-a-selected-slicer-window) first: activation alone does not guarantee reuse or preservation of an unsaved job. Use `--no-open` for intermediate comparisons or when a running instance needs a verified background handoff; final UI preview remains required. If usable CLI or indispensable setup is unavailable headlessly, explain that limitation before using the UI earlier. An embedded MCP server still runs inside a GUI app. Discovery identifies applications; advertised capabilities determine which steps can be automated. See [startup](AgenticFusionTemplate/.agents/skills/orca-slice/references/startup.md) and [workflow](AgenticFusionTemplate/.agents/skills/orca-slice/references/workflow.md) for commands and optional OrcaMCP configuration. No software installation or printer operation is performed by these helpers.

Keep slicing rules and preferences in [`FDM-Slicing.md`](AgenticFusionTemplate/FDM-Slicing.md), read only for FDM work. Keep verified geometry, selected job profiles, export provenance, and slice results in `Project.md`. Setup copies missing files and preserves a project's existing slicing preferences.

All authored settings and choices stay in the project folder, shared by both agents. Inspect the selected device's installation and custom profiles read-only, reconcile them with project intent, and resolve the current job through the [profile procedure](AgenticFusionTemplate/.agents/skills/orca-slice/references/profiles.md). Its helper resolves inheritance and included initialization fragments without changing native defaults. Historical snapshots are optional provenance/baselines and never become active automatically. Native multi-plate delivery and independent output checks follow [test jobs](AgenticFusionTemplate/.agents/skills/orca-slice/references/test-jobs.md); actual build support and printer geometry determine the route.

Before revising settings, [audit inherited defaults and scoped overrides](AgenticFusionTemplate/.agents/skills/orca-slice/references/settings.md#audit-inherited-defaults-and-tuned-overrides). Preserve deliberate tuning, including values equal to stock defaults, apply justified changes at the narrowest supported scope and read effective values back from the actual project/slice. A cached changed-settings list is not the audit authority.

For multiple parts/materials, [plate planning](AgenticFusionTemplate/.agents/skills/orca-slice/references/plate-planning.md) groups compatible multimaterial objects to share purging, admits only compatible fillers finishing before the first filament change, and uses similar-part cooling groups when needed. Preserve per-part settings and current-printer collision envelopes. Verify actual swaps, object order and cooling over the full height range. [Print-in-place checks](AgenticFusionTemplate/.agents/skills/fusion-print/references/print-in-place.md) inspect every relevant joint ceiling, exclude support intrusion and measure deposited envelopes using actual extrusion widths; positive CAD clearance alone does not establish printed freedom.

For expensive CAD work, [targeted builds](AgenticFusionTemplate/.agents/skills/fusion-model/references/incremental-work.md) select affected probes/checks and compare refactor fingerprints. [Modular CAD](AgenticFusionTemplate/.agents/skills/fusion-model/references/modular-design.md), constrained cosmetic fitting, [functional coupons](AgenticFusionTemplate/.agents/skills/fusion-print/references/test-coupons.md) and [mesh fidelity](AgenticFusionTemplate/.agents/skills/fusion-print/references/mesh-quality.md) load only when relevant. Application status supplies quiet resource-pressure suggestions; optional project-local thresholds preserve the existing maintenance deadline and restart approvals.

The [slicing workflow, hierarchy and flowchart](AgenticFusionTemplate/.agents/skills/orca-slice/references/workflow.md) separates policy, job coordination, native settings, adaptive/smoothed layer height, support-interface materials, calibration and comparisons. Detailed procedures load on demand. Rules include directly stacked infill by toolpath geometry (gyroid does not qualify), user-declared-final gating for high infill and specific approval before a second support-interface material is applied. With alternate extra walls, use reduced vertical shell thickness (Orca Moderate or the selected build's equivalent), verify the effective setting and preserve the minimum solid-shell coverage. Researched sources and build-specific incompatibilities are linked from the relevant procedures.

UI preview permits background window control only while normal computer operation continues uninterrupted: no cursor movement, focus takeover, global typing/clicks or clipboard replacement. File activation can bring a slicer to the foreground. When compliant access is unavailable, retain the headless result and report the exact pending visual check rather than take over the desktop.

Opening a slicer automatically runs a bounded background cleanup of recognized startup dialogs, including update notices, optional login, welcome/setup and tips. It handles chained dialogs without cursor or keyboard input, preserves existing windows and reports dialogs it cannot safely close. Required consent, unsaved-work/recovery and error prompts remain for a verified decision. The returned `dialog_cleanup` status is separate from import and preview verification; custom or localized dialogs may require the selected build's background controls.

### Application housekeeping and resumable sessions

Both agents use one [application-session procedure](AgenticFusionTemplate/.agents/skills/application-session/SKILL.md) and one Windows helper. Close unused task documents/windows after checking ownership and saved state. At verified milestones and before exposed usage limits run low, save the actual Fusion document/Orca editable project and record ordered pending tasks plus a restart checkpoint in `Project.md`. Either agent can resume from that record; agent-specific memory is not required.

The Fusion launcher and ordinary slicer opening path register actual GUI PIDs/start times and start a hidden per-project deadline watcher. Runtime state stays in `%LOCALAPPDATA%\AgenticFusion\Sessions`, outside the migration package. Reattachment does not reset an application's clock. Prepare maintenance at 11.5 hours; at 12 hours stop new application work, save/verify and perform full cleanup while retaining live tasks, then ask whether the named apps can safely restart. After approval the helper requests a graceful close, relaunches the recorded application and requires PID/MCP/document/job verification before continuing. AI-agent processes and unrelated user software are excluded. `--setup-only` starts no watcher.

The [detailed lifecycle guide](AgenticFusionTemplate/.agents/skills/application-session/references/lifecycle.md) distinguishes exported files, verified saves, cleanup and restart readiness. The watcher can queue maintenance and show a non-modal notice while the agent is idle, but it cannot invent semantic saves/task summaries when the agent is unavailable or quota-exhausted. Pending approval, an active operation or an unverifiable save may exceed the 12-hour deadline; no application is force-killed. Account telemetry is used when exposed by the client; missing telemetry remains unknown and milestone checkpoints provide the fallback. This is a cooperative maintenance deadline, not a guaranteed unattended hard cutoff.

When pressure or repeated slowdowns warrant it, record settled startup memory, comparable workload peaks, available RAM and stage timings in project context. Calibrate warning thresholds from current-device evidence; forecasts remain estimates. The helper does not learn thresholds or restart automatically, and a workload that still cannot fit after a fresh start needs a revised plan rather than repeated restarts.

### Portable printers and slicing skills

The shared `printer-library` skill maintains [`Printers.json`](AgenticFusionTemplate/Printers.json): printer identity, known hardware limits, evidence, and optional embedded Orca machine/filament/process presets. JSON keeps these definitions easy to copy and paste while preserving native profile types and inheritance. The template starts with an empty library; use the skill to record actual printers from user-stated or verified information.

Copy the whole catalog to a new project, paste selected records into its `printers` array, or use the helper to merge them without silently replacing existing definitions:

```powershell
py -3 .agents/skills/printer-library/scripts/printer_library.py validate
py -3 .agents/skills/printer-library/scripts/printer_library.py export --id my-printer --output shared-printers.json
py -3 .agents/skills/printer-library/scripts/printer_library.py import --source shared-printers.json
```

`export-presets` also writes embedded presets as individual native JSON files. This catalog is agent context, not a slicer-native installer; review/import native presets through the slicer and verify declared system parents, firmware, nozzle and bed geometry. See the [format and migration reference](AgenticFusionTemplate/.agents/skills/printer-library/references/format.md) for the record template and full commands.

Use `fdm-calibrate` to plan and interpret measured printer/material calibration, and `slice-compare` to compare estimated time/material/quality tradeoffs while restoring the accepted baseline. Calibration evidence and job outcomes stay in `Project.md` or its indexed notes; reusable user preferences stay in `FDM-Slicing.md`. Both agents discover the same physical skill files.

### Check the connection

Inside the chosen agent, check `/mcp` for the `fusion` server. From a terminal in the project folder, `claude mcp list` or `codex mcp list` can also inspect configured servers. A safe first prompt is: “List the active Fusion document and its components without changing the design.” See the [Claude MCP guide](https://code.claude.com/docs/en/mcp) and [Codex MCP guide](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

If the server is disconnected, check that Fusion is running, its MCP option is enabled, a design is open, and the Fusion port matches `$McpPort`. If Fusion cannot be found automatically, start it yourself or set `$FusionPath` in `Fusion-Claude.bat` to its launcher path. If an agent executable is missing, reopen the terminal and check its version command. Codex project MCP settings load only after the project is trusted; if the server is absent from `codex mcp list`, check trust and restart Codex from the project folder.

### Fusion verification and reusable helpers

Both agents load task-specific Fusion procedures through the same skill entrypoints. The shared [verification guide](AgenticFusionTemplate/.agents/skills/fusion-model/references/verification.md) provides bounded long-run monitoring, explicit pass/fail/unknown results, saved-revision evidence and an optional project-defined completion gate. The gate checks the complete configured criterion registry, metric bounds and artifact hashes; it does not independently establish the truth of measurements or replace physical tests. Plans and state belong under `Project/Context/`, indexed by `Project.md`; no project gate or additional approval settings are enabled by default.

For reported faults and rejected CAD, slice or lifecycle results, the shared [corrective-work loop](AgenticFusionTemplate/.agents/skills/fusion-repair/references/corrective-work.md) requires observed evidence, a causal hypothesis, a predicted correction and a check that could disprove it. Measure the actual outcome and affected requirements; failure returns to causal planning. Keep a project-linked failure ledger with expected/actual results, separate rejected-plan and execution counts, and project-defined escalation limits. Renaming a goal or acknowledging a problem does not clear its failures or establish a repair.

The [helper library](AgenticFusionTemplate/.agents/skills/fusion-model/scripts/fusion_helpers.py) accepts explicit inputs for parameter batches, dependency-aware deletion, checked temporary overlaps, exact section bounds and bounded sampled surface distances. Script exceptions do not guarantee CAD rollback: inspect actual document state before recovery or retry. The [reference-comparison procedure](AgenticFusionTemplate/.agents/skills/fusion-model/references/reference-comparison.md) loads only for photo/CAD matching, insertion/shell defects or reproducible views. Checkpoints record the commands, appearances, visibility and layout needed to reproduce the verified visible state after restart.

## Project files

| File | Role |
| --- | --- |
| `Fusion-Claude.bat`, `Fusion-Codex.bat` | Shared first-run setup and Fusion startup; launch the chosen agent. |
| `updater.bat`, `.updater/` | Update entrypoint; updater engine, manifest, guide and generated recovery/state files. |
| `Agentic-Fusion.md` | Short, always-read shared design priorities, routing, memory placement, and size rules. |
| `DfAM.md` | Optional protocol for a requested broad DfAM assessment; technical methods stay in the shared printing skill. |
| `FDM-Slicing.md` | Shared FDM slicing rules and user-stated preferences, loaded on demand. |
| `Printers.json` | Copyable printer definitions, evidence, and embedded native presets; initially empty. |
| `CLAUDE.md`, `AGENTS.md` | Small agent-specific startup and tool instructions. |
| `.mcp.json`, `settings.json` | Claude Code project MCP and agent settings. |
| `.codex/config.toml` | Codex project MCP connection. |
| `.agents/skills/fusion-model/` | Shared modeling procedures, on-demand evidence/reference comparisons and the explicit-input helper library. |
| `.agents/scripts/watch_fusion.py`, `.agents/scripts/evidence_gate.py` | Bounded run-log monitoring and optional project-configured evidence validation. |
| `.agents/skills/project-resources/` | Project skill/context creation, native discovery registration and conflict-safe template updates. |
| `.agents/skills/fusion-print/` | Shared printability, orientation, scan and improvement procedures, including print-in-place ceilings, support and extrusion clearances. |
| `.agents/skills/fusion-repair/` | Shared causal repair loop, durable failure ledger and references loaded by failure type. |
| `.agents/skills/orca-slice/` | Slicer discovery/choice, settings audits, plate/cooling planning, window reuse, CLI slicing and optional OrcaMCP startup. |
| `.agents/skills/graphify/` | Optional shared context discovery, bounded query overrides and project-owned graph settings. |
| `.agents/skills/printer-library/` | Printer definition, validation, selective export/import, and native preset export. |
| `.agents/skills/fdm-calibrate/`, `.agents/skills/slice-compare/` | Measured calibration and controlled slicing comparison guidance. |
| `.agents/.claude-plugin/plugin.json` | Lets the Claude launcher load those same skill files as a local plugin. Codex discovers them in `.agents/skills/`. |
| `.agents/scripts/task-complete.ps1`, `.agents/hooks/hooks.json`, `.codex/hooks.json` | One completion tone with agent-specific Stop hook declarations. |
| `Project.md` | Created on first run for this design's verified context and decisions. |
| `Project/` | Created in design copies for canonical project skills/context, indexed by root `Project.md`. |

Fusion designs remain in Fusion's documents. Do not put agent credentials or generated agent runtime folders into a project copy.

## Benchmarking

This branch contains experimental autonomous benchmarking. Host fixtures exercise its coordinator, usage accounting, slicing and recovery paths; complete native saved-model/drawing/cloud-cleanup workflows still require current live verification. Keep failed or unavailable results visible; these checks do not certify CAD accuracy or physical print performance.

Run [Run-Benchmark.vbs](Benchmarking/Run-Benchmark.vbs), choose tasks, agent, model and effort, then press Start. The autonomous coordinator creates the disposable project, runs and times the selected tasks (including engineering drawing creation/inspection), starts a fresh agent session for the context-recovery task, checks native Fusion evidence and displays a progress bar and final report. No manual prompt submission, timing, grading or save confirmations are needed. Start uses the selected CLI account's allowance and authorizes the benchmark's three local Fusion MCP tools. Only the benchmark UI and Fusion show windows; agent processes and helpers remain hidden. The batch entrypoint remains compatible.

Benchmark models/drawings are saved only in the registered Fusion **For Benchmarking** folder and remain open after runs. The controller creates drawings from the saved source. **Review benchmark files** and **Delete listed benchmark files** provide explicit, inventory-bound cleanup of the native folder and local output; changed files, unsaved edits or in-flight work block deletion. Intentional open handoff releases the run lock.

Confirmed accuracy, failed checks and verification coverage are reported separately from speed. Unrun/unknown criteria stay visible, so missing work cannot improve the headline accuracy. Drawing API gaps remain unverified rather than accepting an agent's claims. The controller prepares missing model/drawing prerequisites automatically and records their usage separately.

Select the slicer from a dropdown of detected accessible installations. Slicing uses isolated copies of configured presets, with labeled generic fallbacks only for unconfigured components. B10 runs headlessly; B11 inspects actual extrusion/layers, displayed in the embedded toolpath tab. No slicer window or printer operation is opened.

Reports, raw events, actual usage and recovery artifacts remain under `Benchmarking/For Benchmarking/`; historical `Results/` are preserved; launch diagnostics are in its `.requests/` folder. Each run has an independent project/completion boundary. Python discovery supports direct and Windows Store interpreters. Native CLIs and recognized stock npm shims are supported; custom batch wrappers stop before execution so their policy is preserved. Concurrent runs and unresolved in-flight Fusion work are guarded by an external recovery interlock. Missing telemetry and unverified free-text/custom criteria are labeled explicitly. A blocker produces output and retained context. See the [benchmark guide](Benchmarking/Benchmarking.md) for prerequisites, task definitions, native acceptance checks and test limits.

## Maintenance

The inner folder is the runtime migration package. Its shared launcher owns the explicit file allowlist; `py -3 Benchmarking/Test-PortablePackage.py` checks that the package contains exactly those files, has no generated/account data, and keeps its links self-contained. Maintenance tests, research/assessment notes, scratch copies and backups belong outside the inner folder. On-demand skill instructions, reference procedures and record templates are runtime resources and remain included.

For an existing agent that needs the slicing instructions, relay:

```text
Apply and persist the following slicing instructions in this project. Keep one shared policy for Codex and Claude, a short coordinating skill, and on-demand procedures for settings, adaptive layer height and multimaterial interfaces. Include a decision flowchart; reuse existing printer-library, CAD printability, calibration and slice-comparison skills. Preserve verified design context and project-specific preferences.

WORKFLOW
- On each new slicing request, discover installed slicers, including ordinary OrcaSlicer, Snapmaker Orca and Windows Store installations, and ask which to use. Ask even with one result unless I already named an unambiguous installed slicer. Keep that choice through job follow-ups. Never silently substitute another slicer or require a special MCP build.
- Prepare and slice headlessly through the chosen build's verified CLI when supported, then automatically open the completed slice in that same app for required layer/toolpath UI preview. Keep intermediate comparisons headless. Explain any indispensable earlier UI setup or unavailable capability; never claim an ignored setting or uninspected preview succeeded.
- Automatically dismiss recognized optional startup dialogs through background controls, handle chained notices and verify closure. Preserve existing windows, unsaved-work/recovery, consent and error prompts; report required/unsupported dialogs rather than accepting default actions.
- Slicer-window control is allowed only without interrupting normal computer use. Do not move my cursor, steal focus, send global keystrokes/clicks, overwrite my clipboard or block my input. Use APIs or non-disruptive background controls. If compliant access is unavailable, retain the artifacts and report the exact pending preview/setup action.

SLICING RULES
Depart from these defaults only for a specific conflict with verified design intent, and record the rule and reason. Software limitations must be reported rather than silently treated as exceptions. High infill still requires my explicit final-version designation, and a second support-interface material requires specific approval before application.

1. Use concentric exposed top and bottom surfaces for my radial-compression objective, unless design intent conflicts; do not claim a universal strength advantage.
2. Use a linear solid pattern on the layer immediately above each exposed bottom surface and immediately below each top surface. Keep exposed surfaces concentric; inspect local shells on stepped features too.
3. Keep sparse infill between 10% and 70%. Use low for fit tests, medium for reasonably structural tests, and high only when I explicitly designate the version final. Working bands are low 10-20%, medium greater than 20% through 40%, and high greater than 40% through 70%; these are implementation conventions, not measured strength ratings.
4. Prefer simple infill: lines stack directly above other lines at the same XY positions across layers, rather than forming laterally shifting ramps/overhangs. Verify actual toolpaths. Grid or aligned rectilinear can qualify; gyroid does not. Ordinary alternating rectilinear is not automatically equivalent. Use another pattern only when design intent justifies it, such as a need for more multidirectional infill behavior; the whole printed part remains anisotropic.
5. Reserve one nominal wall for intentional flexibility, normally TPU. Otherwise use at least two walls, Alternate extra wall and Embedding wall into infill where supported. Treat those last two as distinct features and report missing capabilities. With Alternate extra wall, use reduced vertical shell thickness (Orca Moderate or the verified equivalent), read back the effective value and retain minimum solid-shell coverage.
6. For geometry thinner than twice the nozzle diameter, enable Detect thin walls with Classic. With Arachne, use its thin-feature mechanism because the separate checkbox may be disabled. Verify the feature survives.
7. Allow infill combination only for verified directly stacked patterns; check combined extrusion height and peak flow against actual nozzle/material limits.
8. Enable independent support layer height when using supports. Verify effective behavior; report conflicts with towers or support styles in the selected build.
9. Prefer tree supports for small/local features and normal supports for large overhang areas. Verify contact, removal and critical surfaces.
10. Use Arachne when geometry narrower than the configured line width is critical to design intent; otherwise use Classic. Check feature filtering and dimensional preservation.
11. Provide at least three actual solid layers in both top and bottom shells, including exposed surfaces, and satisfy functional thickness in mm. Sum actual layer heights when they vary.
12. Apply adaptive/variable layer height with smoothing on every job, within calibrated bounds. Preserve critical Z geometry and first-layer behavior; a valid adaptive result may be uniform. Verify the saved schedule and actual toolpaths. Smoothing alone does not prove good interlayer adhesion. Explain any necessary earlier UI generation step without taking over my desktop.
13. Prefer print by object for differently sized objects, printing small/short objects first. Use print by object for tall objects on a bed slinger. Verify complete head/gantry/bed sweep clearance and actual order; use separate plates/runs when necessary. Sequencing alone does not eliminate wobble.
14. Recommend a compatible second support-interface material for supported critical geometry, but prepare the concrete material/settings/tradeoff plan and obtain my approval before applying it. Enable a prime tower and verify adequate purging in both directions. Follow current primary manufacturer and slicer guides matched to the hardware/material pair.

For multimaterial interfaces, inspect weak bonding at swap heights, including contamination, priming, cooling, speed, contact and line-type classification. My suspected mechanism is a supported surface being classified as overhang/bridge rather than bottom solid, leading to inappropriate cooling or patterns; treat that as a hypothesis to verify. A better-contact/overlap solid-fill pattern or another user-selected slicer may help, but neither is a universal fix.

Use verified printer/nozzle/material profiles and inherited settings. Evaluate load paths, orientation, continuous walls and shell thickness before increasing infill. Check roof support, infill crossings, peak volumetric flow and small-layer cooling. Preserve accepted CAD orientation and functional surfaces. Use measured calibration for physical strength, fit and adhesion; slice estimates are not measurements.

Before revising a job, resolve inherited defaults and local overrides, preserve deliberate tuning and use the narrowest supported scope for justified changes. Group compatible multimaterial parts to share purging; fillers must finish before the first filament change using that plate's first filament. Consider similar-part cooling groups without erasing per-part settings. Verify actual material changes, order, current-printer collision envelopes and cooling after slicing, including the upper layers after shorter parts finish.

For parts printed together that must move, inspect all joint ceilings and actual support/interface paths, then measure deposited clearances using actual extrusion widths. CAD gaps, a teardrop bore or a blocker alone do not prove printed freedom. Reuse a verified project slicer window without disturbing unrelated or unsaved work; if no safe background route exists, retain the result and report the pending preview.

For a failed required check, record the observed fault, causal hypothesis, predicted correction and disproof check. Compare the result with that prediction and return to planning when it fails. Keep the original goal, failed evidence and project-defined retry limits active.

Record source/profile/output provenance, effective settings, approvals, exceptions, warnings, estimates with units and unresolved checks in Project.md. Keep reusable rules in shared slicing policy. Slicing and preview do not authorize printer uploads, heating, motion or starting a print.
```

Generated Claude `backups/`, `cache/`, `file-history/`, `session-env/`, `sessions/`, `shell-snapshots/`, `projects/`, `history.jsonl`, `.last-cleanup`, `.last-update-result.json`, `plugins/` and `skills/` are account/runtime data rather than migration-package source. During cleanup, remove only identified obsolete backups (`backups/.claude.json.backup.*`), caches, past transcripts/tool results, file history, session environments and project paths after a recoverable copy. Preserve the current session, project/user files, credentials and installed plugins/skills. Do not read or copy `.credentials.json` or `.claude.json` into the template.

Maintenance checks live in [`Benchmarking/`](Benchmarking/). Run these from the repository root to verify the runtime package, missing-agent installation flow, and both launchers in fresh copies:

```powershell
py -3 Benchmarking/Test-PortablePackage.py
py -3 Benchmarking/Test-AgentInstallation.py
powershell.exe -NoProfile -ExecutionPolicy Bypass -File Benchmarking/Test-CombinedSetup.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File Benchmarking/Benchmark.ps1 -SelfTest
```

The [benchmark guide](Benchmarking/Benchmarking.md) also lists slicer protocol/discovery, printer-library and application-session checks. Automated checks use simulated installers/apps and disposable projects; they do not install software, open live designs or validate physical prints. Live slicing, GUI import/preview and printer behavior need a chosen model, profiles and separate verification.

Only the inner template is distributed. Keep benchmark sandboxes, Python caches, application installs and agent runtime data outside that folder. Exploration work stays outside the main branch.

## Changelog

### v2026.12.09

- Full cleanup restructures context storage so each fact has one canonical home reached the same way by both agents, with links instead of copies, topic headings instead of dated catch-alls and updated indexes; application cleanup reuses this single shared procedure.
- Both launchers check for template updates and a newer Claude Code/Codex CLI before opening the agent, and apply an update only after the user answers yes; declines, missing input, Python or network leave startup unchanged.
- Full cleanup automatically runs Graphify structural maintenance and a freshness check in initialized projects, without semantic extraction, inference or installation.
- Graphify query defaults change to depth 1, budget 3000 and maximum output 12000 characters. Existing project settings remain untouched; per-query overrides and existing bounds remain available. Use depth 2 for a broader search.
- Reported or rejected CAD, slice and lifecycle faults follow a shared causal hypothesis, predicted correction, disproof check and measured verification. Failed attempts return to planning while preserving the original goal and affected requirements.
- A persistent failure ledger distinguishes rejected plans from execution failures, retains expected/actual results and follows project-defined escalation limits without resetting history by renaming goals.
- Slicing audits effective inherited defaults and scoped overrides while preserving deliberate tuning. Changes use the narrowest appropriate scope and are verified after native normalization.
- Compatible multimaterial objects share plates and purging. Short fillers qualify only when they use the first filament and finish before its first required change; incompatible nozzle or process requirements remain separate jobs.
- Similar-part cooling groups retain part identity and local settings. Cooling checks cover actual slowdowns and taller members' upper layers after shorter parts finish.
- Plate plans compare actual material changes, membership and object order with the intended sequence, using current-printer collision envelopes instead of fixed machine clearances.
- Print-in-place review checks deposited extrusion clearances, all joint ceiling regions and support/interface intrusion. CAD gaps and individual self-supporting features alone cannot establish printed freedom.
- Revised jobs reuse verified project slicer windows while preserving unsaved and unrelated work. Unavailable safe handoff keeps preview pending rather than opening duplicate windows.
- Memory-warning calibration uses settled startup baselines, comparable workload peaks and current-device timing. Forecasts remain estimates and preserve existing restart approvals.

### v2026.12.05

- Added optional shared Graphify discovery with bounded retrieval, explicit incremental extraction and source-current fallback for both agents; preserved canonical project knowledge and native skills.
- Graphify supports local document structure and complete cited text fragments, project-owned retrieval/runtime settings and named queries without model calls.
- Slicer profile resolution reads current-device customizations and included initialization fragments into job snapshots without changing native defaults or automatically reusing historical profiles.
- Application sessions preserve Unicode and restart arguments and report configurable memory-pressure checkpoint suggestions without automatic restarts.

### v2026.12.02

- Benchmark task usage subtracts cumulative Codex counters within each native session, preserves raw totals and marks unmeasurable intervals unknown.
- Benchmark model selection uses an agent-specific dropdown. Blocked/failed tasks retain available native criterion scores separately from their workflow outcome.
- Native benchmark ownership callbacks run in a persistent per-run add-in with a witnessed heartbeat before document creation, and stop/unlink after successful cleanup.
- Benchmark models/drawings save only in For Benchmarking and remain open. The UI reviews and explicitly deletes benchmark folder contents with identity checks, dependency ordering and partial-failure recovery.
- Add detected accessible-slicer selection, isolated configured presets with generic fallbacks, headless slice tasks and an embedded actual-toolpath layer view.
- Grade B6 using a bracket-specific geometry/reference rubric while retaining physical and unrestricted prose quality limits.
- Benchmarks explicitly approve only the three local Fusion MCP tools while preserving the workspace sandbox, validate their configuration before startup, and retain access across fresh/resumed sessions without permanent workspace trust changes.
- Benchmark startup and agent helpers stay hidden, with native process trees isolated from the user's desktop and exports kept closed. The VBS entrypoint opens the UI without a console.
- Application lifecycle status resolves its default project directory correctly when invoked without an explicit path.

### v2026.11.19

- Benchmarking runs autonomously from task, agent, model and effort selections, including engineering drawing creation/inspection, native CLI execution, session recovery, independent accuracy/coverage, separate timing, progress and durable output. Blockers return reports without further prompts.
- Benchmark startup resolves the real Python interpreter, including Windows Store installs, and retains launch diagnostics. Stock npm entrypoints use direct invocation; supported CLI process trees stop together on cancellation, and concurrent/in-flight runs retain recovery checkpoints.
- Benchmark accuracy uses native feature-specific hole measurements, material-layout checks and parameter-only feature preservation; incomplete reports are rejected and unknown criteria remain visible.
- The shared launchers support `--fusion-only` startup for controllers without launching or installing an agent.

### v2026.11.13

- Fusion workflows use bounded run-log monitoring and optional project evidence gates tied to saved revisions, required criteria, numeric bounds and artifact hashes.
- Shared Fusion helpers and checks handle dependent parameter deletion, ambiguous feature results, persistent placement, motion/reference measurements and reproducible restart presentation; failure recovery inspects actual CAD state.
- Slicer startup automatically dismisses recognized optional dialogs through background window messages, verifies their closure and reports required or unsupported prompts while preserving existing windows and work.
- Alternate extra walls use reduced vertical shell thickness with effective-setting verification and retained minimum solid-shell coverage.

### v2026.11.03

- Renamed the experiments to `experimental-feature/self-benchmarking` and `experimental-feature/secondary-agent-verification`; the updater discovers available branches dynamically instead of maintaining a branch-name list.
- Updater previews now report when the selected branch is already up to date, and obsolete files are removed only when they were owned by the installed version.

### v2026.11.01

- The updater prompts for an available branch, accepts explicit branch selection for scripts, remembers successful choices and preserves independent-review policy across branch changes.
- Renamed the update command to `updater.bat`; older projects can migrate using the fresh updater while preserving project content and customized old files.
- Added verified template updates that preserve project files/preferences and added skills, hold local edit conflicts, and retain recovery copies with rollback.
- Added shared project-specific skill/context creation under `Project/`, indexed from root `Project.md` and discoverable in both agents through generated metadata entries.
- Fixed startup registration for project paths supplied with a trailing directory separator.
- Each launcher offers to install its selected missing agent CLI after explicit approval, refreshes PATH, verifies `--version` and continues the same startup. Declining or an installation failure stops before Fusion opens; setup-only never prompts or installs.
- Launcher discovery uses native/npm application shims and recognizes a custom `CODEX_INSTALL_DIR`.

### v2026.10.31

- Added installed-slicer discovery and selection, including Snapmaker Orca and Windows Store apps, with headless slicing followed by UI preview when supported.
- Applied shared FDM defaults for layers, shells, infill and supports, including explicit final-version/material-approval gates and non-disruptive UI handling.
- Added shared application housekeeping, durable restart checkpoints and approval-gated maintenance at the 12-hour application deadline.

### v2026.10.28

- Added shared OrcaMCP startup and FDM slicing context.
- Added portable printer definitions, native preset transfer, calibration and slice-comparison skills.
- Added the guided benchmark runner and shared completion hooks.

### v2026.10.14

- Added timeline organization rules and launcher context-budget handling.
- Loaded DfAM guidance and detailed references on demand to limit startup context.

### v2026.10.09

- Agents load task-specific skills on demand while preserving shared project context.

### v2026.10.08

- Added interchangeable Codex and Claude Code launchers using shared project context.

### v2026.10.07

- Introduced Fusion startup and agent-assisted DfAM assessments.
