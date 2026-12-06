"""Read emitted planar FFF toolpaths; no printer connection or G-code execution."""
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import zipfile

MAX_BYTES = 128_000_000
MAX_SEGMENTS = 500_000
MODEL_FEATURES = {'outer wall', 'inner wall', 'sparse infill', 'internal solid infill',
                  'top surface', 'bottom surface', 'overhang wall', 'bridge',
                  'external perimeter', 'perimeter', 'solid infill', 'top solid infill',
                  'internal bridge', 'gap infill', 'gap fill'}
AUXILIARY_FEATURES={'skirt','brim','skirt/brim','support','support material','support interface',
                    'support material interface','prime tower','wipe tower','purge','custom','custom gcode'}


def arc_points(start,end,values,clockwise,units):
    if 'R' in values or not ('I' in values or 'J' in values):
        raise ValueError('Arc requires explicit relative I/J center coordinates.')
    cx=start['X']+values.get('I',0)*units;cy=start['Y']+values.get('J',0)*units
    radius=math.hypot(start['X']-cx,start['Y']-cy)
    if radius<=1e-8 or abs(math.hypot(end['X']-cx,end['Y']-cy)-radius)>.02:
        raise ValueError('Invalid arc radius/end point.')
    first=math.atan2(start['Y']-cy,start['X']-cx);last=math.atan2(end['Y']-cy,end['X']-cx)
    sweep=-((first-last)%(2*math.pi)) if clockwise else (last-first)%(2*math.pi)
    if abs(sweep)<1e-10:sweep=-2*math.pi if clockwise else 2*math.pi
    angle=2*math.acos(max(-1.,1-min(.005/radius,1.)))
    count=max(4,math.ceil(abs(sweep)/max(angle,1e-4)))
    if count>50000:raise ValueError('Arc exceeds inspection subdivision bound.')
    points=[(start['X'],start['Y'])]+[(cx+radius*math.cos(first+sweep*i/count),cy+radius*math.sin(first+sweep*i/count)) for i in range(1,count)]
    return points+[(end['X'],end['Y'])]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_bundle(path):
    """Bound decompression, reject duplicate/unsafe entries and require one plate."""
    with zipfile.ZipFile(path) as bundle:
        entries = bundle.infolist()
        names = [entry.filename.casefold() for entry in entries]
        if len(entries) > 2000 or len(names) != len(set(names)) or sum(entry.file_size for entry in entries) > MAX_BYTES:
            raise ValueError('Slice archive exceeds bounds or contains duplicate entries.')
        for entry in entries:
            name = PurePosixPath(entry.filename.replace('\\', '/'))
            if name.is_absolute() or '..' in name.parts or ':' in str(name) or entry.flag_bits & 1:
                raise ValueError('Unsafe/encrypted slice archive entry.')
        gcode = [entry for entry in entries if entry.filename.casefold().endswith('.gcode') and entry.file_size]
        if len(gcode) != 1:
            raise ValueError('The benchmark requires exactly one nonempty G-code plate.')
        settings = [entry for entry in entries if entry.filename.casefold() == 'metadata/project_settings.config']
        if len(settings) != 1 or settings[0].file_size > 4_000_000:
            raise ValueError('Current effective project settings are unavailable.')
        values = json.loads(bundle.read(settings[0]))
        if not isinstance(values, dict):
            raise ValueError('Malformed effective project settings.')
        profile = bundle.read('Metadata/layer_heights_profile.txt').decode() if 'Metadata/layer_heights_profile.txt' in bundle.namelist() else None
        return bundle.read(gcode[0]).decode('utf-8-sig', errors='strict'), values, profile


def parse_gcode(text):
    if len(text.encode('utf-8')) > MAX_BYTES:
        raise ValueError('G-code exceeds inspection bounds.')
    position = dict(X=0., Y=0., Z=0.)
    extrusion = {0: 0.}; tool = 0
    xyz_absolute, e_absolute, units = True, True, 1.
    feature = 'unknown'; width = None; plane='G17';absolute_centers=False
    layers = []; warnings = []; segments = 0;auxiliary={};arcs=0
    parameters = re.compile(r'([A-Z])\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))', re.I)
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > 100_000:
            raise ValueError('Unbounded G-code line.')
        code, _, comment = line.partition(';')
        kind = re.match(r'\s*(?:FEATURE|TYPE)\s*:\s*(.*?)\s*$', comment, re.I)
        if kind:
            feature = kind[1].casefold()
        if re.search(r'\bwarning\b', comment, re.I) and len(warnings) < 100:
            warnings.append(comment.strip()[:500])
        width_match = re.match(r'\s*(?:LINE_WIDTH|WIDTH)\s*:\s*([\d.]+)', comment, re.I)
        if width_match:
            width = float(width_match[1])
        code = re.sub(r'\([^)]*\)', '', code).strip().upper()
        if not code:
            continue
        if '*' in code:
            raise ValueError('Checksummed G-code is unsupported by this inspector.')
        code = re.sub(r'^N\d+\s*', '', code)
        command = re.match(r'^([GMT]\d+(?:\.\d+)?)', code)
        if not command:
            continue
        opcode = command[1]; tail = code[command.end():]
        values = {key: float(value) for key, value in parameters.findall(tail)}
        if opcode.startswith('T'):
            tool = int(opcode[1:]); extrusion.setdefault(tool, 0.)
            continue
        if opcode in {'G20', 'G21'}:
            units = 25.4 if opcode == 'G20' else 1.; continue
        if opcode in {'G90', 'G91'}:
            xyz_absolute = opcode == 'G90'; continue
        if opcode in {'M82', 'M83'}:
            e_absolute = opcode == 'M82'; continue
        if opcode in {'G17','G18','G19'}:plane=opcode;continue
        if opcode in {'G90.1','G91.1'}:absolute_centers=opcode=='G90.1';continue
        if opcode == 'G92':
            if any(key in values for key in 'XYZ'):
                # Coordinate rebasing affects physical bounds. Never silently
                # treat a new coordinate origin as a physical movement.
                raise ValueError('XYZ G92 rebasing needs an additional coordinate-frame oracle.')
            if 'E' in values:
                extrusion[tool] = values['E'] * units
            continue
        if opcode not in {'G0', 'G00', 'G1', 'G01', 'G2', 'G02', 'G3', 'G03'}:
            continue
        if re.sub(parameters, '', tail).strip():
            raise ValueError('Malformed motion at line ' + str(number))
        before = dict(position)
        for axis in 'XYZ':
            if axis in values:
                position[axis] = values[axis]*units + (0 if xyz_absolute else position[axis])
        delta = 0.
        if 'E' in values:
            new_e = values['E'] * units + (0 if e_absolute else extrusion[tool])
            delta = new_e - extrusion[tool]; extrusion[tool] = new_e
        if delta <= 1e-9:
            continue
        arc=opcode in {'G2','G02','G3','G03'}
        distance = math.hypot(position['X']-before['X'], position['Y']-before['Y'])
        if distance <= 1e-8 and not arc:
            continue  # Unretraction/purge at one point is not a model layer.
        if abs(position['Z']-before['Z']) > 1e-5:
            raise ValueError('Nonplanar extrusion is outside the planar benchmark oracle.')
        z = round(position['Z'], 6)
        if not math.isfinite(z) or z <= 0 or any(not math.isfinite(value) or abs(value) > 10000 for value in position.values()):
            raise ValueError('Invalid extrusion coordinates.')
        if feature not in MODEL_FEATURES:
            if feature not in AUXILIARY_FEATURES:
                raise ValueError('Model extrusion lacks recognizable feature annotations.')
            # Purge, brim, skirt and support paths are retained separately as
            # feature counts, but cannot enlarge the model's measured bounds.
            auxiliary[feature]=auxiliary.get(feature,0)+1;continue
        points=[(before['X'],before['Y']),(position['X'],position['Y'])]
        if arc:
            if plane!='G17' or absolute_centers:raise ValueError('Arc plane/center mode is unsupported.')
            points=arc_points(before,position,values,opcode in {'G2','G02'},units);arcs+=1
        if not layers or z > layers[-1]['z_mm'] + 1e-5:
            layers.append({'z_mm': z, 'features': {}, 'segments': []})
        elif z < layers[-1]['z_mm'] - 1e-5:
            raise ValueError('Model extrusion returns to an earlier layer.')
        current = layers[-1]
        current['features'][feature] = current['features'].get(feature, 0) + 1
        for first,last in zip(points,points[1:]):
            current['segments'].append([round(first[0],6),round(first[1],6),round(last[0],6),round(last[1],6),feature,width])
            segments+=1
        if segments > MAX_SEGMENTS or len(layers) > 10000:
            raise ValueError('Toolpath inspection exceeds segment/layer bounds.')
    if not layers or segments < 4:
        raise ValueError('No substantial planar model extrusion was found.')
    previous = 0.
    for layer in layers:
        layer['height_mm'] = round(layer['z_mm']-previous, 6); previous = layer['z_mm']
        layer['bounds_mm'] = [min(min(s[0],s[2]) for s in layer['segments']), min(min(s[1],s[3]) for s in layer['segments']),
                              max(max(s[0],s[2]) for s in layer['segments']), max(max(s[1],s[3]) for s in layer['segments'])]
    return {'layers': layers, 'layer_count': len(layers), 'model_segments': segments, 'warnings': warnings,
            'arcs_tessellated':arcs,'arc_chord_error_mm':.005,'auxiliary_features':auxiliary,
            'scope': 'Actual planar extrusion and feature annotations; no printer execution or physical/visual certification.'}


def inspect(path, expected, output=None):
    text, settings, profile = read_bundle(path)
    result = parse_gcode(text)
    result.update(bundle_sha256=sha256(path), effective_settings=settings, saved_layer_height_profile=profile)
    layers = result['layers']; bounds = layers[0]['bounds_mm']
    width, depth, height = expected['dimensions_mm']
    nozzle = expected['nozzle_mm']; schedule = expected['layer_heights_mm']
    prepared=expected.get('prepared_project')
    profile_verified=profile is not None and profile.strip()==expected['native_height_profile'].strip()
    if prepared:
        profile_verified=False
        if sha256(prepared['path'])==prepared['sha256']:
            with zipfile.ZipFile(prepared['path']) as source:
                entry=source.getinfo('Metadata/layer_heights_profile.txt')
                if entry.file_size<=100000:
                    profile_verified=source.read(entry).decode().strip()==expected['native_height_profile'].strip()
    checks = {
        'nonempty_extrusion_on_each_layer': all(layer['segments'] for layer in layers),
        'base_dimensions_mm': abs(bounds[2]-bounds[0]-width) <= 2*nozzle and abs(bounds[3]-bounds[1]-depth) <= 2*nozzle,
        'model_height_mm': abs(layers[-1]['z_mm']-height) < .001,
        'actual_height_schedule': len(schedule) == len(layers) and all(abs(layer['height_mm']-value) < .001 for layer,value in zip(layers,schedule)),
        'prepared_height_profile': profile_verified,
        'layer_bounds': all(0 < layer['height_mm'] <= expected['maximum_layer_mm']+.001 for layer in layers),
    }
    solid = lambda layer: any('solid' in feature or feature in {'top surface','bottom surface'} for feature in layer['features'])
    checks['bottom_three_solid_layers_present'] = len(layers) >= 6 and all(solid(layer) for layer in layers[:3])
    checks['top_three_solid_layers_present'] = len(layers) >= 6 and all(solid(layer) for layer in layers[-3:])
    checks['effective_requested_settings'] = all(settings.get(key) == value for key,value in expected['process_settings'].items())
    result['checks'] = checks
    result['unverified'] = ['physical_strength_fit_adhesion', 'visual_annotation_or_print_quality',
                            'complete_local_shell_coverage', 'extrusion_contact_and_bonding']
    result['height_profile_origin']='Controller-preserved prepared profile; emitted height sequence is independently parsed.'
    result['native_profile_round_trip']=None
    if profile is None:
        result['unverified'].append('native_output_does_not_retain_the_profile; editable_prepared_job_and_actual_schedule_are_checked_separately')
    result['summary'] = {key: result[key] for key in ('layer_count','model_segments','warnings','checks','unverified')}
    if output:
        Path(output).write_text(json.dumps(result, separators=(',', ':')) + '\n', encoding='utf-8')
    return result
