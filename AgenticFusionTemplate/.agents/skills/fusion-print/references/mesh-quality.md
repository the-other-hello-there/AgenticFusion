# Mesh fidelity through export and packaging

Read for an export warning, fine geometry, native-project mesh packaging or a claimed CAD/mesh mismatch. Use the [reference comparison](../../fusion-model/references/reference-comparison.md) for spatial correspondence. Export/project adapters belong in `Project/` when tied to a particular native format or slicer build.

Declare units (STL has no reliable unit field), tessellation deviation/angle, source revision, occurrence transforms and intended print pose. Preserve float precision through serialization; fixed decimal rounding can collapse distinct nearby vertices. Choose precision for the input representation and model scale, then verify readback. Do not apply a global vertex weld tolerance copied from another design.

Measure raw export, packed mesh and native-project readback independently: object membership, units, transforms, bounds, surface area, signed volume, connected components and triangle/vertex counts. Check degenerate triangles, duplicate facets, open edges, non-manifold incidence and inconsistent winding. Two oppositely wound coincident triangles can form an internal film; diagnose exact coincidence separately from nearby legitimate surfaces. Closed edges alone do not establish absence of self-intersection, overlaps or bad cavities.

Do not automatically heal, delete facets, weld vertices or fill holes to silence warnings. Establish the original fault and preserve the source. A narrowly justified repair needs pre/post topology and geometry evidence, including mating features and thin skins; repair the upstream construction/export when it is the controlling cause.

Use a CAD oracle with declared measurement accuracy, especially for thin/small-volume bodies. Derive tolerances from tessellation, scale and required function rather than one flat percentage. Surface area times displacement can inform a first-order volume-error estimate; it is not a rigorous bound for arbitrary topology or self-intersection. Where a project writes a converter/checker, test known analytical solids, reversed/rotated facets, near-coincident distinct surfaces and unit/transform errors. Keep untested conditions unknown.

Bind results to source and actual artifact hashes. Recheck the serialized native project rather than only the mesh held in memory. A mesh check, successful slice or clean preview does not prove printed fit, adhesion or strength.
