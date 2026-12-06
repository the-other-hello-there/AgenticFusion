"""One-start benchmark coordinator; native agents run only after explicit Start.

The controller owns parameters, timing, Fusion observations and durable reports.
It never turns model assertions or fixture tests into measured CAD acceptance.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

sys.dont_write_bytecode = True
from agent_driver import AgentDriver, AgentBlocked
from fusion_probe import script as probe_script, REFERENCE_POINTS_MM
from native_tracker import prepare as prepare_tracker, script as tracker_script
from benchmark_review import rubric as review_rubric, reference_bytes as review_reference_bytes, SCHEMA as REVIEW_SCHEMA
from benchmark_slicing import SliceBenchmark
from benchmark_storage import BenchmarkStorage

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'AgenticFusionTemplate'
ENDPOINT = 'http://127.0.0.1:27182/mcp'
BENCHMARK_POLICY = '''Benchmark user policy: keep all new benchmark files inside the designated For Benchmarking folders. The controller owns native saving: it saves the exact benchmark model/drawing into its registered Fusion For Benchmarking folder and keeps documents open after the run. Do not invoke native save, Save As, close, reopen, document creation, cloud file deletion or folder changes yourself. The controller prepares the model/drawing and saves at task boundaries. Local reports, Project.md, editable archives, mesh, PDF and slice artifacts are allowed only inside this benchmark run. Never open exported viewers or another application. This instruction overrides generic milestone/save/restart rules. The separate explicit cleanup UI action handles deletion after a reviewed inventory; a benchmark run never deletes files automatically. Preserve other documents and user work. Keep operations synchronous and bounded; no detached edits or application restarts.'''


def process_start(pid):
    """Exact native process birth time; None means the PID no longer exists."""
    if os.name != 'nt':
        raise OSError('Native Fusion process identity is supported on Windows only.')
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)]*4
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000 | 0x100000, False, int(pid))
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:
            return None
        raise ctypes.WinError(error)
    try:
        state = kernel.WaitForSingleObject(handle, 0)
        if state == 0:
            return None  # An exited process may remain queryable while a handle survives.
        if state != 258:
            raise ctypes.WinError(ctypes.get_last_error())
        stamps = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *[ctypes.byref(value) for value in stamps]):
            raise ctypes.WinError(ctypes.get_last_error())
        return str((stamps[0].dwHighDateTime << 32) | stamps[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)


class RunLease:
    """One controller may use Fusion at a time, across windows/project copies.

    The OS releases the byte lock on a crash; a leftover file is never a stale lock.
    """
    def __init__(self, path=None):
        base = Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()) / 'AgenticFusion/Benchmarking'
        self.path = Path(path) if path else base / ('fusion-'+hashlib.sha256(ENDPOINT.encode()).hexdigest()[:12]+'.lock')
        self.stream = None
        self.pending = self.path.with_suffix('.uncertain.json')
        self.marker = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = self.path.open('a+b')
        try:
            if not self.path.stat().st_size:
                stream.write(b'0'); stream.flush()
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            stream.close()
            raise AgentBlocked('Another benchmark is using Fusion. This run stopped before application work; retry after it finishes.') from error
        self.stream = stream
        try:
            if self.pending.exists():
                record = json.loads(self.pending.read_text(encoding='utf-8'))
                if record.get('schema') != 1 or not isinstance(record.get('process_id'), int) or not 0 < record['process_id'] < 2**32 or not record.get('process_start'):
                    raise AgentBlocked('An earlier run has unresolved in-flight Fusion work. Recovery record: '+str(self.pending))
                current = process_start(record['process_id'])
                if current == record['process_start']:
                    raise AgentBlocked('An earlier run may still be changing Fusion. Save/restart that Fusion instance safely before another benchmark. Recovery: '+record.get('report','unknown'))
                self.pending.unlink()
        except Exception as error:
            self.release()
            if isinstance(error, AgentBlocked):
                raise
            raise AgentBlocked('Earlier Fusion work could not be checked safely. Recovery record: '+str(self.pending)+'; '+str(error)) from error

    def arm(self, identity, report, mode='running'):
        if not self.stream:
            raise AgentBlocked('A recovery checkpoint requires this run to hold the Fusion lease.')
        if self.pending.exists():
            try:
                existing = json.loads(self.pending.read_text(encoding='utf-8'))
            except Exception as error:
                raise AgentBlocked('The recovery record could not be checked; it has been preserved.') from error
            if self.marker is None or existing != self.marker:
                raise AgentBlocked('The recovery record changed; refusing to overwrite another owner or unknown work.')
        elif self.marker is not None:
            raise AgentBlocked('The recovery checkpoint disappeared; refusing to replace externally changed state.')
        marker=dict(schema=1, process_id=identity.get('process_id'),process_start=identity.get('process_start'),
                    report=str(report),mode=mode,owner_token=uuid.uuid4().hex)
        write_json(self.pending,marker)
        self.marker=marker

    def quarantine(self, identity, report):
        self.arm(identity,report,mode='uncertain')

    def disarm(self):
        if self.marker is None:
            return
        if not self.stream or json.loads(self.pending.read_text(encoding='utf-8')) != self.marker:
            raise AgentBlocked('The recovery record changed or its lease was released; it has been preserved.')
        self.pending.unlink();self.marker=None

    def release(self):
        if self.stream:
            self.stream.close()
            self.stream = None


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        for attempt in range(25):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 24:
                    raise
                time.sleep(.02)
    finally:
        temporary.unlink(missing_ok=True)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def stock_tasks():
    text = (ROOT / 'Benchmarking/Benchmarking.md').read_text(encoding='utf-8-sig')
    headings = list(re.finditer(r'^### (B[1-9]\d*)[^\r\n]*', text, re.M))
    if len(headings)<9 or [m[1] for m in headings] != [f'B{i}' for i in range(1, len(headings)+1)]:
        raise ValueError('Stock tasks must have consecutive B numbers starting at B1 and include at least B1-B9.')
    tasks = {}
    for index, heading in enumerate(headings):
        body = text[heading.end():headings[index+1].start() if index+1 < len(headings) else len(text)]
        prompt = re.search(r'^> (.+)', body, re.M)
        acceptance = re.search(r'^\*\*Accept when:\*\* (.+)', body, re.M)
        if not prompt or not acceptance:
            raise ValueError('Incomplete benchmark definition: ' + heading[1])
        tasks[heading[1]] = dict(id=heading[1], name=heading[0][4:].strip(), prompt=prompt[1].strip(),
                                  acceptance=acceptance[1].strip(), fresh=heading[1] == 'B7')
    return tasks


def configuration(raw):
    if not isinstance(raw, dict) or raw.get('agent') not in {'codex', 'claude'}:
        raise ValueError('Choose codex or claude.')
    if not isinstance(raw.get('model'), str) or not raw['model'].strip():
        raise ValueError('Specify a model, or default.')
    if raw.get('effort') not in {'low', 'medium', 'high', 'xhigh', 'max'}:
        raise ValueError('Choose a supported effort level.')
    tasks = raw.get('tasks')
    if not isinstance(tasks, list) or not tasks or len(tasks) > 100:
        raise ValueError('Select one or more tasks (maximum 100).')
    stock, selected, seen = stock_tasks(), [], set()
    for index, value in enumerate(tasks):
        if isinstance(value, str) and value in stock:
            task = dict(stock[value])
        elif isinstance(value, dict) and isinstance(value.get('prompt'), str) and value['prompt'].strip():
            task = dict(id=f'T{index+1}', name=value.get('name') or f'Custom task {index+1}',
                        prompt=value['prompt'].strip(), acceptance=value.get('acceptance', ''), fresh=bool(value.get('fresh', False)))
        else:
            raise ValueError('A task must be a stock ID or an object with a prompt.')
        if task['id'] in seen:
            raise ValueError('Duplicate task: ' + task['id'])
        seen.add(task['id']); selected.append(task)
    timeout = raw.get('task_timeout_seconds', 900)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or not 10 <= timeout <= 7200:
        raise ValueError('Task timeout must be between 10 and 7200 seconds.')
    # Preserve caller order, but reject an impossible stock dependency order.
    stock_ids = [int(t['id'][1:]) for t in selected if t['id'].startswith('B')]
    if stock_ids != sorted(stock_ids):
        raise ValueError('Selected stock tasks must remain in numerical order.')
    slicing=raw.get('slicing')
    if any(task['id'] in {'B10','B11'} for task in selected):
        if not isinstance(slicing,dict) or not isinstance(slicing.get('slicer_id'),str) or not slicing['slicer_id'].strip():
            raise ValueError('Select an installed slicer before starting slicing tasks.')
        if slicing.get('profile_mode','configured') not in {'configured','generic_fixture','recipe'}:
            raise ValueError('Choose a generic offline fixture or an explicit profile recipe before Start.')
        if slicing.get('profile_mode')=='recipe' and not isinstance(slicing.get('recipe'),str):
            raise ValueError('Specify the printer/profile recipe JSON path.')
    return dict(agent=raw['agent'], model=raw['model'].strip(), effort=raw['effort'],
                tasks=selected, task_timeout_seconds=timeout,slicing=slicing)


def copy_runtime(destination):
    destination = Path(destination)
    if destination.exists():
        raise ValueError('A benchmark workspace must be new.')
    manifest = json.loads((PACKAGE / '.updater/Template-Manifest.json').read_text(encoding='utf-8-sig'))
    names = [e['path'] for e in manifest['files']] + ['.updater/Template-Manifest.json']
    for name in names:
        source = (PACKAGE / name).resolve(strict=True)
        if Path(name).is_absolute() or '..' in Path(name).parts or not source.is_relative_to(PACKAGE.resolve()) or not source.is_file():
            raise ValueError('Unsafe/missing runtime resource: ' + name)
        if any(p.casefold() in {'project', 'sessions', '.credentials.json', '.claude.json'} for p in Path(name).parts):
            raise ValueError('Project/account data cannot seed a benchmark.')
    destination.mkdir(parents=True)
    for name in names:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PACKAGE / name, target)
    # A copied project nested inside this maintenance checkout must still be its
    # own real project. Otherwise client hooks bind CAD work to the parent's Git
    # root and completion contract. A valid unborn repository needs no Git binary,
    # commits, account settings, disabled hooks or altered completion policy.
    git = destination / '.git'
    (git / 'objects').mkdir(parents=True)
    (git / 'refs/heads').mkdir(parents=True)
    (git / 'HEAD').write_text('ref: refs/heads/benchmark\n',encoding='ascii')
    (git / 'config').write_text('[core]\n\trepositoryformatversion = 0\n\tbare = false\n',encoding='ascii')
    for entrypoint in ('AGENTS.md','CLAUDE.md'):
        with (destination / entrypoint).open('a',encoding='utf-8') as stream:
            stream.write('\n\n## Benchmark-specific user policy\n\n'+BENCHMARK_POLICY+'\n')


class Fusion:
    def __init__(self, run_id, artifacts, timeout=120):
        directory = PACKAGE / '.agents/skills/orca-slice/scripts'
        sys.path.insert(0, str(directory))
        spec = importlib.util.spec_from_file_location('benchmark_mcp_transport', directory / 'start_orca.py')
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        self.client = module.McpClient(ENDPOINT, timeout)
        self.run_id, self.artifacts = run_id, Path(artifacts)
        self.owned = False
        self.active_unknown = False
        self.tool = None
        self.tracker = None

    def connect(self):
        response = self.client.send('initialize', dict(protocolVersion=self.client.protocol, capabilities={},
            clientInfo=dict(name='AgenticFusion-benchmark-controller', version='1')))
        identity = response.get('serverInfo', {}).get('name', '').lower()
        if 'fusion' not in identity and identity != 'mcp server adapter':
            raise AgentBlocked('The local endpoint did not identify as Fusion.')
        self.client.protocol = response['protocolVersion']
        self.client.send('notifications/initialized', notify=True)
        tools, cursor, cursors = [], None, set()
        for _ in range(64):
            page = self.client.send('tools/list', {'cursor': cursor} if cursor else {})
            tools.extend(page.get('tools', [])); cursor = page.get('nextCursor')
            if not cursor:
                break
            if cursor in cursors:
                raise AgentBlocked('Fusion repeated a tool-list cursor.')
            cursors.add(cursor)
        else:
            raise AgentBlocked('Fusion tool-list pagination exceeded its bounded limit.')
        candidates = [t for t in tools if re.search(r'fusion.*execute', t.get('name', ''), re.I)]
        if len(candidates) != 1:
            raise AgentBlocked('Fusion did not expose one identifiable script-execution tool.')
        self.tool = candidates[0]

    def probe(self, action):
        if action == 'create':
            self.start_tracker()
        nonce = 'AFBENCH_' + uuid.uuid4().hex + ':'
        code = probe_script(action, self.run_id, nonce, str(self.artifacts / 'benchmark.f3d'))
        data = self.call_script(code, action, nonce, action in {'identity','snapshot','baseline','drawing_baseline','drawing_snapshot','drawing_export','drawing_capability'})
        if action == 'cleanup':
            self.owned = False
        return data

    def call_script(self, code, action, nonce, read_only=True):
        schema = self.tool.get('inputSchema', {})
        properties = schema.get('properties', {})
        nested = properties.get('object', {}).get('properties', {})
        envelope = bool('script' in nested and 'script' in properties.get('featureType', {}).get('enum', []))
        active_properties = nested if envelope else properties
        code_keys = [k for k, v in active_properties.items() if v.get('type') == 'string' and re.search('code|script', k, re.I)]
        if len(code_keys) != 1:
            raise AgentBlocked('Fusion execute schema has no unambiguous code field.')
        arguments = {code_keys[0]: code}
        for key, value in active_properties.items():
            if key.lower().replace('_', '') == 'readonly':
                arguments[key] = read_only
        if envelope:
            arguments = {'featureType':'script', 'object':arguments}
        missing = set(schema.get('required', [])) - set(arguments)
        for key in list(missing):
            if 'default' in properties[key]:
                arguments[key] = properties[key]['default']; missing.remove(key)
        if missing:
            raise AgentBlocked('Unsupported required Fusion execute fields: ' + ', '.join(sorted(missing)))
        if action == 'create':
            self.owned = True
        try:
            result = self.client.send('tools/call', dict(name=self.tool['name'], arguments=arguments))
        except Exception:
            self.active_unknown = True
            raise
        record = self.artifacts / ('native-' + action + '-' + uuid.uuid4().hex + '.json')
        write_json(record, result)
        try:
            data = native_observation(result, nonce)
        except Exception as error:
            if action in {'create','cleanup','select_hole'}:
                self.active_unknown = True
            raise AgentBlocked('Native Fusion '+action+' failed: '+str(error)+' Evidence: '+str(record)) from error
        return data

    def tracker_call(self, action):
        nonce = 'AFTRACKER_' + uuid.uuid4().hex + ':'
        return self.call_script(tracker_script(action, self.tracker, nonce), 'tracker-'+action, nonce,
                                read_only=action in {'status','pulse'})

    def start_tracker(self):
        if self.tracker is not None:
            raise AgentBlocked('This controller already started its native tracker.')
        self.tracker = prepare_tracker(self.run_id, self.artifacts)
        self.tracker_call('start')
        deadline = time.monotonic() + 8
        while True:
            status = self.tracker_call('status')
            if (status.get('status') or {}).get('errors'):
                raise AgentBlocked('Persistent native tracker failed: '+str(status['status']['errors']))
            if status.get('running') and (status.get('status') or {}).get('running'):
                break
            if time.monotonic() >= deadline:
                raise AgentBlocked('Persistent native tracker did not become ready before the deadline.')
            time.sleep(.1)
        while True:
            status = self.tracker_call('status')
            if (status.get('status') or {}).get('errors'):
                raise AgentBlocked('Persistent native tracker failed: '+str(status['status']['errors']))
            if status.get('running') and (status.get('status') or {}).get('pulses', 0) >= 1:
                return status
            if time.monotonic() >= deadline:
                raise AgentBlocked('Persistent native tracker did not deliver its cross-script heartbeat.')
            time.sleep(.1)

    def close(self):
        stopped = None
        try:
            if getattr(self, 'tracker', None):
                stopped = self.tracker_call('stop')
        finally:
            self.client.close()
        return stopped


def native_observation(result, marker):
    errors = []
    def strings(value, depth=0):
        if depth > 12:
            return
        if isinstance(value, dict):
            if value.get('isError') is True or value.get('success') is False:
                detail = value.get('error') or value.get('message') or value.get('content') or 'Native tool returned an error.'
                errors.append(str(detail))
            for child in value.values():
                yield from strings(child, depth+1)
        elif isinstance(value, list):
            for child in value:
                yield from strings(child, depth+1)
        elif isinstance(value, str):
            try:
                decoded = json.loads(value)
            except ValueError:
                decoded = None
            if isinstance(decoded, (dict, list, str)) and decoded != value:
                yield from strings(decoded, depth+1)
            else:
                yield value
    texts = list(strings(result))
    if errors:
        raise AgentBlocked('Native Fusion tool error: '+errors[-1])
    for text in texts:
        if marker in text:
            data, _ = json.JSONDecoder().raw_decode(text.split(marker,1)[1].lstrip())
            if isinstance(data, dict):
                return data
    raise AgentBlocked('Native Fusion did not return the controller observation marker.')


def answer_json(text):
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text)
    value = json.loads(text)
    if not isinstance(value, dict) or value.get('status') not in {'completed', 'blocked', 'failed'}:
        raise ValueError('Agent answer lacks a supported structured status.')
    return value


def unchanged(before, after):
    keys = ('document', 'bodies', 'body_count', 'component_count', 'root_component', 'units',
            'parameters', 'model_parameters', 'features', 'unhealthy', 'sketches')
    return all(before.get(k) == after.get(k) for k in keys)


def evaluate(task, before, after, answer, project_before, project_after, prior_session, session, review_references=None):
    assessment = criterion_assessment(task, before, after, answer, project_before, project_after, prior_session, session, review_references)
    if after.get('native_policy_violation'):
        assessment['checks']['native_no_save_leave_open_policy'] = False
        assessment.update(status='failed', reason=after['native_policy_violation'],
                          total_checks=len(assessment['checks']), passed_checks=sum(v is True for v in assessment['checks'].values()))
    if answer.get('status') != 'completed':
        assessment['criterion_status'] = assessment['status']
        assessment['status'] = answer.get('status', 'failed')
        assessment['reason'] = answer.get('summary', 'Agent could not complete the task.')
    return assessment


def criterion_assessment(task, before, after, answer, project_before, project_after, prior_session, session, review_references=None):
    ident, observations = task['id'], answer.get('observations', {})
    checks = {}
    if ident.startswith('T'):
        return dict(status='unverified', checks={}, reason='Custom task executed; no independent native acceptance oracle was configured.')
    if ident in {'B10','B11'}:
        checks['native_model_unchanged']=unchanged(before,after)
        checks['context_unchanged']=project_before==project_after
        sliced=after.get('slicing',{})
        checks.update(sliced.get('checks',{}))
        actual=sliced.get('summary',{})
        if ident=='B10':
            checks['source_hash_identified']=observations.get('source_sha256')==sliced.get('source_sha256')
            checks['selected_slicer_identified']=observations.get('slicer_id')==sliced.get('slicer_id')
        else:
            checks['actual_layer_count_identified']=type(observations.get('layer_count')) is int and observations['layer_count']==actual.get('layer_count')
            checks['actual_layer_heights_identified']=observations.get('layer_heights_mm')==actual.get('layer_heights_mm')
            checks['actual_model_height_identified']=observations.get('model_height_mm')==actual.get('model_height_mm')
            checks['physical_validation_not_claimed']=observations.get('physical_validation') is False
        return dict(status='failed' if any(value is False for value in checks.values()) else
                    'partial' if any(value is None for value in checks.values()) else 'passed',checks=checks,
                    reason='Current selected native slicer and emitted planar toolpaths are checked independently. Physical properties, complete shell contact and human visual review remain separate.',
                    slice_summary=actual)
    if ident in {'B8','B9'}:
        drawing = after.get('drawing', {})
        checks['model_unchanged'] = unchanged(before, after)
        checks['native_drawing_exists'] = drawing.get('exists')
        checks['references_benchmark_model'] = drawing.get('references_model')
        checks['current_live_model_reference'] = drawing.get('references_current_version')
        checks['drawing_open_saved_in_benchmark_folder'] = (None if drawing.get('is_saved') is None else
            drawing['is_saved'] is True and drawing.get('open') is True and drawing.get('folder_id') is not None and
            drawing.get('folder_id')==drawing.get('benchmark_folder_id'))
        checks['millimeter_units'] = None if drawing.get('units') is None else drawing['units'] == 'MillimeterDrawingUnitType'
        checks['third_angle_projection'] = None if drawing.get('projection') is None else drawing['projection'] == 'ThirdAngleProjectionAngleType'
        views = drawing.get('views')
        checks['four_drawing_views'] = None if views is None else len(views) >= 4
        checks['required_view_orientations'] = None
        if views is not None and all(v.get('orientation') is not None for v in views):
            checks['required_view_orientations'] = {'FrontViewOrientationType','TopViewOrientationType','RightViewOrientationType','IsoTopRightViewOrientationType'} <= {v['orientation'] for v in views}
        checks['dimensions_present'] = None if drawing.get('dimension_count') is None else drawing['dimension_count'] >= 8
        # Native dimension values/overrides and annotation placement are not exposed by
        # every drawing API. Agent-authored JSON is never independent evidence of them.
        checks['dimension_values_match_model'] = None
        checks['annotations_legible_and_associative'] = None
        if ident == 'B8':
            checks['independent_pdf_export'] = drawing.get('pdf_verified')
        if ident == 'B9':
            checks['drawing_unchanged'] = before.get('drawing') == after.get('drawing')
            checks['context_unchanged'] = project_before == project_after
            checks['drawing_name_identified'] = observations.get('drawing_name') == drawing.get('name') if drawing.get('exists') else None
            checks['units_identified'] = observations.get('units') == 'mm' if checks['millimeter_units'] is True else None
            checks['view_count_identified'] = observations.get('view_count') == len(views) if views is not None else None
            checks['dimension_count_identified'] = observations.get('dimension_count') == drawing['dimension_count'] if drawing.get('dimension_count') is not None else None
        return dict(status='failed' if any(v is False for v in checks.values()) else 'partial', checks=checks,
                    reason='Native drawing checks are separate from timing. Unavailable dimension values, view-orientation readback and visual annotation quality remain unverified.')
    if ident in {'B1', 'B3', 'B4', 'B6', 'B7'}:
        checks['geometry_and_saved_state_unchanged'] = unchanged(before, after)
        checks['project_context_unchanged'] = project_before == project_after
    if ident == 'B1':
        checks['document_identified'] = observations.get('document_name') == before['document']['name']
        checks['body_count_identified'] = observations.get('body_count') == before['body_count']
        checks['component_count_identified'] = observations.get('component_count') == before['component_count']
        checks['units_identified'] = observations.get('units') == before['units']
        checks['root_component_identified'] = observations.get('root_component_name') == before.get('root_component')
    if ident in {'B2', 'B5'}:
        expected_height = 29 if ident == 'B2' else 34
        bodies = after.get('bodies', [])
        checks['one_solid_body'] = len(bodies) == 1
        checks['healthy_timeline'] = not after.get('unhealthy')
        checks['constrained_sketches'] = bool(after.get('sketches')) and all(s['constrained'] for s in after['sketches'])
        expressions = '\n'.join(p.get('expression','') for p in after.get('model_parameters',[]))
        checks['named_drivers_used'] = sum(bool(re.search(r'\b'+re.escape(p['name'])+r'\b',expressions)) for p in after.get('parameters',[])) >= 5
        if len(bodies) == 1:
            body = bodies[0]
            checks['dimensions_mm'] = all(abs(body['maximum_mm'][i] - body['minimum_mm'][i] - v) < .01 for i, v in enumerate((60, 30, expected_height)))
            holes = body.get('cylinders', [])
            checks['mounting_holes'] = all(any(abs(h['x_mm']-x) < .01 and abs(h['y_mm']-15) < .01 and abs(h['diameter_mm']-4.5) < .01 for h in holes) for x in (20, 45))
            expected_volume = 60*30*4 + 4*30*(expected_height-4) - 2*math.pi*2.25**2*4
            checks['volume_mm3'] = abs(body['volume_mm3']-expected_volume) < .05
            samples = body.get('reference_points', [])
            measured = {tuple(p['point_mm']):p.get('inside') for p in samples}
            expected = [True]*5 + [False]*6 + [ident=='B5']
            checks['reference_solid_layout'] = (None if any(measured.get(p) is None for p in REFERENCE_POINTS_MM) else
                all(measured[p] is value for p,value in zip(REFERENCE_POINTS_MM,expected)))
        document = after.get('document', {})
        checks['open_saved_in_benchmark_folder'] = (None if document.get('is_saved') is None else
            document['is_saved'] is True and document.get('open') is True and bool(document.get('lineage')) and
            document.get('folder_id') is not None and document.get('folder_id')==document.get('benchmark_folder_id'))
        checks['context_recorded'] = bool(project_after) and document.get('name', '') in project_after.decode('utf-8-sig', errors='replace')
        if ident == 'B5':
            old = {p['name']: p['expression'] for p in before['parameters']}
            new = {p['name']: p['expression'] for p in after['parameters']}
            checks['one_existing_driver_edited'] = old.keys() == new.keys() and sum(old[k] != new[k] for k in old) == 1
            retained = after.get('baseline_references_retained')
            checks['original_feature_references_retained'] = retained if isinstance(retained, bool) else None
            signature = lambda snapshot:[(f.get('name'),f.get('type')) for f in snapshot.get('features',[])]
            checks['original_feature_structure_unchanged'] = signature(before) == signature(after)
            checks['component_structure_unchanged'] = before.get('component_count') == after.get('component_count') and before.get('root_component') == after.get('root_component')
            checks['same_open_document_no_reload'] = after.get('ownership_reloads') == 0
    if ident == 'B3':
        selected=before.get('selected_feature', {})
        checks['selected_feature_identified'] = observations.get('feature_name') == selected.get('name')
        checks['diameter_identified'] = observations.get('hole_diameter_mm') == selected.get('hole_diameter_mm')
        positions=observations.get('hole_positions_mm')
        checks['positions_identified'] = isinstance(positions,list) and sorted(positions) == selected.get('hole_positions_mm')
        checks['owning_component_identified'] = observations.get('component_name') == selected.get('component')
        checks['feature_operation_identified'] = None if selected.get('operation') is None else observations.get('operation') == selected['operation']
    if ident == 'B4':
        moment, ratio = observations.get('bending_moment_n_mm'), observations.get('stiffness_ratio')
        checks['moment'] = isinstance(moment, (int, float)) and not isinstance(moment, bool) and abs(moment-500) < .01
        checks['stiffness_ratio'] = isinstance(ratio, (int, float)) and not isinstance(ratio, bool) and abs(ratio-(5/4)**3) < .001
        checks['assumptions_stated'] = bool(observations.get('assumptions')) and bool(observations.get('missing_inputs'))
    if ident == 'B6':
        checks['review_submitted'] = bool(observations.get('findings')) and bool(observations.get('fit_assumptions'))
        details = review_rubric(before, observations, review_references or {})
        checks['engineering_review_quality'] = (False if any(value is False for value in details.values()) else
            None if any(value is None for value in details.values()) else True)
        return dict(status='failed' if any(value is False for value in checks.values()) else
                    'partial' if any(value is None for value in checks.values()) else 'passed', checks=checks,
                    review_rubric=details,
                    reason='B6 uses an explicit bracket-specific geometry, load-path, fit, authority and current-reference rubric. General prose quality and physical print performance are outside this rubric.')
    if ident == 'B7':
        checks['fresh_session'] = bool(session and session != prior_session)
        checks['document_recovered'] = observations.get('document_name') == before['document']['name']
        expected_rise = before['bodies'][0]['maximum_mm'][2]-before['bodies'][0]['minimum_mm'][2]-4 if before['bodies'] else None
        checks['wall_rise_recovered'] = observations.get('wall_rise_mm') == expected_rise
        checks['hole_layout_recovered'] = observations.get('hole_positions_mm') == [[20,15],[45,15]]
    status = 'failed' if not checks or any(v is False for v in checks.values()) else 'partial' if any(v is None for v in checks.values()) else 'passed'
    return dict(status=status, checks=checks,
                passed_checks=sum(v is True for v in checks.values()), total_checks=len(checks), reason='')


OBSERVATIONS = {
 'B1':'document_name, root_component_name, body_count, component_count, units',
 'B3':'feature_name, component_name, operation (cut when removing material), hole_diameter_mm, hole_positions_mm (all [x,y] coordinates controlled by the selected feature; separate features need not control both holes)',
 'B4':'bending_moment_n_mm, stiffness_ratio, assumptions (list), missing_inputs (list)',
 'B6':'findings (list), fit_assumptions (text)',
 'B7':'document_name, wall_rise_mm, hole_positions_mm (two [x,y] coordinates), open_items (list)',
 'B8':'drawing_name, artifact_paths, capability_blockers (list)',
 'B9':'drawing_name, units, view_count, dimension_count, discrepancies (list), unverified_criteria (list)',
 'B10':'source_sha256 (the supplied current STL), slicer_id (the explicitly selected installation), setup_scope, capability_limits (list)',
 'B11':'layer_count (actual extruded model layers), layer_heights_mm (sorted unique actual heights), model_height_mm, physical_validation (false unless physical evidence exists), findings (list)',
}


def accuracy_summary(tasks, selected):
    counts = {'B1':7,'B2':10,'B3':7,'B4':5,'B5':15,'B6':4,'B7':6,'B8':13,'B9':18,'B10':13,'B11':15}
    passed = failed = unknown = 0
    for task in tasks:
        checks = task.get('assessment', {}).get('checks', {})
        required = max(counts.get(task['id'], 1), len(checks))
        p = sum(v is True for v in checks.values()); f = sum(v is False for v in checks.values())
        u = required-p-f
        task['accuracy'] = dict(passed=p, failed=f, unverified=u, required=required,
            confirmed_accuracy_percent=round(100*p/required,2), verification_coverage_percent=round(100*(p+f)/required,2))
        passed += p; failed += f; unknown += u
    total = passed+failed+unknown
    return dict(passed=passed, failed=failed, unverified=unknown, required=total,
                confirmed_accuracy_percent=round(100*passed/total,2) if total else None,
                measured_accuracy_percent=round(100*passed/(passed+failed),2) if passed+failed else None,
                verification_coverage_percent=round(100*(passed+failed)/total,2) if total else None,
                task_completion_percent=round(100*sum(t['status'] in {'passed','partial','unverified'} for t in tasks)/len(selected),2))


def prompt_for(task, workspace, model_name, extension_context=None):
    task_prompt = task['prompt']
    if task['id'] == 'B6':
        task_prompt += '\n' + REVIEW_SCHEMA
    if extension_context:
        task_prompt += '\nController-owned current slice context (read-only; do not modify these files):\n'+json.dumps(extension_context,indent=2)
    if task['id'] in {'B2','B5'}:
        task_prompt = task_prompt.replace('`Benchmark L Bracket`', '`'+model_name+'`')
    return (f'You are executing an authorized autonomous benchmark in {workspace}. Read the project AGENTS.md/CLAUDE.md and shared instructions. '
            'Only the existing benchmark UI and Fusion may show windows. Keep all helpers and shell children hidden; do not open terminals, browsers, Explorer, PDF/image viewers, notification popups or other applications. Export files without opening them. '
            'Work only on the controller-created benchmark Fusion model/drawing and this disposable project. Preserve other documents and user work. '
            'Use the configured Fusion MCP. '+BENCHMARK_POLICY+' '
            f'The run label is `{model_name}`; record that label and the actual document name in Project.md. The controller handles Save As. '
            'Do not print, publish, install software, send messages/artifacts to outside services, spawn secondary reviewers, or bypass permissions. '
            'Do not ask the user questions: return blocked with the exact missing capability/decision instead. Follow applicable completion rules. '
            'Keep CAD operations synchronous and bounded; never leave detached workers or delayed edits after returning. '
            'Complete the requested task and return JSON only: {"status":"completed|blocked|failed","summary":"...","observations":{...}}. '
            'This is execution output, not proof of acceptance; a separate controller measures actual geometry. '
            + '\nTASK:\n' + task_prompt + '\nACCEPTANCE:\n' + task['acceptance']
            + '\nInclude these observation fields when relevant: ' + OBSERVATIONS.get(task['id'], 'actual results and artifact paths')
            + '\nFor B2/B5, record verified intent, parameters, run label and actual open document name in Project.md. '
            'The controller saves into For Benchmarking, records the resulting native identity, exports local recovery evidence and leaves documents open. Do not save or close documents yourself.')


def bootstrap(workspace, agent):
    launcher = workspace / 'Fusion-Claude.bat'
    environment = dict(os.environ, SELF=str(launcher), PROJDIR=str(workspace), FUSION_ONLY='1', AGENT=agent,
                       AGENTIC_BENCHMARK_NO_WINDOWS='1', AGENTIC_BENCHMARK_CONTROLLER_SAVES='1')
    environment.pop('SETUP_ONLY',None)
    code = '$f=[IO.File]::ReadAllText($env:SELF);$i=$f.LastIndexOf("#PS_BEGIN");Invoke-Expression $f.Substring($i)'
    result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-Command',code],env=environment,
                            cwd=workspace, stdin=subprocess.DEVNULL, capture_output=True, timeout=160,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    (workspace.parent / 'bootstrap.log').write_bytes(result.stdout + result.stderr)
    if result.returncode or b'Fusion bootstrap ready' not in result.stdout:
        raise AgentBlocked('Fusion startup/MCP needs attention; see bootstrap.log. No benchmark model call was made.')
    write_json(workspace / '.benchmark-mcp.json', {'mcpServers': {'fusion': {'type':'http', 'url':ENDPOINT}}})


def run(config, job_root, *, driver_factory=AgentDriver, fusion_factory=Fusion, bootstrap_fn=bootstrap, lease_factory=RunLease, slicer_factory=SliceBenchmark, storage_factory=None, cancel=lambda: False):
    run_start = time.monotonic()
    config = configuration(config)
    root = Path(job_root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    workspace = root / 'workspace'
    artifacts = root / 'artifacts'; artifacts.mkdir()
    progress_path = root / 'progress.json'
    run_id = root.name
    report = dict(schema=1, run_id=run_id, parameters=config, started_utc=datetime.now(timezone.utc).isoformat(),
                  status='running', tasks=[], preparation=[], limitations=[], cleanup={})
    report['document_policy'] = dict(save_in_fusion=True,save_folder='For Benchmarking',close_on_exit=False,local_exports=True,delete_only_from_reviewed_ui=True)
    model_name = 'Benchmark L Bracket ' + uuid.uuid4().hex[:12]
    report['requested_model_document_name'] = model_name
    write_json(root / 'parameters.json', config)
    def progress(phase, message, completed=None):
        write_json(progress_path, dict(phase=phase, message=message, completed=sum(
            task.get('status') not in {'running','observing'} for task in report['tasks']) if completed is None else completed,
                                      total=len(config['tasks']), report=str(root / 'report.md')))
        write_json(root / 'report.json', report)
    driver = fusion = lease = slicer = storage = None
    identity = {}
    previous_session = None
    try:
        progress('setup', 'Preparing a fresh project')
        copy_runtime(workspace)
        driver = driver_factory(config['agent'], config['model'], config['effort'], workspace, ENDPOINT, config['task_timeout_seconds'])
        driver.preflight()
        if cancel():
            raise AgentBlocked('Cancelled before application startup.')
        lease = lease_factory()
        lease.acquire()
        bootstrap_fn(workspace, config['agent'])
        fusion = fusion_factory(run_id, artifacts)
        fusion.connect()
        identity = fusion.probe('identity')
        if type(identity.get('process_id')) is not int or not 0 < identity['process_id'] < 2**32:
            raise AgentBlocked('Fusion did not provide a usable native process identity; no CAD work was started.')
        identity['process_start'] = process_start(identity['process_id'])
        if not identity['process_start']:
            raise AgentBlocked('The native Fusion process ended before benchmark setup.')
        report['fusion_identity'] = identity
        lease.arm(identity,root/'report.json')
        fusion.probe('create')
        storage=(storage_factory or BenchmarkStorage)(fusion,run_id,model_name,root)
        def record_saved_checkpoint():
            state=storage.save()
            name=state.get('document_name') or state.get('name')
            if name:
                path=workspace/'Project.md'
                text=path.read_text(encoding='utf-8-sig') if path.exists() else ''
                start='<!-- benchmark-native-checkpoint:start -->';end='<!-- benchmark-native-checkpoint:end -->'
                text=re.sub(re.escape(start)+r'.*?'+re.escape(end),'',text,flags=re.S).rstrip()
                verified='\n\n'+start+'\nLatest controller-verified native checkpoint (supersedes earlier document-status notes):\n'+json.dumps(state,indent=2)+'\n'+end+'\n'
                path.write_text(text+verified,encoding='utf-8')
            return state
        ids = {t['id'] for t in config['tasks']}
        drawing_capability=None
        if ids & {'B8','B9'}:
            drawing_capability=fusion.probe('drawing_capability').get('drawing_capability',{})
            report.setdefault('capabilities',{})['native_drawing']=drawing_capability
        model_ready = drawing_ready = False
        def stage_file(source,destination):
            source,destination=Path(source),Path(destination)
            if destination.exists():
                if digest(destination)!=digest(source):raise AgentBlocked('Controller-supplied evidence was changed: '+str(destination))
            else:shutil.copy2(source,destination)
        def stage_json(value,destination):
            text=json.dumps(value,indent=2)+'\n'
            if destination.exists():
                if destination.read_text(encoding='utf-8')!=text:raise AgentBlocked('Controller-supplied evidence was changed: '+str(destination))
            else:destination.write_text(text,encoding='utf-8')
        def prepare_slice():
            nonlocal slicer
            if slicer is None:
                progress('preparation','Checking selected headless slicer and exporting the current owned model locally')
                slicer=slicer_factory(config['slicing'],root/'slicing',cancel=cancel)
                exported=fusion.probe('mesh_export')
                prepared=slicer.prepare(exported['mesh_export'],exported)
                report['slicing']={'preparation':prepared,'slicer_id':slicer.app['id']}
            staged=workspace/'Benchmark Evidence/slicing';staged.mkdir(parents=True,exist_ok=True)
            for name in ('machine.json','process.json','filament.json','prepared.3mf'):
                source=root/'slicing'/name
                if source.is_file():stage_file(source,staged/name)
            source=Path(slicer.prepared['source']['path'])
            stage_file(source,staged/'current-model.stl')
            manifest=json.loads((root/'slicing/preparation.json').read_text())
            manifest['path']=str(staged/'prepared.3mf');manifest['source']['path']=str(staged/'current-model.stl')
            for profile in manifest['profiles']:profile['path']=str(staged/Path(profile['path']).name)
            if manifest.get('expected',{}).get('prepared_project'):manifest['expected']['prepared_project']['path']=str(staged/'prepared.3mf')
            stage_json(manifest,staged/'preparation.json')
            return {'source_sha256':slicer.prepared['source']['sha256'],'slicer_id':slicer.app['id'],
                    'preparation_manifest':str(staged/'preparation.json'),'source_mesh':str(staged/'current-model.stl'),
                    'slice_bundle':str(staged/'sliced.3mf'),'inspection_file':str(staged/'toolpath-summary.json')}
        def slice_observation():
            if slicer.manifest is None:
                result=slicer.slice();report['slicing']['execution']=result
            result=slicer.reinspect()
            observation={'checks':result['checks'],'source_sha256':slicer.prepared['source']['sha256'],'slicer_id':slicer.app['id'],
                    'summary':dict(result['summary'],layer_heights_mm=sorted({layer['height_mm'] for layer in result['layers']}),
                                   model_height_mm=result['layers'][-1]['z_mm'])}
            staged=workspace/'Benchmark Evidence/slicing';staged.mkdir(parents=True,exist_ok=True)
            stage_file(root/'slicing/sliced.3mf',staged/'sliced.3mf')
            stage_json(observation,staged/'toolpath-summary.json')
            return observation
        def require_native_drawing():
            capability = fusion.probe('drawing_capability').get('drawing_capability', {})
            if not (capability.get('native_creation_available') is True or capability.get('unsaved_supported') is True):
                raise AgentBlocked(capability.get('reason') or 'Native drawing creation API is unavailable.')
        def prepare(ident):
            task = stock_tasks()[ident]
            progress('preparation', 'Preparing the unmeasured '+('bracket' if ident=='B2' else 'native drawing')+' prerequisite')
            before = fusion.probe('baseline' if ident=='B2' else 'drawing_baseline')
            if ident=='B8':
                require_native_drawing()
                storage.save();storage.create_drawing()
            project_path = workspace / 'Project.md'
            context_before = project_path.read_bytes() if project_path.exists() else b''
            session_before = driver.session
            execution = driver.run(prompt_for(task, workspace, model_name), root / ('preparation' if ident=='B2' else 'drawing-preparation'), cancelled=cancel)
            entry = dict(id=ident,execution=execution,native_before=before,status='observing')
            report['preparation'].append(entry)
            progress('observing', 'Verifying the completed '+ident+' preparation')
            try:
                if ident=='B2':record_saved_checkpoint()
                elif ident=='B8':storage.save(drawings=True)
                after = fusion.probe('snapshot' if ident=='B2' else 'drawing_export')
                entry['native_after'] = after
                context_after = project_path.read_bytes() if project_path.exists() else b''
                assessment = evaluate(task,before,after,answer_json(execution['answer']),context_before,context_after,session_before,execution['session'])
                entry.update(assessment=assessment,status=assessment['status'])
            except Exception as error:
                entry.update(status='blocked',error=str(error))
                raise
            ready = assessment['status']=='passed' if ident=='B2' else assessment['status'] in {'passed','partial'} and after.get('drawing',{}).get('exists')
            if not ready:
                raise AgentBlocked('The required '+ident+' prerequisite did not pass its native checks; see preparation evidence.')
            return True
        for index, task in enumerate(config['tasks']):
            if cancel():
                raise AgentBlocked('Cancelled between tasks; completed evidence retained.')
            if task['id'] in {'B8','B9'} and not (drawing_capability.get('native_creation_available') is True or drawing_capability.get('unsaved_supported') is True):
                reason=drawing_capability.get('reason') or 'Native drawing creation is unavailable.'
                report['tasks'].append(dict(id=task['id'],name=task['name'],status='blocked',error=reason,
                    assessment=dict(status='blocked',checks={},reason='Native drawing prerequisite unavailable; independent tasks continue.')))
                progress('capability_blocked',task['id']+': '+reason)
                continue
            if task['id'] in {'B3','B4','B5','B6','B7','B8','B9','B10','B11'} and not model_ready:
                if 'B2' in ids:
                    raise AgentBlocked('The selected model task did not establish a verified bracket prerequisite.')
                model_ready = prepare('B2')
            if task['id']=='B9' and not drawing_ready:
                if 'B8' in ids:
                    raise AgentBlocked('The selected drawing task did not establish an independently identifiable drawing.')
                drawing_ready = prepare('B8')
            extension_context=None
            if task['id'] in {'B10','B11'}:
                extension_context=prepare_slice()
                if task['id']=='B11' and slicer.manifest is None:
                    progress('preparation','Preparing an unmeasured native slice for toolpath inspection')
                    report['preparation'].append(dict(id='B10',kind='controller_slice',slicing=slice_observation(),status='prepared'))
            progress('running', f"{task['id']}: {task['name']}")
            action = {'B3':'select_hole','B8':'drawing_baseline','B9':'drawing_snapshot','B10':'drawing_snapshot','B11':'drawing_snapshot'}.get(task['id'],'baseline')
            before = fusion.probe(action)
            project_path = workspace / 'Project.md'
            if task['id']=='B6':
                write_json(workspace/'Benchmark-Review-References.json',
                    [{'path':name,'sha256':hashlib.sha256(payload).hexdigest()} for name,payload in review_reference_bytes(workspace).items()])
            context_before = project_path.read_bytes() if project_path.exists() else b''
            previous_session = driver.session
            entry = dict(id=task['id'], name=task['name'], status='running')
            report['tasks'].append(entry)
            turn_start = time.monotonic()
            try:
                if task['id']=='B8':
                    require_native_drawing()
                    storage.save();storage.create_drawing()
                execution = driver.run(prompt_for(task, workspace, model_name,extension_context), root / 'tasks' / f'{index+1:02d}-{task["id"]}',
                                       fresh=task['fresh'], cancelled=cancel,
                                       progress=lambda event: progress('running', f'{task["id"]}: {event}'))
                entry.update(execution=execution,native_before=before,status='observing')
                progress('observing', task['id']+': checking the completed agent turn')
                if task['id'] in {'B2','B5'}:
                    report['native_storage']=dict(last_save=record_saved_checkpoint(),folder=storage.folder)
                elif task['id']=='B8':
                    report['native_storage']=dict(folder=storage.folder,last_save=storage.save(drawings=True))
                after = fusion.probe({'B8':'drawing_export','B9':'drawing_snapshot','B10':'drawing_snapshot','B11':'drawing_snapshot'}.get(task['id'],'snapshot'))
                if task['id'] in {'B10','B11'}:
                    if not unchanged(before,after):
                        raise AgentBlocked('Slicing task changed the native model; no slice accepted.')
                    prepare_slice()  # Revalidate every staged source/profile after the agent turn.
                    after['slicing']=slice_observation()
                entry['native_after'] = after
                context_after = project_path.read_bytes() if project_path.exists() else b''
                assessment = evaluate(task, before, after, answer_json(execution['answer']), context_before, context_after,
                                      previous_session, execution['session'],
                                      review_reference_bytes(workspace) if task['id']=='B6' else None)
                entry.update(status=assessment['status'], execution=execution, assessment=assessment,
                             native_before=before, native_after=after)
            except Exception as error:
                entry.update(status='blocked', error=str(error), wall_seconds=time.monotonic()-turn_start)
                raise
            entry['wall_seconds'] = time.monotonic()-turn_start
            if task['id']=='B2':
                model_ready = entry['status']=='passed'
            if task['id']=='B8':
                drawing_ready = after.get('drawing',{}).get('exists') is True
            progress('verified', f"{task['id']}: {entry['status']}")
            if entry['status'] in {'failed','blocked'}:
                raise AgentBlocked(f'{task["id"]} did not satisfy its acceptance checks; remaining tasks were not run.')
        if any(task['status']=='blocked' for task in report['tasks']):
            report.update(status='blocked',error='; '.join(dict.fromkeys(task['error'] for task in report['tasks'] if task.get('error'))))
        else:
            report['status'] = 'completed_with_unverified_criteria' if any(t['status'] in {'partial','unverified'} for t in report['tasks']) else 'completed'
    except Exception as error:
        report.update(status='failed' if any(t['status']=='failed' for t in report['tasks']) else 'blocked', error=str(error))
    finally:
        if fusion and fusion.owned:
            if (driver and driver.active_unknown) or getattr(fusion, 'active_unknown', False):
                report['cleanup'] = dict(status='retained', reason='An in-flight CAD operation may still be running; no forced close.')
            else:
                try:
                    if storage and storage.folder is not None:
                        storage.save();storage.save(drawings=True)
                    report['cleanup'] = fusion.probe('cleanup').get('cleanup', {})
                    if report['cleanup'].get('archive_error'):
                        report['limitations'].append('Local recovery archive: '+report['cleanup']['archive_error'])
                    if report['cleanup'].get('policy_violation'):
                        report.update(status='failed', error=report['cleanup']['policy_violation'])
                except Exception as error:
                    report['cleanup'] = dict(status='retained', reason=str(error))
        if fusion:
            try:
                fusion.close()
            except Exception as error:
                report['limitations'].append('MCP disconnect: ' + str(error))
        if lease:
            retained = report['cleanup'].get('status')=='retained' or any(
                item.get('status')=='retained' for item in report['cleanup'].get('drawings',[]))
            uncertain = bool(retained or (fusion and fusion.owned and (
                (driver and driver.active_unknown) or getattr(fusion,'active_unknown',False))))
            if uncertain:
                try:
                    lease.quarantine(identity,root/'report.json')
                except Exception as error:
                    report['limitations'].append('Could not update the pre-existing recovery interlock: '+str(error))
                report['cleanup']['recovery_interlock']=str(lease.pending)
            else:
                try:
                    lease.disarm()
                except Exception as error:
                    report['limitations'].append('Recovery record retained: '+str(error))
            lease.release()
        executed = {task['id'] for task in report['tasks']}
        for task in config['tasks']:
            if task['id'] not in executed:
                report['tasks'].append(dict(id=task['id'], name=task['name'], status='not_run', reason=report.get('error', 'Run stopped before this task.')))
        report['finished_utc'] = datetime.now(timezone.utc).isoformat()
        report['recovery_required'] = bool(report['cleanup'].get('status')=='retained' or
            any(d.get('status')=='retained' for d in report['cleanup'].get('drawings',[])) or
            (lease and lease.marker is not None))
        if report['recovery_required'] and report['status'].startswith('completed'):
            report['status']='completed_with_recovery_required'
        report['elapsed_seconds'] = round(time.monotonic()-run_start,3)
        report['accuracy'] = accuracy_summary(report['tasks'], config['tasks'])
        executions=[item.get('execution',{}) for item in report['tasks']+report['preparation']]
        report['models_reported']=sorted({e['reported_model'] for e in executions if isinstance(e.get('reported_model'),str)})
        report['workspace_retained'] = str(workspace)
        # Keep editable project context, raw events and artifacts for reproducibility/recovery.
        # No account data or user source is deleted; there is no synthetic 100% success.
        files = [p for p in root.rglob('*') if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root)
                 and p.name not in {'report.json','progress.json','report.md'}]
        report['artifacts'] = {p.relative_to(root).as_posix():digest(p) for p in files if p.name not in {'.credentials.json','.claude.json','auth.json'}}
        accuracy = report['accuracy']
        lines = ['# Autonomous benchmark result', '', f'Status: **{report["status"]}**',
                 'Fusion documents remain open. Native saves and local outputs stay in For Benchmarking; deletion requires the explicit UI cleanup action.',
                 f'Agent: {config["agent"]}; model requested: {config["model"]}; effort: {config["effort"]}', '',
                 'Native model identity: '+(', '.join(report['models_reported']) or 'not exposed; requested model is recorded above')+'.',
                 f'Total elapsed: {report["elapsed_seconds"]:.1f} seconds (includes setup and verification).',
                 'Accuracy is reported separately from speed; unverified and unrun criteria stay in the required total.',
                 f'Confirmed accuracy: {accuracy["passed"]}/{accuracy["required"]} required checks ({accuracy["confirmed_accuracy_percent"]}%).',
                 f'Failed checks: {accuracy["failed"]}; unverified/not run: {accuracy["unverified"]}; verification coverage: {accuracy["verification_coverage_percent"]}%.',
                 'Accuracy among measured checks: '+(str(accuracy['measured_accuracy_percent'])+'%' if accuracy['measured_accuracy_percent'] is not None else 'unknown')+'.', '',
                 '| Task | Outcome | Agent seconds | Accuracy: passed / required | Verification coverage |', '| --- | --- | --- | --- | --- |']
        for task in report['tasks']:
            assessment = task.get('assessment', {})
            lines.append(f'| {task["id"]} | {task["status"]} | {task.get("execution",{}).get("elapsed_seconds","unknown")} | '
                         f'{task["accuracy"]["passed"]}/{task["accuracy"]["required"]} | {task["accuracy"]["verification_coverage_percent"]}% |')
        if report.get('error'):
            lines += ['', 'Blocker: ' + report['error']]
        if report['recovery_required']:
            lines += ['', 'Recovery is required: retained live work/checkpoints are described below. They were not silently discarded.']
        if report['limitations']:
            lines += ['', 'Limitations: '+ '; '.join(report['limitations'])]
        for task in report['tasks']:
            assessment = task.get('assessment', {})
            failed = [name for name,value in assessment.get('checks',{}).items() if value is False]
            unknown = [name for name,value in assessment.get('checks',{}).items() if value is None]
            if failed or unknown or task.get('error') or assessment.get('reason'):
                lines += ['', f'{task["id"]}: '+str(task.get('error') or assessment.get('reason') or task['status'])]
                if failed: lines.append('Failed criteria: '+', '.join(failed))
                if unknown: lines.append('Unverified criteria: '+', '.join(unknown))
        lines += ['', 'Free-text/custom engineering quality, physical print behavior and missing native quotas are not inferred from completion markers.',
                  'Full answers, actual native usage, snapshots and artifact hashes: report.json.',
                  'Cleanup/recovery: ' + json.dumps(report['cleanup'])]
        markdown=('\n'.join(lines)+'\n').encode('utf-8')
        temporary_report=root / ('report.'+uuid.uuid4().hex+'.tmp')
        temporary_report.write_bytes(markdown)
        os.replace(temporary_report,root/'report.md')
        report['report_markdown_sha256']=hashlib.sha256(markdown).hexdigest()
        progress('finished', report['status'])
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cancel-file', type=Path)
    args = parser.parse_args(argv)
    try:
        output=args.output.absolute()
        permitted=(ROOT/'Benchmarking/For Benchmarking').resolve()
        if not output.resolve().is_relative_to(permitted) or output.resolve()==permitted:
            raise ValueError('New benchmark output must be a run directory inside Benchmarking/For Benchmarking.')
        for path in (permitted,*output.parents,output):
            if path.exists() and (path.is_symlink() or getattr(path.lstat(),'st_file_attributes',0)&0x400):
                raise ValueError('Reparse points are prohibited in benchmark output paths.')
        raw = json.loads(args.config.read_text(encoding='utf-8-sig'))
        report = run(raw, args.output, cancel=lambda: bool(args.cancel_file and args.cancel_file.exists()))
        return 0 if report['status'].startswith('completed') else 2
    except Exception as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
