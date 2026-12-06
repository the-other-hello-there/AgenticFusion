# Test jobs, native plates and independent readback

Read for functional coupons, multiple plates or final delivery verification. CAD sample design lives in [test coupons](../../fusion-print/references/test-coupons.md); rule translation stays in [settings](settings.md).

## Current project and device first

Read the project's selected printer, nozzle, bed, material and job intent, then inspect the chosen installed slicer's capabilities and current native profiles read-only. Store choices, overrides and recipes under `Project/`, indexed by `Project.md`. Do not change global application defaults. A previous device's saved settings or `Printers.json` entry is evidence/a candidate, not an automatically active profile. Reconcile changed hardware, custom profiles, material calibration, firmware, printable/excluded areas and script/asset dependencies before reuse. If necessary information is unknown, resolve that specific gap rather than inventing a machine.

Use [profile resolution](profiles.md) only for the selected current setup. Save resolved snapshots in the job's output when needed to reproduce that result. Do not load old snapshots as defaults, add historical profiles to every new decision, or install them into the native profile library automatically. Relocation requires current-device discovery and revalidation; keep original artifact provenance.

## Native job preparation

Derive transforms, bed contact and sequential head/gantry clearance from actual selected hardware. Verify multi-plate and material routing in the installed build. Native archive namespaces, plate coordinates and metadata differ: use a tested adapter or the native application; never treat another project's hand-written archive layout as universal. Preserve every required object exactly once, explicit per-object overrides and the intended material slot mapping. Keep unsuitable materials/layouts on separate plates/jobs. Explain the fallback if requested native packaging is unavailable; do not substitute another slicer silently.

After revisions regenerate affected geometry, native project, slices and thumbnails in an identifiable candidate output. Keep failed evidence and the accepted baseline distinct. Validate [mesh fidelity](../../fusion-print/references/mesh-quality.md) after packing. Include initialization/toolchange/purge overhead when assessing a plate's time or material budget; mark per-object timing unknown when the build exposes only a plate estimate.

## Verify the emitted result

Independently inspect the serialized project and actual G-code/layer data, using the selected firmware/build's meaning for commands. Check object/plate membership, units/pose/bed contact, printable region, sequential order/clearance, layer schedule, shells, supports, materials, per-object overrides and effective settings. Compare requested filament/tool mapping with actual tool selections and temperature commands; a display colour, profile name or metadata field alone does not establish effective material routing. Preserve template-specific initialization and verify that required script fragments survived resolution. Unknown firmware commands remain an explicit verification gap.

Record source, profile dependency, executable and output hashes plus application version, warnings, measurements and unmet criteria. Re-read inputs if they changed during preparation. Then open the exact artifact with [background-safe UI access](startup.md), confirm plate/object membership and inspect the required layer/toolpaths. Opening a window is not preview verification. Do not use global mouse/keyboard input; preserve existing sessions and stop background interaction if cursor/focus changes unexpectedly. An inaccessible preview remains pending with saved artifacts. No upload, heating, movement or printing follows from this workflow.
