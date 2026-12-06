"""Resolve only a known idle ownership-readback failure, preserving saved work.

No document is adopted, edited, activated, saved or closed. The original global
checkpoint and final run evidence are copied before its exact bytes are removed
under the shared process lock. Unknown/in-flight/unsaved work stays blocked.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import uuid

from autonomous_benchmark import Fusion, process_start, write_json
from agent_driver import AgentBlocked


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resolve-saved-idle',action='store_true',required=True)
    args=parser.parse_args()
    spec=importlib.util.spec_from_file_location('native_lifecycle_check',Path(__file__).with_name('Check-NativeLifecycle.py'))
    check=importlib.util.module_from_spec(spec);spec.loader.exec_module(check)
    root=Path(__file__).resolve().parents[1]
    output=root/'.completion-guard/recovery-resolutions'/uuid.uuid4().hex;output.mkdir(parents=True)
    lease=None;fusion=None
    result={'scope':__doc__,'resolved':False,'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    try:
        lease,retained=check.check_lease(output)
        if retained is None:
            raise AgentBlocked('No eligible retained checkpoint exists; nothing was removed.')
        fusion=Fusion('recovery-readonly-'+uuid.uuid4().hex,output,timeout=15);fusion.connect()
        identity=fusion.probe('identity');identity['process_start']=process_start(identity['process_id'])
        if any(identity[k]!=retained['pending'][k] for k in ('process_id','process_start')):
            raise AgentBlocked('Recovery process identity changed; checkpoint preserved.')
        before=check.documents(fusion)
        expected=retained['reopened']
        if not before or not all(d['complete'] and d['version'] and not d['modified'] for d in before):
            raise AgentBlocked('Unsaved, modified or uploading native work remains; checkpoint preserved.')
        if not any(d['lineage']==expected['document_id'] and d['version']==expected['version'] for d in before):
            raise AgentBlocked('The natively witnessed saved bracket is unavailable; checkpoint preserved.')
        state=check.call(fusion,"""import sys
state=sys.modules.get('_agentic_fusion_benchmark_state')
record=getattr(state,'documents',{}).get(RUN_ID) if state else None
result={'record_exists':record is not None,'original_valid':bool(record and record['document'].isValid),
        'saved_identity_uncertain':record.get('saved_identity_uncertain') if record else None,
        'retained_drawings':len(record.get('drawing_documents',[])) if record else None}""".replace('RUN_ID',repr(retained['run_id'])),'recovery-state')
        if not state['record_exists'] or state['original_valid'] or state['saved_identity_uncertain'] or state['retained_drawings']:
            raise AgentBlocked('Native recovery state is outside the verified idle failure class; checkpoint preserved.')
        after=check.documents(fusion)
        if before!=after:raise AgentBlocked('Native state changed during recovery inspection; checkpoint preserved.')
        original=retained['path'];original_bytes=retained['bytes']
        (output/'original-checkpoint.json').write_bytes(original_bytes)
        result.update(original_path=str(original),original_sha256=hashlib.sha256(original_bytes).hexdigest(),
                      original_report=retained['pending']['report'],native_documents=after,native_state=state,
                      disposition='Saved bracket preserved open; old failed-run evidence unchanged; no ownership adoption.')
        write_json(output/'resolution.json',result)
        if original.read_bytes()!=original_bytes:
            raise AgentBlocked('Recovery checkpoint changed; it was not removed.')
        original.unlink()  # Exact verified file only, while the shared byte lock is held.
        result['resolved']=True
        write_json(output/'resolution.json',result)
        write_json(root/'.completion-guard/recovery-resolution.json',result)
    finally:
        if fusion:fusion.close()
        if lease:lease.release()
        write_json(output/'resolution.json',result)
    print(json.dumps(dict(result,evidence=str(output)),indent=2))


if __name__=='__main__':main()
