"""Attribute preserved physical evidence to unchanged CAD code, without CAD calls.

The prior native check imported AgentDriver but never constructed/called it.
Its full-file driver binding is historical after the usage repair. Current
driver behavior is verified separately with actual CLI/offline-provider tests.
The original physical proof, strict verifier and contract remain untouched.
"""
import ast
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


pointer = json.loads((ROOT / '.completion-guard/unsaved-handoff.json').read_text())
assert pointer['binding_sha256'] == 'fb296c71865ba99df830463d40a973f7956ca1f12f8c99a6196070c735a0029c'
execution = Path(pointer['execution'])
binding_path = execution / 'source-binding.json'
assert digest(binding_path) == pointer['binding_sha256']
binding = json.loads(binding_path.read_text())
unchanged = {}
for name, expected in binding['implementation_sha256'].items():
    if name == 'Benchmarking/agent_driver.py':
        continue
    assert digest(ROOT / name) == expected, name
    unchanged[name] = expected
for name, expected in binding['evidence_sha256'].items():
    path = (execution / name).resolve()
    assert path.is_relative_to(execution.resolve()) and digest(path) == expected, name
proof = json.loads((execution / 'verification.json').read_text())
assert proof['verified'] and proof['native_after']['model_left_open'] and proof['native_after']['model_unsaved']
assert proof['native_after']['original_documents_unchanged'] and not proof['handoff']['saved_in_fusion']
assert not proof['tracker_cleanup']['running'] and not proof['tracker_cleanup']['status']['detach_failed']
for path in execution.glob('request-*.json'):
    args = json.loads(path.read_text())['arguments']
    for node in ast.walk(ast.parse(args.get('object', args)['script'])):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in {'save', 'saveAs', 'saveMilestone', 'saveDataVersion', 'close', 'open'}
archive = subprocess.run(['tar.exe', '-xOf', proof['handoff']['archive']], stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, timeout=20,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
assert archive.returncode == 0, archive.stderr.decode(errors='replace')
previous = json.loads((ROOT / '.completion-guard/contracts/benchmark-unsaved-open-783029da7bf64b68adecc00f2b9c9766.json').read_text())
for item in previous['deliverables']:
    if item['path'] == 'Benchmarking/owned_process.py':
        assert digest(ROOT / item['path']) == item['sha256']
baseline = ROOT / '.completion-guard/baseline/benchmark-task-usage-20c600ce1c414f799fe911a7204a56e5/agent_driver.py'
assert digest(baseline) == binding['implementation_sha256']['Benchmarking/agent_driver.py']
def methods(path):
    tree = ast.parse(path.read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'AgentDriver')
    return {node.name: ast.dump(node, include_attributes=False) for node in cls.body if isinstance(node, ast.FunctionDef)}
old, current = methods(baseline), methods(ROOT / 'Benchmarking/agent_driver.py')
assert old.keys() == current.keys()
for name in old.keys() - {'__init__', 'run'}:
    assert old[name] == current[name], name
result = {'scope': __doc__, 'unchanged_native_implementation_sha256': unchanged,
          'historical_execution': str(execution), 'historical_binding_sha256': pointer['binding_sha256'],
          'historical_evidence_hashes_verified': len(binding['evidence_sha256']),
          'archive_decompressed': True, 'driver_current_physical_run': False,
          'driver_command_preflight_permissions_unchanged': True}
(ROOT / '.completion-guard/usage-native-scope.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
