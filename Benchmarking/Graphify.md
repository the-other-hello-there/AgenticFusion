# Graphify verification and efficiency

This integration is optional context discovery in the portable template, separate from Fusion's live model and the autonomous CAD benchmark. The shared [skill](../AgenticFusionTemplate/.agents/skills/graphify/SKILL.md) and [maintenance procedure](../AgenticFusionTemplate/.agents/skills/graphify/references/maintenance.md) contain runtime commands.

## Architecture and upstream review

The ordinary refresh route uses local deterministic code/document structure plus literal line/column-cited passages. Retrieval/runtime settings and named queries are project-owned. Source/settings/helper/graph freshness is checked, long lines retain their tails, and copied environments require destination revalidation/recreation. This structural coverage is distinct from semantic document extraction. The optional semantic fixture/comparison below remains useful for compatibility and does not run automatically.

The repository root maintains a template; the inner `AgenticFusionTemplate/` is the product. Existing `Project.md` current-state reading, indexed context/history, `project-resources` canonical skills plus generated native adapters, context character budgets, application checkpoints, shared Claude plugin/Codex discovery and updater fingerprint ownership all serve independent purposes and remain. Repeated project-resource instructions in the two client entrypoints are consolidated into the always-read shared guide; no canonical knowledge, history or exception is summarized or relocated. There was no large redundant discovery index whose removal would preserve its purpose. No Graphify MCP server, watcher, global installer hooks or second skill tree is introduced.

Reviewed upstream: [Graphify source at the inspected commit](https://github.com/Graphify-Labs/graphify/tree/32836e2b92d7e5e65f709f6d920e4c13af5e59f6), package `graphifyy==0.9.126`. Its default branch was `v8`; raw `main` documents described a different release, so implementation decisions use the pinned implementation. Review covered `__main__.py` (global skill auto-refresh opt-out), `cli.py` (extract/query dispatch), `detect.py` (file classification, exclusions, MD5 semantic/AST manifest), `cache.py` (persistent extraction caches), `rcfile.py`, `paths.py`, `llm.py` and the shared skill's update procedure. Relevant verified contracts:

- Project-local upstream skill installation exists, but would duplicate this template's skill and add instructions/hooks. The integration calls the executable only, disabling auto-refresh per child process. No global agent configuration is required or modified.
- CLI `extract` performs semantic document extraction only with a backend, and incrementally merges against an existing graph. `--code-only` deliberately leaves documents pending. `update`/watch-style code rebuilds cannot certify semantic document freshness. The helper runs explicit incremental `extract`, retaining the snapshot and caches.
- `GRAPHIFY_OUT` selects generated output. An allowlisted snapshot confines the actual scanner rather than relying solely on guessed exclude semantics. Source-relative paths survive into the graph; queries translate snapshot-root references back to originals.
- CLI `query --budget --depth --no-doc-demotion` is local retrieval. Its budget approximates tokens; the wrapper additionally caps characters. No complete graph/report is fed to an agent.
- Markdown/text/HTML and common code are supported; PDF/Office require upstream extras and converted-source coverage may remain pending. Native CAD/mesh/toolpath binaries are excluded. Unknown/partial extraction remains a direct-retrieval fallback, never permission to forget a requirement.
- Windows console children use `CREATE_NO_WINDOW`, shell-free argument arrays and paths containing spaces. Unsupported CLI releases/wrappers fail optional discovery cleanly. No expensive operation runs on session startup.

## Checks

```powershell
python -X utf8 -B Benchmarking/Test-Graphify.py
python -X utf8 -B Benchmarking/Test-GraphifyPortable.py
# Optional actual installed CLI; uses a localhost deterministic provider, no paid inference:
python -X utf8 -B Benchmarking/Test-Graphify.py --executable PATH/TO/graphify.exe
python -X utf8 -B Benchmarking/Test-PortablePackage.py
python -X utf8 -B Benchmarking/Build-TemplateManifest.py --check
powershell.exe -NoProfile -ExecutionPolicy Bypass -File Benchmarking/Test-CombinedSetup.ps1
python -X utf8 -B Benchmarking/Test-TemplateUpdate.py
```

The deterministic provider checks transport, extraction dispatch, actual file scope, current and historical source preservation, unchanged-cache reuse, changed-document semantic refresh, source hashing, query bounds, relocation and fallback. It is **not** a test of a model's semantic understanding, CAD geometry, physical behavior or real token savings. Generated evidence stays outside the distributed folder. Both launchers must pass fresh-copy setup without installation/network/apps and expose the same physical skill; test template updates with project knowledge and caches already present.

## Repeatable contextual comparison

Use representative questions requiring multiple sources: an interface exception against an old failed fit, a current decision superseding a historical one, a project skill overriding a generic method, and a material/support constraint that still requires live CAD verification. First establish a ground-truth list of exact current requirements, preserved historical causes, exceptions and required canonical skill reads. Include deliberately missing graph facts; absence must not erase obligations.

After separately authorizing and constructing a graph, provide a task JSON list:

```json
[{"query":"clearance exception and failed insertion","pattern":"clearance|insertion|exception","evidence":[{"path":"Project/Context/Interfaces.md","heading":"## Accepted clearance"},{"path":"Project/Context/History/Fit.md","heading":"## Superseded trial"}],"required_literals":["0.35 mm","superseded"]}]
```

```powershell
python -X utf8 -B Benchmarking/Benchmark-Graphify.py --project-dir PATH/TO/PROJECT --tasks TASKS.json --executable PATH/TO/graphify.exe --output REPORT.json
```

The harness does **no extraction or model inference**. It compares bounded line-search discovery and bounded graph discovery plus identical original evidence sections, includes Graphify skill-loading overhead, checks required literals/source discovery, records execution time, counts persistent client/shared/skill-frontmatter text, and preserves the available Graphify build-cost ledger. Optional `--baseline-root` compares a preserved instruction tree. `--encoding` uses an already installed/cached tiktoken encoding; without it token fields remain unknown and only characters are measured. Characters must never be advertised as tokens. A hosted model's tokenizer may differ.

For total efficiency and behavior, run paired independent Claude Code and Codex sessions with identical tasks, model/effort, corpus and permissions. One uses direct links/search, one the optional graph; do not force graph use for known-source tasks. Retain native input/output/cached-token usage separately, tool calls, source/skill reads, elapsed time, task answers and blind requirement/exception/skill-compliance scores. Count initialization and changed-document refresh separately from warm queries, including source reads and instruction overhead; evaluate amortization across the expected number of tasks. Keep cached-token subsets separate from total input. Repeat after superseding a decision, changing prose only, deleting an obsolete source, disabling Graphify and moving the project. Revert the integration if total consumption or requirement recall/compliance becomes worse for the actual workload.

No real-model paired benchmark or model-derived token saving is claimed by the maintenance tests. The deterministic transport fixture's usage counters are synthetic and must not be interpreted as model consumption. Remaining semantic quality, source-prioritization and total-token outcomes require those paired runs; ordinary direct retrieval remains fully available in the meantime.
