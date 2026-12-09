# Optional Graphify maintenance

The helper wraps the official [Graphify CLI](https://github.com/Graphify-Labs/graphify). It does not install upstream's skills, hooks, MCP server or graph-first policy. Both agents already discover this one skill through the shared `.agents/skills/` tree.

## Install and initialize

Only install when the user authorizes an optional dependency installation. The reviewed CLI dependency is **graphifyy==0.9.126**, Python **3.11.5–3.14**. Other PyPI packages named graphify are unrelated. Prefer an isolated environment under `Project/.graphify/venv`; do **not** run `graphify install` or change global agent/application settings. An existing compatible executable may be used explicitly without modifying its installation. A different Graphify release needs compatibility review before changing the helper's version constraint.

On Windows the helper runs the package's Python module directly, resolving a recognized stock pip launcher to its adjacent interpreter. This avoids orphaning the real CLI behind an executable relay on timeout. It forces both AST and Python-fact extraction to stay in-process. For another tool manager's launcher, select that environment's `python.exe` with `--executable`; custom wrappers are preserved and refused. A tested local setup is `python -m venv Project/.graphify/venv`, followed, when approved, by `Project/.graphify/venv/Scripts/python.exe -m pip install graphifyy==0.9.126`. Pass that Python path to the helper. No package is installed by the helper itself.

```powershell
python .agents/skills/graphify/scripts/graph_context.py init
python .agents/skills/graphify/scripts/graph_context.py scope
```

`init` writes editable scope in `Project/Graphify.json` and retrieval/runtime settings in `Project/Graphify.settings.json`, linking both from existing `Project.md`. It preserves existing files and does not install or extract anything. Both agents use these same project-owned settings, which the updater preserves. The helper also works without initialization using the same defaults. `--project-dir PATH` selects another project; default is the root containing this copied helper. In the template development repository, an explicit repository root uses ignored `.local/` for configuration/state and never writes generated data into the distributed template.

Settings contain `schema: 1`, the reviewed `graphify_version`, `runtime` (a project-relative interpreter path or `null`), `query` (`budget: 3000`, `depth: 1`, `max_chars: 12000`), `passage_chars: 700` and `presets` (named questions). Existing projects keep their saved values; edit this project file to customize or opt into these defaults. Settings changes make the graph stale until an explicit refresh. Do not change global defaults. Query flags override settings for one operation. `query --preset NAME` selects a saved question. An explicitly configured missing runtime fails with recreation guidance instead of silently selecting another environment. With `runtime: null`, the helper tries this project's conventional environment before an existing PATH executable. No dependency is installed automatically.

Scope uses explicit project-relative file/directory roots. Defaults include current context, canonical project skills, linked history folders, shared skills/references and core guides. Add relevant authored scripts or engineering documentation to `include`; do not add entire disk trees. `exclude` accepts relative glob patterns. The helper refuses links/escaping paths, omits generated project-skill adapters, unsupported binaries, known credential filenames, exports, logs, caches and account/update infrastructure. Files over 2 MiB or a corpus over 20 MiB/2,000 files stop extraction for a scope review. Unsupported/filtered sources remain authoritative and accessible directly. Review `scope` before external inference; these filters cannot detect every secret embedded in ordinary prose or code.

## Build and refresh

```powershell
# Default: local code/Markdown structure plus cited text passages; no model/API key.
python .agents/skills/graphify/scripts/graph_context.py refresh

# Legacy narrower mode: documents can leave coverage partial.
python .agents/skills/graphify/scripts/graph_context.py refresh --code-only

# Only AFTER approving the corpus, backend/model and inference cost:
python .agents/skills/graphify/scripts/graph_context.py refresh --semantic --allow-inference --backend ollama --model YOUR_MODEL
```

Semantic backends supported here: `ollama`, `openai`, `claude`, `gemini`. They use their normal runtime environment credentials/endpoints; never save keys in scope files. CLI extraction uses the named backend, **not the current agent's subscription automatically**. Hosted services can charge separately; local inference still costs compute. `--allow-inference` records permission for that invocation, not a recurring authorization or a spending cap. Record the approved backend/model and operation/cost scope in project context, then pass those choices for that operation. Do not supply it without actual user authorization. The helper uses one extraction worker and limits each response to 4,096 output tokens. Graphify's `--token-budget` is an in-flight scheduling limit, **not** a total allowance ceiling. No token-saving claim follows from these limits.

Install the selected backend's optional extra in the project environment when approved: `graphifyy[ollama]==0.9.126`, `graphifyy[openai]==0.9.126`, `graphifyy[anthropic]==0.9.126` for `--backend claude`, or `graphifyy[gemini]==0.9.126`. Base installation is enough for structural extraction and queries. Missing extras produce a retained failure log and direct-retrieval fallback; they are never installed silently. PDF/Office sources may require separate authorized extraction and leave structural coverage partial.

Structural mode uses the installed deterministic extraction API in that verified interpreter, then adds literal UTF-8 source passages with original line/column citations. Long lines are split without dropping their tail. It does not infer semantic decisions or certify requirements. Unsupported/failed source coverage remains pending; partial graphs use direct retrieval. A current structural refresh is a no-op, and cached extraction is retained across substantive refreshes.

The approved corpus is copied byte-for-byte into a private derived snapshot, retaining original relative paths. This prevents the upstream scanner from wandering into unrelated/sensitive project folders. Original files are never modified by extraction. Snapshot copies are not new canonical context. Graphify receives no original-project ignore files or custom provider registrations. Its global skill auto-refresh and query logging are disabled per process.

Refresh at a useful checkpoint after substantive knowledge changes, not each startup. Structural refresh uses persistent local extraction caches and verifies literal document coverage; semantic mode uses the upstream incremental semantic pipeline and its manifest hashes. Unchanged snapshot files are not rewritten. A code-only run cannot certify document freshness, and structural coverage does not certify semantic extraction. All modes preserve incomplete coverage as pending and refuse discovery from a partial graph. Repair the missing extraction or use direct retrieval; never mark a graph fresh manually. Scope exclusions/deletions prune only fingerprint-owned snapshot files, not original knowledge or caches.

State, graphs, caches and extraction logs live in `Project/.graphify/`, outside `Project/Context/` and updater ownership. Keep derived caches when transferring a project, but recreate virtual environments on the destination instead of assuming copied launchers remain valid. Relocated source roots are stale until an explicit refresh; it updates source-root metadata while retaining caches. Verify runtime compatibility on the destination. Project scope/settings, canonical skills, exceptions, current facts and history remain project-owned during template updates. The source template contains no generated graph. Do not load `graph.json`, reports, extraction logs or snapshot trees wholesale into model context.

## Full cleanup maintenance

Run automatically at the end of every full cleanup, after `Project.md` and history edits are saved, only when the project already has Graphify settings and a verified runtime. Run `python .agents/skills/graphify/scripts/graph_context.py refresh` (structural, no model calls), then `python .agents/skills/graphify/scripts/graph_context.py status`. Keep the saved scope and settings. Never start semantic extraction, inference or installation from cleanup; record a missing runtime, partial coverage or a stale semantic graph as pending instead. Canonical project files remain authoritative and are never rewritten by this step.

## Query, verify and recover

`query` uses CLI `query --budget 3000 --depth 1 --no-doc-demotion`, capped again at 12,000 characters by default. Use `--depth 2` for a broader sweep. `--budget` permits 200–4,000 approximate Graphify tokens, `--depth` permits 1–3 and `--max-chars` permits 500–12,000 characters; they are retrieval controls, not provider token accounting. Documentation is not demoted beneath code. Results point to original relative source paths. Use direct bounded source reads to verify current/superseded status, exceptions and exact wording; then load the applicable canonical procedure. Keep essential human navigation in `Project.md`, even when the graph works.

Only one helper operation accesses generated state at a time. A held lock returns a direct-retrieval fallback. After a crash, first confirm no extraction process is still running, then remove **only** the generated `.graphify/operation.lock`; never erase live context, caches or credentials to unblock it. Failed attempts retain logs and cannot advance the freshness receipt. Changed/corrupt/unrecognized graph data, source changes during extraction, missing dependencies and unsupported versions also fall back without blocking ordinary Fusion work. Rename/remove this optional skill and revert its shared-guide routing to disable integration; canonical project data requires no conversion.
