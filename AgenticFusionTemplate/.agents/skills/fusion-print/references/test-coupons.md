# Functional samples and test-print delivery

Read when testing a fit/mechanism or preparing a set of physical samples. Use [calibration](../../fdm-calibrate/SKILL.md) for printer/material tuning; a mechanism coupon serves the design's own acceptance criteria. Keep the recipe, intended observations and outcomes in indexed project context.

## Preserve what the test measures

Identify the current source document/revision, controlling parameters, mating parts and function. Extract a representative region from actual current CAD in its correct occurrence frame. Preserve contact surfaces, travel, clearances, feature roots and relevant wall/load paths. A cropped coupon is representative only of the declared conditions; it cannot establish the full assembly's strength or motion. Add a grip, sacrificial base or label outside functional regions when useful, and record what differs from production.

Use the intended nozzle/material and final print orientation where those affect the test. Derive minimum feature sizes, layer schedules, material settings and bed contact from that setup plus `FDM-Slicing.md`; do not copy another project's dimensions or material constants. Define the measurement, acceptance, expected failure and sample revision before delivery. Parameter changes regenerate the actual CAD/mesh and affected slices, not just a recipe or report.

## Pack and deliver

Use `orca-slice` and its [test-job procedure](../../orca-slice/references/test-jobs.md). Check the current printer's bed polygon, exclusions, usable height, nozzle and sequential-print clearances. Separate incompatible materials or unsafe sequential layouts. Multi-plate native packaging is conditional on the selected build's verified support; propose separate jobs/plates when that capability is absent. Do not hardcode a particular printer's plate pitch or archive layout.

Keep each sample exactly once in the intended plate/object membership. Preserve mating orientation, dimensional scale and bed contact through packing. Declare whether a requested time cap applies to each object or each complete plate, including initialization, tool changes and purge time. Slice estimates are not physical timing; progress percentages alone are not precise per-object durations.

Deliver the editable native project, source/mesh/profile provenance, sliced artifacts and a short test guide: sample identity, material/orientation, assembly/test steps, observations to record, acceptance and uncertainty. Open the exact artifact for required background-safe preview. Keep failed revisions identifiable; never reuse stale toolpaths or thumbnails as a revised result. Printer operation needs its own authorization.

## Feed back the result

Record actual printer/nozzle/material, settings revision and physical measurements. Keep predicted and physical results distinct. Update the controlling design parameter or manufacturing assumption from evidence, then regenerate affected samples. Passing a coupon closes only its declared test; retain full-model integration and external physical obligations.
