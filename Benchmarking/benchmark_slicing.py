"""Benchmark adapter around the shared slicing helper and owned hidden processes."""
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET

from owned_process import OwnedProcess
from toolpath_inspection import inspect, sha256
from slicer_profiles import configured_profiles

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'AgenticFusionTemplate/.agents/skills/orca-slice/scripts'


def shared_slicer():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location('benchmark_shared_slicer', SCRIPTS / 'slicer.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def mesh_info(path):
    """Binary STL only: explicit mm export, finite coordinates and closed volume."""
    payload = Path(path).read_bytes()
    if len(payload) < 84 or len(payload) > 80_000_000:
        raise ValueError('Missing or oversized binary STL.')
    count = struct.unpack_from('<I', payload, 80)[0]
    if not 4 <= count <= 1_000_000 or len(payload) != 84 + 50*count:
        raise ValueError('Malformed binary STL length/count.')
    points = []; volume = 0.; prismatic = True
    for offset in range(84, len(payload), 50):
        values = struct.unpack_from('<12f', payload, offset)
        if any(not math.isfinite(value) for value in values):
            raise ValueError('Non-finite STL geometry.')
        a,b,c = values[3:6],values[6:9],values[9:12]
        points.extend((a,b,c))
        cross = ((b[1]-a[1])*(c[2]-a[2])-(b[2]-a[2])*(c[1]-a[1]),
                 (b[2]-a[2])*(c[0]-a[0])-(b[0]-a[0])*(c[2]-a[2]),
                 (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))
        norm = math.sqrt(sum(value*value for value in cross))
        if norm <= 1e-12:
            raise ValueError('Degenerate STL triangle.')
        nz = abs(cross[2]/norm)
        prismatic &= nz < 1e-5 or abs(nz-1) < 1e-5
        volume += (a[0]*(b[1]*c[2]-b[2]*c[1]) + a[1]*(b[2]*c[0]-b[0]*c[2]) + a[2]*(b[0]*c[1]-b[1]*c[0]))/6
    low = [min(point[i] for point in points) for i in range(3)]
    high = [max(point[i] for point in points) for i in range(3)]
    return {'triangle_count': count, 'minimum_mm': low, 'maximum_mm': high,
            'volume_mm3': abs(volume), 'vertical_or_horizontal_faces_only': bool(prismatic), 'sha256': sha256(path)}


def generic_profiles():
    """Explicit offline fixture, with no claim about an owned/calibrated printer."""
    machine = {'type':'machine','name':'Benchmark generic Cartesian 0.4','from':'User','instantiation':'true',
        'printer_model':'Benchmark generic Cartesian','printer_variant':'0.4','nozzle_diameter':['0.4'],
        'gcode_flavor':'marlin','printable_area':['0x0','220x0','220x220','0x220'],'printable_height':'250',
        'machine_start_gcode':'G90\nM83\nG92 E0','machine_end_gcode':'M104 S0\nM140 S0\nM84',
        'min_layer_height':['0.08'],'max_layer_height':['0.28']}
    process = {'type':'process','name':'Benchmark structural test','from':'User','instantiation':'true',
        'layer_height':'0.2','initial_layer_print_height':'0.2','line_width':'0.42',
        'wall_loops':'3','top_shell_layers':'3','bottom_shell_layers':'3',
        'sparse_infill_density':'30%','sparse_infill_pattern':'grid',
        'top_surface_pattern':'concentric','bottom_surface_pattern':'concentric','internal_solid_infill_pattern':'rectilinear',
        'infill_combination':'0','enable_support':'0','enable_arc_fitting':'0','wall_generator':'classic',
        'alternate_extra_wall':'1','ensure_vertical_shell_thickness':'ensure_moderate',
        'brim_type':'no_brim','skirt_loops':'0','print_sequence':'by layer'}
    filament = {'type':'filament','name':'Benchmark generic PLA','from':'User','instantiation':'true',
        'filament_type':['PLA'],'filament_diameter':['1.75'],'filament_density':['1.24'],
        'nozzle_temperature':['210'],'nozzle_temperature_initial_layer':['210'],
        'hot_plate_temp':['60'],'hot_plate_temp_initial_layer':['60'],'filament_max_volumetric_speed':['8']}
    return machine,process,filament


def smooth_heights(values,radius=2):
    if not values or any(not math.isfinite(value) or value<=0 for value in values):
        raise ValueError('Invalid height field for smoothing.')
    result=[]
    for index in range(len(values)):
        neighbors=range(max(0,index-radius),min(len(values),index+radius+1))
        weights=[(other,math.exp(-.5*(other-index)**2)) for other in neighbors]
        result.append(sum(values[other]*weight for other,weight in weights)/sum(weight for _,weight in weights))
    return result


def prepare_3mf(mesh,profiles,height_profile,output):
    """Standard editable core 3MF; source coordinates and mm units are retained."""
    payload=Path(mesh).read_bytes();vertices=[];triangles=[]
    for offset in range(84,len(payload),50):
        values=struct.unpack_from('<12f',payload,offset);base=len(vertices)
        vertices.extend((values[3:6],values[6:9],values[9:12]));triangles.append((base,base+1,base+2))
    namespace='http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
    ET.register_namespace('',namespace)
    model=ET.Element('{'+namespace+'}model',{'unit':'millimeter'})
    resources=ET.SubElement(model,'resources');obj=ET.SubElement(resources,'object',{'id':'1','type':'model'})
    geometry=ET.SubElement(obj,'mesh');points=ET.SubElement(geometry,'vertices');faces=ET.SubElement(geometry,'triangles')
    for point in vertices:ET.SubElement(points,'vertex',dict(zip(('x','y','z'),(format(value,'.9g') for value in point))))
    for face in triangles:ET.SubElement(faces,'triangle',dict(zip(('v1','v2','v3'),map(str,face))))
    build=ET.SubElement(model,'build');ET.SubElement(build,'item',{'objectid':'1'})
    settings={}
    for profile in profiles:settings.update({key:value for key,value in profile.items() if key not in {'type','name','from','instantiation','inherits','compatible_printers','compatible_printers_condition'}})
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml','<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/><Default Extension="config" ContentType="application/octet-stream"/><Default Extension="txt" ContentType="text/plain"/></Types>')
        archive.writestr('_rels/.rels','<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" Target="/3D/3dmodel.model"/></Relationships>')
        archive.writestr('3D/3dmodel.model',ET.tostring(model,encoding='utf-8',xml_declaration=True))
        archive.writestr('Metadata/project_settings.config',json.dumps(settings))
        archive.writestr('Metadata/layer_heights_profile.txt',height_profile)


class SliceBenchmark:
    def __init__(self, config, root, cancel=lambda:False):
        self.config = config; self.root = Path(root).resolve(); self.cancel = cancel
        self.root.mkdir(parents=True, exist_ok=False)
        self.shared = shared_slicer(); self.invocations = []
        if not config.get('slicer_id'):raise ValueError('Choose a slicer in the benchmark dropdown.')
        discovery=self.shared.discover(config.get('executable'))
        applications=discovery['applications']
        self.app = self.shared.choose(applications, config.get('slicer_id'))
        if not self.app.get('executable'):
            raise ValueError('Selected slicer has no accessible CLI executable; no GUI fallback is allowed in benchmarks.')
        self.binary = Path(self.app['executable']).resolve(strict=True)
        self.binary_sha256 = sha256(self.binary)
        self.data = self.root / 'isolated-user-data'; self.data.mkdir()
        self.capabilities = self.shared.probe(self.app, runner=self.run_process)
        (self.root/'capabilities.json').write_text(json.dumps(self.capabilities,indent=2)+'\n')
        required={'--slice','--outputdir','--export-settings','--load-settings','--load-filaments','--datadir'}
        if self.capabilities.get('returncode') or not required<=set(self.capabilities['flags']):
            missing=required-set(self.capabilities['flags'])
            raise ValueError('Selected CLI help failed or lacks options: '+str(self.capabilities.get('returncode'))+' '+','.join(sorted(missing))+'; see capabilities.json.')
        self.prepared = None; self.manifest = None

    def run_process(self, command, **kwargs):
        """Same Job/private-desktop boundary as agents; never a GUI fallback."""
        if Path(command[0]).resolve() != self.binary or sha256(self.binary) != self.binary_sha256:
            raise ValueError('Slicer identity changed or an unselected executable was requested.')
        command = [command[0], '--datadir', str(self.data), *command[1:]]
        capture = kwargs.pop('capture_output', False)
        text = kwargs.pop('text', False); encoding = kwargs.pop('encoding', 'utf-8'); errors = kwargs.pop('errors', 'strict')
        timeout = kwargs.pop('timeout', 600)
        stdout = stderr = None
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            if capture: kwargs.update(stdout=out,stderr=err)
            kwargs.setdefault('stdin',subprocess.DEVNULL)
            owner = OwnedProcess(); start = time.monotonic(); process = None
            invocation = {'command':command,'completed':False,'binary_sha256':self.binary_sha256}
            capture_directory=self.root/'console-captures'/str(len(self.invocations)+1)
            temporary=self.root/'native-temp';temporary.mkdir(exist_ok=True)
            kwargs['env']=dict(kwargs.get('env') or os.environ,AF_SLICER_CAPTURE_DIR=str(capture_directory),TEMP=str(temporary),TMP=str(temporary))
            invocation['capture_directory']=str(capture_directory)
            self.invocations.append(invocation)
            try:
                proxy=[sys.executable,'-B',str(Path(__file__).with_name('slicer_console.py')),*command]
                invocation['capture_proxy']=proxy
                process = owner.start(proxy, **kwargs)
                while process.poll() is None:
                    if self.cancel(): raise RuntimeError('Slicing cancelled; owned headless process tree stopped.')
                    if time.monotonic()-start > timeout: raise subprocess.TimeoutExpired(command,timeout)
                    time.sleep(.05)
                if not owner.wait_for_children():
                    raise RuntimeError('Headless slicer left active child processes.')
                if capture:
                    out.seek(0);err.seek(0);stdout=out.read(8_000_001);stderr=err.read(8_000_001)
                    if max(len(stdout),len(stderr)) > 8_000_000: raise ValueError('Slicer output exceeds bounds.')
                    if text: stdout=stdout.decode(encoding,errors);stderr=stderr.decode(encoding,errors)
                invocation.update(completed=True,returncode=process.returncode)
                return subprocess.CompletedProcess(command,process.returncode,stdout,stderr)
            finally:
                owner.close()
                if process: process.wait(timeout=5)
                invocation['elapsed_seconds']=round(time.monotonic()-start,3)
                (self.root/'native-processes.json').write_text(json.dumps(self.invocations,indent=2)+'\n')

    def prepare(self, exported, snapshot):
        path = Path(exported['path']).resolve(strict=True)
        if sha256(path) != exported['sha256'] or exported.get('units') != 'mm':
            raise ValueError('Native export hash/units do not match.')
        mesh = mesh_info(path); bodies = snapshot.get('bodies',[])
        if len(bodies)!=1: raise ValueError('Expected one current native solid.')
        body = bodies[0]
        if any(abs(mesh[key][i]-body[key][i])>.02 for key in ('minimum_mm','maximum_mm') for i in range(3)) or abs(mesh['volume_mm3']-body['volume_mm3'])>max(.1,body['volume_mm3']*.002):
            raise ValueError('Mesh dimensions/volume disagree with the independently observed native model.')
        if not mesh['vertical_or_horizontal_faces_only']:
            raise ValueError('The current automatic height generator covers the prismatic stock bracket; sloped/curved-Z geometry needs a verified adaptive generator.')
        profile_mode=self.config.get('profile_mode','configured')
        profile_selection=None
        if profile_mode=='configured':
            profiles,profile_selection=configured_profiles(self.app,generic_profiles())
            scalar=lambda value: value[0] if isinstance(value,list) and value else value
            nozzle=float(scalar(profiles[0].get('nozzle_diameter',['0.4'])))
            layer=float(scalar(profiles[1].get('layer_height','0.2')))
            maximum=float(scalar(profiles[0].get('max_layer_height',[str(nozzle*.7)])))
            setup_scope=profile_selection['scope']
        elif profile_mode == 'generic_fixture':
            profiles = generic_profiles(); nozzle,layer,maximum = .4,.2,.28
            setup_scope = 'Generic offline Cartesian/0.4 mm/PLA structural-test fixture; not an owned or calibrated printer.'
        elif profile_mode == 'recipe':
            recipe_path=Path(self.config['recipe']).resolve(strict=True)
            recipe=json.loads(recipe_path.read_text(encoding='utf-8-sig'))
            profiles=[]
            for key in ('machine','process','filament'):
                source=(recipe_path.parent/recipe[key]).resolve(strict=True)
                profile=json.loads(source.read_text(encoding='utf-8-sig'))
                if profile.get('inherits'): raise ValueError('Export complete/flattened native profiles; unresolved inheritance is not accepted.')
                profiles.append(profile)
            nozzle,layer,maximum=(float(recipe[key]) for key in ('nozzle_mm','layer_mm','maximum_layer_mm'))
            if not 0<layer<=maximum<=nozzle*.8: raise ValueError('Recipe layer limits are inconsistent.')
            setup_scope=recipe.get('description') or 'Explicit user-selected profile recipe; calibration remains separately scoped.'
        else:
            raise ValueError('Choose a generic offline fixture or an explicit printer/profile recipe before Start.')
        profile_paths=[]
        if profile_mode=='generic_fixture' or profile_selection and 'process' in profile_selection['generic_fallback_components']:
            profiles[1]['ensure_vertical_shell_thickness']='partial' if 'bambu' in self.app['name'].casefold() else 'ensure_moderate'
        if profile_selection:
            for kind,index in (('process',1),('filament',2)):
                if kind in profile_selection['generic_fallback_components']:
                    profiles[index]['compatible_printers']=[profiles[0]['name']]
                    profiles[index]['compatible_printers_condition']=''
            if 'process' in profile_selection['generic_fallback_components']:
                profiles[1]['print_settings_id']=profiles[1]['name']
        for name,profile in zip(('machine','process','filament'),profiles):
            if profile.get('post_process') not in (None,'',[]):
                raise ValueError('External slicer postprocessing is prohibited during benchmarking.')
            target=self.root/(name+'.json');target.write_text(json.dumps(profile,indent=2)+'\n');profile_paths.append(target)
        height=body['maximum_mm'][2]-body['minimum_mm'][2]
        count=round(height/layer)
        if not count or abs(count*layer-height)>.001:
            raise ValueError('The selected layer height does not land on the stock bracket top; choose a compatible bounded height.')
        # Horizontal/vertical surfaces have no Z-varying cusp demand. Adaptive
        # generation followed by Gaussian smoothing legitimately stays uniform.
        heights=[round(value,6) for value in smooth_heights([layer]*count)]
        endpoints=[0.,height];smoothed=smooth_heights([layer,layer])
        profile='object_id=1|'+';'.join(f'{value:.6f}' for pair in zip(endpoints,smoothed) for value in pair)+'\n'
        prepared=self.root/'prepared.3mf'
        prepare_3mf(path,profiles,profile,prepared)
        critical={'layer_height','initial_layer_print_height','wall_loops','top_shell_layers','bottom_shell_layers',
            'sparse_infill_density','sparse_infill_pattern','top_surface_pattern','bottom_surface_pattern',
            'internal_solid_infill_pattern','infill_combination','enable_support','enable_arc_fitting','wall_generator',
            'alternate_extra_wall','ensure_vertical_shell_thickness'}
        requested={key:value for key,value in profiles[1].items() if key in critical}
        self.prepared={'path':str(prepared),'sha256':sha256(prepared),'source':exported,'mesh':mesh,'setup_scope':setup_scope,
            'profile_selection':profile_selection,
            'profiles':[{'path':str(p),'sha256':sha256(p)} for p in profile_paths],
            'expected':{'dimensions_mm':[body['maximum_mm'][i]-body['minimum_mm'][i] for i in range(3)],
                'nozzle_mm':nozzle,'maximum_layer_mm':maximum,'layer_heights_mm':heights,'native_height_profile':profile,'process_settings':requested},
            'adaptive_generation':{'geometry_checked':True,'result':'uniform for prismatic stock geometry','smoothing':'Gaussian','radius_samples':2,'sigma_samples':1},
            'policy_limits':['Embedding wall into infill requires independent selected-build capability verification.',
                'Complete local shell/contact coverage and physical calibration are not established by profile values.']}
        (self.root/'preparation.json').write_text(json.dumps(self.prepared,indent=2)+'\n')
        self.prepared['expected']['prepared_project']={'path':str(prepared),'sha256':sha256(prepared)}
        (self.root/'preparation.json').write_text(json.dumps(self.prepared,indent=2)+'\n')
        return self.prepared

    def slice(self):
        if not self.prepared or sha256(self.prepared['path'])!=self.prepared['sha256']:
            raise ValueError('Current prepared source was changed or is missing.')
        native=self.root/'native-output';native.mkdir();output=native/'plate_1.gcode'
        profiles=[Path(item['path']) for item in self.prepared['profiles']]
        if any(sha256(item['path'])!=item['sha256'] for item in self.prepared['profiles']):
            raise ValueError('Prepared settings changed before slicing.')
        args=argparse.Namespace(input=Path(self.prepared['path']),output=output,settings=profiles[:2],filaments=profiles[2:],embedded_profiles=True,preserve_placement=True,
                                plate=1,timeout=600,no_open=True)
        start=time.monotonic()
        result=self.shared.slice_file(self.app,args,runner=self.run_process,export_mode='gcode')
        if sha256(self.prepared['path'])!=self.prepared['sha256'] or any(sha256(item['path'])!=item['sha256'] for item in self.prepared['profiles']):
            raise ValueError('Prepared source or profiles changed during slicing.')
        bundle=self.root/'sliced.3mf'
        with zipfile.ZipFile(self.prepared['path']) as source,zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as destination:
            for entry in source.infolist():
                if entry.filename!='Metadata/project_settings.config':destination.writestr(entry,source.read(entry))
            destination.writestr('Metadata/project_settings.config',Path(result['native_settings']).read_bytes())
            destination.writestr('Metadata/plate_1.gcode',output.read_bytes())
        result.update(native_gcode=str(output),native_gcode_sha256=sha256(output),output=str(bundle),output_sha256=sha256(bundle),
            packaging='Controller core 3MF with editable source/profile and actual native G-code/effective settings; native graphical preview not certified.',
            setup=self.prepared,slicer_binary_sha256=self.binary_sha256,elapsed_seconds=round(time.monotonic()-start,3))
        result['inspection']=inspect(bundle,self.prepared['expected'],self.root/'toolpaths.json')['summary']
        result['inspection_path']=str(self.root/'toolpaths.json')
        self.manifest=result
        (self.root/'result.json').write_text(json.dumps(result,indent=2)+'\n')
        return result

    def reinspect(self):
        if not self.manifest or sha256(self.manifest['output'])!=self.manifest['output_sha256']:
            raise ValueError('Sliced bundle changed or was not produced by this run.')
        return inspect(self.manifest['output'],self.prepared['expected'])


def accessible_slicers():
    discovery=shared_slicer().discover()
    applications=[];unavailable=[]
    for app in discovery['applications']:
        try:
            path=Path(app.get('executable') or '')
            if not path.is_file() or not os.access(path,os.R_OK|os.X_OK):raise OSError('CLI executable is inaccessible.')
            with path.open('rb') as stream:
                if not stream.read(1):raise OSError('CLI executable is empty.')
            applications.append(app)
        except OSError as error:
            unavailable.append({'id':app['id'],'name':app['name'],'reason':str(error)})
    return {'applications':applications,'unavailable':unavailable,'warnings':discovery['warnings'],
            'scope':'Filesystem/permission accessibility; actual CLI capabilities are checked only for the selected installation.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--list-accessible',action='store_true')
    args=parser.parse_args()
    if not args.list_accessible:parser.error('Choose --list-accessible.')
    print(json.dumps(accessible_slicers(),indent=2))
