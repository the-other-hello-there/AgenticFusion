# Print-in-place gaps, ceilings and supports

Read for parts intended to move after printing together, or when a printed joint fuses or breaks before moving. Preserve the specified joint type, appearance, load paths and print orientation. Use actual printer/nozzle/material calibration; a successful CAD motion sweep does not establish printed freedom. Investigate competing causes through the [corrective-work loop](../../fusion-repair/references/corrective-work.md).

## Inspect the complete joint in its print pose

Map every mating region, intended contact, stop and clearance using the actual printed assembly transforms. Measure native gaps and inspect all downward-facing regions over another moving part: bore ceilings, knuckle undersides, parting shoulders and transitions. Changing a circular bore to a teardrop addresses only the surfaces it changes. Quantify the remaining shallow ceiling areas and spans against current process capability, rather than declaring the joint self-supporting from one feature's shape.

Use native surfaces or a declared mesh resolution and evaluate the extent of each risky region. A centroid ray/sample can miss a narrow overlap; label sampling coverage and inspect boundary regions. No universal overhang angle, minimum gap or nozzle size guarantees freedom. A mesh ceiling scan identifies a risk, not actual sag or a verified printed clearance.

## Keep support out of moving interfaces

Use supported local support blockers/enforcers or equivalent scoped controls to prevent support or interface paths from joining moving members or filling functional gaps. Keep necessary support for other surfaces. Read back the blocker pose/scope after packing, then verify actual support/interface toolpaths through the joint's full height; a blocker object or disabled checkbox alone is insufficient. Model extrusion, bridge paths, brim and tower-related paths can also intrude into a gap even when supports do not.

If excluding supports leaves an unprintable ceiling, revise the controlling joint geometry or propose another authorized manufacturing route. Do not silently change visible seams, convert an assembled joint to print-in-place, or remove required support elsewhere to make a check pass.

## Measure deposited envelopes in the actual slice

1. Establish the exact CAD/export/placed-object/slice lineage and transforms. Identify the toolpaths belonging to each moving member using verified slicer labels or geometric attribution. Nearest-surface attribution can be ambiguous near contact/concave regions; keep ambiguous paths unresolved instead of assigning them silently. Include nearby support and other extrusions that could bridge the interface.
2. Use the selected firmware/build's actual G-code semantics: units, absolute/relative axes and extrusion, resets, tool changes, retraction and extrusion widths/heights. Parse extruding segments and arcs correctly or use a supported native toolpath API. Width metadata, variable widths and material/tool mapping must match emitted paths; a nozzle diameter is not the actual extrusion width. Missing width/height or unsupported commands leave affected coverage unknown.
3. Compare the nearest deposited envelopes throughout every relevant layer and interface, including vertically overlapping layer bands where members use different schedules. For planar constant-width paths, edge-to-edge gap is minimum segment distance minus half the sum of their widths. Use segment geometry, not only sparse endpoints. Bound arc discretization/sampling error and include it in clearance uncertainty; do not copy another project's sample step as a proof of coverage.
4. Record minimum gap, location/layer, member pair, widths, uncertainty and evaluated coverage. Overlapping predicted envelopes reject the free-gap claim. A positive sampled minimum alone does not prove unsampled separation, freedom after sag/shrinkage or physical durability. Compare with the project's calibrated tolerance and inspect the corresponding preview layers.

Choose any gap, wall-generator, nozzle or orientation correction from this evidence and the user's requirements. Split incompatible nozzle jobs if needed; do not fix resolution by export-only scaling or changing required geometry without authorization. Regenerate affected exports/slices and compare the same regions plus neighboring interfaces after the correction.

## Evidence and physical result

Retain original failed slice/measurements and the revised source, settings and checks. Report CAD clearance, toolpath-envelope clearance, ceiling/support findings and physical results separately. Use `fdm-calibrate` or representative samples only when in the authorized scope; do not substitute a coupon for a requested complete design. Physical freedom, strength and surface quality remain unverified until actual printing/testing confirms them.
