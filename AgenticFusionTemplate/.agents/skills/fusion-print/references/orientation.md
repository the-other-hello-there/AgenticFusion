## Analysis setup
- **Parameters:** every fix is driven by `dfm_` user parameters. Create them if missing:
  - `dfm_td_ang` (45°, teardrop flank angle from vertical, at most 50°);
  - `dfm_layer` (0.2 mm until the user gives one);
  - `dfm_base_ch` (0.3 mm);
  - `dfm_bridge_max` (10 mm);
  - `dfm_ovh_ang` (the project-recorded minimum slope from horizontal of unsupported down-facing faces; see [overhangs-and-bed.md](overhangs-and-bed.md)).
- **Print orientation ("reorient for 3D printing"):**
  1. **Don't break the assembly.** Put one instance of each printed component in a separate grounded root component ("Print Layout") with `addExistingComponent`, set `isGroundToParent` on both that layout root occurrence and its children, and add no joints. Never move the assembled instances. Leave out purchased parts.
  2. Rest every part on Z = 0, in a grid with a gap of about 12 mm and the longer footprint side along X.
  3. **Choose orientation strength-first:**
     - keep the bending or tension direction of thin load-bearing features (arms, prongs, ears, tabs, springs, latches, dovetail flanks) in the layer plane. A cantilever's bending stress runs along its length, so a flexure whose length runs along the build direction bends across the layers;
     - when flexures in one part point in different directions and no orientation keeps them all in the layer plane, choose the orientation that suits the most-loaded ones. Offer to turn the others (e.g. a spring tongue's length direction) rather than accept bending across the layers;
     - print thin, vibration-sensitive surfaces (springs, latches, thin walls, fins) near the bed (user rule);
     - print tubes and sleeves axis-vertical;
     - then minimize support area, then maximize flat bed contact, then minimize height.
  4. **Compare all six axis-aligned orientations** with a mesh metric: `body.meshManager.createMeshCalculator()`, `calculate()`, then `nodeCoordinatesAsDouble` / `nodeIndices`. The triangle winding gives outward normals. Sum the area that faces down beyond the limit, excluding bed contact.
     - Also sum the support volume (area × n·down × height above the bed), split by region (mount, cantilever, tip). Total area alone can hide a much shorter support under a cantilever.
     - Prefer support that lands on plain, non-functional faces.
     - **Interfaces on a layer plane:** where a load crosses between features stacked in the build direction (e.g. ear plates and a bridge), measure the material that crosses the layer plane. Sample `pointContainment` just above and below it, then compute the area, polar moment and shear under the peak load. Interlayer strength is the weakest property, so enlarge small crossings with webs or 45° gussets.
  5. **Once chosen, the orientation is fixed** (user rule). Later fixes adapt to it; reorient only if asked.
  6. **Report** per part: the face chosen and why, where strength overrode support, remaining support, and print quantity (one per assembly instance).
  7. Layout copies add to BOM counts (the API has no BOM-exclusion switch) and inherit their source's occurrence appearance.
- **Per-part down vector:** record each part's face-down direction in its own component coordinates. All analysis runs on the component's native body in that frame, so the result is the same for every instance.

## Persistent layout and presentation checks

Verify the complete transform, including rotation, after timeline replay and saved reopen; translation-only or conservative plan-box checks are insufficient. Use explicit matrix composition and transform all mesh points for bed/envelope clearance. Recompute support proxies and body-to-bed/part spacing after any orientation change. Check grounding health: a rolled-back Pin feature is not successful placement even if boxes look correct.

Where shared-component visibility cannot isolate printed bodies, use a supported source-linked print representation and verify dependencies instead of hiding assembled geometry as a permanent workaround. Record actual plate/group assignments and quantities. Preserve the assembly's pose and visibility. Make expected colours/visibility part of the reproducible presentation stage, with effective appearance/ancestor checks from [reference comparison](../../fusion-model/references/reference-comparison.md#reproducible-views-and-materials); appearance alone does not establish slicer material assignment.
