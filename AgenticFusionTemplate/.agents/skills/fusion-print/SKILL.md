---
name: fusion-print
description: Review or improve a Fusion design for FFF 3D printing. Use for print orientation, printability scans, supports, printed fits, or iterative DfAM work.
---

# Fusion printing

Read `Agentic-Fusion.md` and `Project.md`'s current print decisions. Follow the shared authority rules, including assembly symmetry. Record orientation and open print decisions in `Project.md`.

For slicer startup, profile selection or actual slices use `orca-slice` and `FDM-Slicing.md`. The analysis assumptions below are not validated slicing settings.

For a printer-neutral assessment, derive geometry capability needs through the scan procedure before applying a machine preset; ask for hardware only when the requested assessment depends on it.

FFF baseline for a machine-scoped assessment: Hydra Research design rules. Sizes assume a 0.45 mm line from a 0.4 mm nozzle; scale for the actual nozzle. Ask for nozzle or layer height when relevant; use `dfm_layer = 0.2 mm` until supplied. Stricter user rules win.

Load only relevant references:

- [Sizes and fits](references/sizes-and-fits.md): dimensions, clearances, mating features, threads.
- [Print-in-place](references/print-in-place.md): moving interfaces, all joint ceilings, support exclusion and actual extrusion-width clearance checks.
- [Overhangs and bed](references/overhangs-and-bed.md): unsupported faces, bridges, holes, bed contact, text, supports.
- [Voids and cables](references/voids-and-cables.md): pockets, closed voids, cable clips.
- [Mechanisms and fasteners](references/mechanisms-and-fasteners.md): flexures, screws, latches, symmetry.
- [Orientation](references/orientation.md): print layout and orientation selection.
- [Scan](references/scan.md): live printability review in the chosen orientation using project `dfm_ovh_ang`.
- [Improvement](references/improvement.md): requested design changes; also read [scan](references/scan.md) and applicable rule references.
- [Functional test coupons](references/test-coupons.md): representative fit/mechanism samples and physical feedback; only when samples are needed.
- [Mesh fidelity](references/mesh-quality.md): export/packing precision, topology and independent geometry checks.
- [Broad DfAM assessment](../../../DfAM.md): requested assessment of the design or specified parts; skip for routine print tasks.

Keep the chosen orientation unless asked to change it. Scan there; safe removal may be applied within requested edit scope, acceptable findings are reported, and added material or changes to fit, function, or symmetry need a decision unless a stated exception applies. For edits, verify, save, and record confirmed results in `Project.md`. Use `fusion-repair` for an observed failure.
