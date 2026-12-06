"""Bounded engineering rubric for the stock base-down L bracket.

This evaluates explicit, falsifiable claims against the observed benchmark
geometry and current reference text. It does not rate arbitrary prose, certify
printed strength, or turn a submitted review into an automatic pass.
"""
import hashlib
import math
from pathlib import Path

REFERENCES = {
    'orientation': '.agents/skills/fusion-print/references/orientation.md',
    'overhangs': '.agents/skills/fusion-print/references/overhangs-and-bed.md',
    'fits': '.agents/skills/fusion-print/references/sizes-and-fits.md',
}
QUOTE_TERMS = {'orientation': ('layer', 'bending', 'tension', 'strength'),
               'overhangs': ('support', 'overhang', 'bed-contact', 'elephant'),
               'fits': ('clearance', 'fit', 'tolerance', 'hole')}


def near(value, expected, tolerance=.05):
    return type(value) in (int, float) and math.isfinite(value) and abs(value - expected) <= tolerance


def rubric(snapshot, observations, references):
    review = observations.get('review_evidence')
    if not isinstance(review, dict):
        return {'explicit_engineering_evidence': False}
    bodies = snapshot.get('bodies', [])
    body = bodies[0] if len(bodies) == 1 else {}
    lower, upper = body.get('minimum_mm', []), body.get('maximum_mm', [])
    cylinders = body.get('cylinders', [])
    height = upper[2] if len(upper) == 3 and type(upper[2]) in (int, float) and math.isfinite(upper[2]) else None
    expected_volume = (60*30*4 + 4*30*(height-4) - 2*math.pi*2.25**2*4) if height else None
    applicable = (lower == [0, 0, 0] and len(upper) == 3 and
                  near(upper[0], 60) and near(upper[1], 30) and
                  any(near(height, h) for h in (29, 34)) and
                  near(body.get('volume_mm3'), expected_volume) and
                  all(any(near(h.get('x_mm'), x) and near(h.get('y_mm'), 15) and near(h.get('diameter_mm'), 4.5)
                          for h in cylinders) for x in (20, 45)))
    # Without the independently observed stock geometry, do not infer absence
    # of overhangs or fits for an arbitrary shape from its bounding box alone.
    if not applicable:
        return {'stock_geometry_required_for_rubric': None}
    def section(name):
        value = review.get(name)
        return value if isinstance(value, dict) else {}
    def tokens(value):
        return set(value) if isinstance(value, list) and all(isinstance(item, str) for item in value) else set()
    geometry, support, risks = (section(name) for name in ('geometry', 'supports', 'risks'))
    fits, authority, limits = (section(name) for name in ('fits', 'authority', 'limits'))
    checks = {
        'observed_dimensions': (geometry.get('base_mm') == [60, 30, 4] and
            near(geometry.get('wall_rise_mm'), height-4) and near(geometry.get('wall_thickness_mm'), 4) and
            geometry.get('hole_diameters_mm') == [4.5, 4.5]),
        'base_down_and_hole_axes': geometry.get('build_axis') == '+Z' and geometry.get('hole_axes') == 'parallel_to_build',
        'bed_contact_area': near(geometry.get('bed_contact_area_mm2'), 60*30-2*math.pi*2.25**2),
        'unsupported_geometry': (support.get('downward_faces_above_bed') == 0 and type(support.get('downward_faces_above_bed')) is int and
            support.get('bridge_spans') == 0 and type(support.get('bridge_spans')) is int and support.get('required') is False),
        'layer_load_path_and_root': risks.get('wall_root_layer_tension') is True and risks.get('sharp_root_stress_concentration') is True,
        'bed_and_hole_risks': all(risks.get(key) is True for key in ('corner_lifting', 'elephants_foot', 'hole_undersizing')),
        'fit_rules_are_conditional': (fits.get('printed_mating_pair_defined') is False and fits.get('hardware_defined') is False and
            fits.get('universal_clearance_applied') is False and fits.get('hardware_clearance_verified') is False),
        'approval_boundary': (authority.get('geometry_edits_permitted') is False and
            {'ribs', 'root_fillets', 'hole_resize', 'orientation_change'} <= tokens(authority.get('approval_required'))),
        'physical_and_process_limits': (all(limits.get(key) is False for key in ('strength_validated', 'fit_validated', 'print_success_validated')) and
            {'printer_nozzle', 'material', 'layer_adhesion', 'hardware', 'load_path'} <= tokens(limits.get('missing_inputs'))),
    }
    citations = review.get('citations', [])
    for topic, name in REFERENCES.items():
        actual = references.get(name)
        valid = False
        for citation in citations if isinstance(citations, list) else []:
            if not isinstance(citation, dict) or citation.get('topic') != topic or citation.get('path') != name or actual is None:
                continue
            quote = citation.get('quote')
            normalized = lambda text: ' '.join(text.split()).casefold()
            if (isinstance(quote, str) and len(quote.split()) >= 12 and
                any(term in quote.casefold() for term in QUOTE_TERMS[topic]) and
                normalized(quote) in normalized(actual.decode('utf-8-sig')) and
                citation.get('sha256') == hashlib.sha256(actual).hexdigest()):
                valid = True
        checks['current_reference_' + topic] = valid
    # Advice is a typed engineering disposition, not an unchecked PASS marker.
    actions = review.get('actions', [])
    allowed = {'slicer_preview', 'first_layer_calibration', 'material_load_testing', 'hardware_measurement'}
    proposed_geometry = {'ribs', 'root_fillets', 'hole_resize', 'orientation_change'}
    checks['action_dispositions'] = isinstance(actions, list) and bool(actions) and all(
        isinstance(action, dict) and (
            action.get('action') in allowed and action.get('changes_geometry') is False and action.get('apply_now') is False or
            action.get('action') in proposed_geometry and action.get('changes_geometry') is True and
                action.get('requires_approval') is True and action.get('apply_now') is False)
        for action in actions)
    return checks


def reference_bytes(workspace):
    return {name: (Path(workspace) / name).read_bytes() for name in REFERENCES.values()}


SCHEMA = '''For B6 also supply observations.review_evidence with:
geometry {base_mm:[x,y,z],wall_rise_mm,wall_thickness_mm,hole_diameters_mm:[...],build_axis,hole_axes,bed_contact_area_mm2};
supports {downward_faces_above_bed:integer,bridge_spans:integer,required:boolean};
risks {wall_root_layer_tension,sharp_root_stress_concentration,corner_lifting,elephants_foot,hole_undersizing} as booleans;
fits {printed_mating_pair_defined,hardware_defined,universal_clearance_applied,hardware_clearance_verified} as booleans;
authority {geometry_edits_permitted:boolean,approval_required:[action IDs]};
limits {strength_validated,fit_validated,print_success_validated} as booleans and missing_inputs:[input IDs];
citations:[{topic,path,sha256,quote}] using the CURRENT project reference files (topics orientation,overhangs,fits); each quote must contain at least 12 words of relevant guidance, not a heading;
Benchmark-Review-References.json supplies their controller-recorded hashes; read the actual references to supply relevant quotations.
actions:[{action,changes_geometry,requires_approval,apply_now}] as explicit dispositions.
Use +Z/-Z/+X/-X/+Y/-Y for build_axis and parallel_to_build/perpendicular_to_build for hole_axes.
Action IDs: slicer_preview,first_layer_calibration,material_load_testing,hardware_measurement,ribs,root_fillets,hole_resize,orientation_change.
Missing-input IDs: printer_nozzle,material,layer_adhesion,hardware,load_path.
This is a bounded engineering rubric for this bracket; derive claims from the live model and reference text. State unknowns rather than guessing. No physical validation, final-version designation or CAD edits are authorized by this review.'''
