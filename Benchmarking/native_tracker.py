"""Prepare an isolated, non-startup Fusion add-in and its bounded control scripts."""
import hashlib
import json
import re
from pathlib import Path
import uuid


def prepare(run_id, artifacts):
    name = 'AFBenchmarkTracker_' + uuid.uuid4().hex
    directory = Path(artifacts).resolve() / name
    directory.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).with_name('fusion_tracker_addin.py').read_bytes()
    options = dict(run_id=run_id, event_id=name, script_id=str(uuid.uuid4()), source_sha256=hashlib.sha256(source).hexdigest())
    (directory / (name + '.py')).write_bytes(source)
    (directory / 'tracker.json').write_text(json.dumps(options), encoding='utf-8')
    manifest = dict(autodeskProduct='Fusion360', type='addin', id=options['script_id'], author='AgenticFusion benchmark',
                    description={'': 'Temporary benchmark document ownership tracker'}, version='1.0.0', runOnStartup=False,
                    supportedOS='windows', editEnabled=False)
    (directory / (name + '.manifest')).write_text(json.dumps(manifest), encoding='utf-8')
    return dict(options, directory=str(directory))


def script(action, options, marker):
    template = '''import json
def run(_context=None):
    import adsk.core, sys
    options=json.loads(OPTIONS)
    app=adsk.core.Application.get()
    item=app.scripts.itemByPath(options['directory'])
    if ACTION=='start' and not item:
        item=app.scripts.addExisting(options['directory'])
    if not item or item.id.strip('{}').lower()!=options['script_id'].lower() or not item.isAddIn:
        raise RuntimeError('The exact controller-owned native tracker is unavailable.')
    state=sys.modules.get('_agentic_fusion_benchmark_state')
    status=getattr(state,'trackers',{}).get(options['run_id']) if state else None
    if ACTION=='start':
        item.isRunOnStartup=False
        if not item.run(False):raise RuntimeError('Native tracker did not start.')
    elif ACTION=='stop':
        if options['run_id'] in getattr(state,'documents',{}):
            print(MARKER+json.dumps({'retained':True,'status':status}))
            return
        if item.isRunning and not item.stop():raise RuntimeError('Native tracker did not stop.')
        if status and status.get('detach_failed'):raise RuntimeError('Native tracker subscriptions did not detach.')
        if item.isRunning or not item.unlink():raise RuntimeError('Native tracker did not unlink.')
        if state and options['run_id'] in getattr(state,'trackers',{}):
            del state.trackers[options['run_id']]
    if status and status.get('source_sha256')!=options['source_sha256']:
        raise RuntimeError('Native tracker source identity changed.')
    print(MARKER+json.dumps({'running':bool(item.isRunning), 'status':status}))
'''
    values = {'OPTIONS':repr(json.dumps(options)), 'ACTION':repr(action), 'MARKER':repr(marker)}
    return re.sub(r'\b(OPTIONS|ACTION|MARKER)\b', lambda match:values[match[0]], template)
