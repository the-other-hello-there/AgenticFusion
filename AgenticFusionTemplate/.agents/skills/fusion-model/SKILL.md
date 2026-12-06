---
name: fusion-model
description: Inspect, model, edit, and verify parametric Fusion designs through the local MCP server; includes timelines, components, sketches, and features.
---

# Fusion modeling

Use `Project.md`'s `Current state` and task-relevant details with `Agentic-Fusion.md`. Preserve design intent, parameter relationships, and downstream health. Load only matching references:

- [Design and assembly](references/design-and-assembly.md): workflow choice, loads, shape cleanup, motion, purchased-part fit, retention, installation, fasteners.
- [MCP workflow](references/mcp.md): scripts, save/export timing, tool results.
- [Timeline](references/timeline.md): placement, rollback, reordering, flex tests, health.
- [Helpers](references/helpers.md): shared explicit-input library, scratchpad functions, measurement, provenance and screenshots.
- [Evidence and long runs](references/verification.md): bounded log monitoring, required-criterion coverage and optional project evidence gates.
- [Targeted builds](references/incremental-work.md): dependency-scoped probes, current-device timing and refactor regression fingerprints.
- [Modular CAD](references/modular-design.md): master/part/assembly documents, native derive capability and parameter propagation; only for designs that need this structure.
- [Reference comparison](references/reference-comparison.md): photo/CAD matching, insertion/floor/skin checks and reproducible presentation; load only for those tasks.
- [Components](references/components.md): documents, occurrences, joints, contexts, parameters, interference APIs.
- [Sketches and features](references/sketches-and-features.md): constraints, creation, editing.
- [Fillets](references/fillets.md): edge-based fillets and chamfers.

Use `fusion-print` for printing and `fusion-repair` for observed failures. Keep design-specific decisions in `Project.md`, not reference procedures.
