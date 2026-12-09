---
name: graphify
description: Discover relationships across unfamiliar project decisions, history and procedures using an optional local Graphify index.
---

Read mandatory instructions and `Project.md`'s current state directly. Use this skill when a question spans unfamiliar sources and an existing graph can reduce discovery work. Bypass it for known files, ordinary edits and live CAD inspection.

Run from the project root (both agents use this same helper):

```powershell
python .agents/skills/graphify/scripts/graph_context.py status
python .agents/skills/graphify/scripts/graph_context.py query "interface clearance decision"
```

Queries are local, bounded and require a source-current graph. Use `--depth 2` for broader searches. If absent, stale, partial, busy or unavailable, follow `Project.md` links and use targeted text search. Do not build a graph merely to answer one lookup, retry a failed query repeatedly, or load graph JSON, reports, extraction logs or snapshot trees. Query results locate evidence; read the relevant **original** sections and canonical skill before acting. Current explicit decisions and project exceptions govern; historical or inferred relationships cannot override them. Missing results prove no requirement absent. Obtain live geometry and physical properties through Fusion MCP.

For installation, initial scope review, semantic extraction, incremental refresh, costs or moving a project, read [maintenance](references/maintenance.md). No extraction, installation, external inference or background watcher runs on launcher startup. Graphify is optional; normal project operation must continue without it.

When a useful knowledge checkpoint warrants refresh, the default is local code/document structure and cited text passages, with no model/API key. Keep scope, retrieval limits, named queries and runtime selection in this project's settings; revalidate/recreate runtime bindings after moving. Structural discovery never certifies semantic decisions or engineering acceptance.
