# Test jobs, native plates and independent readback

Read for functional coupons, multiple plates or final delivery verification. CAD sample design lives in [test coupons](../../fusion-print/references/test-coupons.md); rule translation stays in [settings](settings.md).

## Current project and device first

Start from the project's selected printer, nozzle, bed, material and job intent, and resolve the chosen installation's current native profiles through [profile resolution](profiles.md). A previous device's saved settings or `Printers.json` entry is a candidate, not an automatically active profile. If necessary information is unknown, resolve that specific gap rather than inventing a machine.

## Native job preparation

Derive transforms and bed contact from actual selected hardware, with sequential clearance per [plate planning](plate-planning.md#sequential-geometry-and-order). Verify multi-plate and material routing in the installed build. Native archive namespaces, plate coordinates and metadata differ: use a tested adapter or the native application; never treat another project's hand-written archive layout as universal. Preserve every required object exactly once, explicit per-object overrides and the intended material slot mapping. Keep unsuitable materials/layouts on separate plates/jobs. Explain the fallback if requested native packaging is unavailable; do not substitute another slicer silently.

After revisions regenerate affected geometry, native project, slices and thumbnails in an identifiable candidate output. Keep failed evidence and the accepted baseline distinct. Validate [mesh fidelity](../../fusion-print/references/mesh-quality.md) after packing. Include initialization/toolchange/purge/tower overhead when assessing a plate's time or material budget; mark per-object timing unknown when the build exposes only a plate estimate.

## Verify the emitted result

Independently inspect the serialized project and actual G-code/layer data, using the selected firmware/build's meaning for commands. Check object/plate membership, units/pose/bed contact, printable region, sequential order/clearance, layer schedule, shells, supports, materials, per-object overrides and effective settings. Compare requested filament/tool mapping with actual tool selections and temperature commands; a display colour, profile name or metadata field alone does not establish effective material routing. Preserve template-specific initialization and verify that required script fragments survived resolution. Unknown firmware commands remain an explicit verification gap.

Record the job as [workflow step 6](workflow.md#prepare-execute-and-review) requires, including measurements and unmet criteria; re-read inputs if they changed during preparation. Then perform the final UI preview of the exact artifact, confirming plate/object membership.
