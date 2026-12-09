# Project resources

Root `Project.md` stays the entrypoint for both agents. Keep its current state short and link each file created below `Project/` (placement per `Agentic-Fusion.md`; a skill's canonical file is `Project/skills/project-<name>/SKILL.md`). Prefer links and relevant references over copying existing policy. Existing CAD inputs/exports retain their folder conventions.

## Add a skill or context

Keep `SKILL.md` frontmatter scoped (`name`, `description`), the procedure concise, and supporting scripts/references beside it. Use ordinary automatic invocation unless the user requests otherwise; preserve approval gates. Do not encode an unverified observation as a universal rule.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .agents/scripts/project-resources.ps1 -Action NewSkill -Name interface-checks -Description 'Verify this project-specific interface and its measured fit requirements.'
# Fill in the actual project procedure, then refresh discovery and context links:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .agents/scripts/project-resources.ps1 -Action Sync
```

`NewSkill` prefixes the name with `project-`; it never replaces an existing skill. The canonical procedure remains under `Project/skills/`. `Sync` generates a small `.agents/skills/project-<name>/SKILL.md` entry containing the same frontmatter and a link to that procedure. Both clients discover that entry using the existing shared skill tree; Claude exposes it under the `agentic-fusion` plugin namespace. Relative scripts/references are based on the canonical folder, not the generated entry. No global profile or extra plugin is installed.

The helper tracks hashes of its generated entries under `Project/.skill-registration.json`. It never overwrites pre-existing or manually edited entries. It can remove its own unchanged stale entry when a canonical skill is deleted, while preserving other files in that folder. On a collision, retain both procedures and report the name conflict; the canonical skill is still available through `Project.md`. Restart/reconnect a client if its catalog has not refreshed. The launchers sync registration at startup without Python or network access.

Create context files directly in `Project/Context/` and run `Sync` to add missing links; an indexed directory link covers generated metadata and other resources. Usage/restart checkpoints stay in root `Project.md`.

Discovery contracts: [Codex local skills](https://learn.chatgpt.com/docs/build-skills), [Claude plugin skills](https://code.claude.com/docs/en/plugins-reference). Generated entries use regular files to avoid Windows symlink privileges and plugin paths escaping their root.
