---
name: fusion-repair
description: Diagnose a specific failed Fusion MCP call, save, document operation, sketch, feature, or DfAM fix. Use after an observed error or unexpected result.
---

# Fusion failure repair

First follow the [corrective-work loop](references/corrective-work.md) for the observed fault: distinguish evidence from hypotheses, plan a discriminating check, record the attempt and verify its result before acceptance. This same loop covers slicing and lifecycle faults through their own skills.

Read only the reference matching the observed symptom:

- [MCP and save failures](references/mcp-and-save.md): timeout, empty output, save collision, startup recovery dialog, or export timeout.
- [Document and assembly state](references/document-state.md): unexpected component features, occurrence placement, deleted occurrence history, or screenshot appearance.
- [Geometry failures](references/geometry.md): lost sketch references, blends, fillets, chamfers, bridge steps, or print-specific fixes.

Retain preventive rules in `Agentic-Fusion.md` and, for printing, `fusion-print`. Test in a verified disposable trial where appropriate; an exception does not establish rollback; recheck applicable body count, volume, health, constraints, motion, and saved version. Load another symptom family only if evidence calls for it.
