"""Native tracker verification, without model inference.

Only load/pulse/stop our add-in and prove documents unchanged. Native save/close
checks are retired; use the explicitly authorized unsaved-handoff check instead.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time
import uuid

from autonomous_benchmark import Fusion, RunLease, process_start, write_json
from agent_driver import AgentBlocked


def check_lease(output):
    """Keep a known idle failed run quarantined while testing a separate document.

    This exception is confined to explicitly authorized native verification. It
    holds the production byte lock, preserves the existing global checkpoint,
    and uses an additional checkpoint for the disposable diagnostic document.
    A timeout/unknown/foreign report cannot enter this path.
    """
    lease=RunLease()
    try:
        lease.acquire()
        return lease,None
    except AgentBlocked:
        if not lease.pending.is_file():raise
    original=lease.pending;original_bytes=original.read_bytes()
    pending=json.loads(original_bytes)
    report_path=Path(pending['report']);report=json.loads(report_path.read_text(encoding='utf-8-sig'))
    known='Owned benchmark document reference is unavailable; expected one open document with a controller-witnessed saved identity, found 0.'
    if (report.get('status')!='blocked' or not report.get('finished_utc') or
        not report.get('recovery_required') or known not in report.get('error','') or
        known not in report.get('cleanup',{}).get('reason','') or
        pending.get('process_id')!=report.get('fusion_identity',{}).get('process_id') or
        pending.get('process_start')!=report.get('fusion_identity',{}).get('process_start')):
        raise AgentBlocked('Native check cannot proceed alongside unknown or in-flight retained work.')
    for rel,digest in report.get('artifacts',{}).items():
        path=(report_path.parent/rel).resolve()
        if not path.is_relative_to(report_path.parent.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise AgentBlocked('Retained-run evidence changed; native check did not proceed.')
    reopened=None
    for path in (report_path.parent/'tasks').glob('*/events.jsonl'):
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            event=json.loads(line);item=event.get('item',{})
            if event.get('type')!='item.completed' or item.get('type')!='mcp_tool_call':continue
            for block in (item.get('result') or {}).get('content',[]):
                if block.get('type')!='text':continue
                try:
                    value=json.loads(block['text'])
                    if value.get('success') is True:
                        data=json.loads(value.get('message','{}'))
                        if data.get('reopened') is True and data.get('document_id') and data.get('is_modified') is False:
                            reopened=data
                except (ValueError,TypeError,AttributeError):pass
    if reopened is None:raise AgentBlocked('Retained run has no recorded native clean reopen; no check was started.')
    lease=RunLease(lease.path)
    lease.pending=output/'diagnostic-recovery.json'
    lease.acquire()  # Same global byte lock; original quarantine stays in force.
    if original.read_bytes()!=original_bytes:
        lease.release();raise AgentBlocked('Retained recovery record changed while acquiring the native-check lock.')
    return lease,dict(path=original,bytes=original_bytes,pending=pending,reopened=reopened,run_id=report['run_id'])


def call(fusion, body, label, read_only=True):
    marker = 'AFLIFECYCLE_' + uuid.uuid4().hex + ':'
    code = 'import json\ndef run(_context=None):\n    import adsk.core, adsk.fusion, os\n    app=adsk.core.Application.get()\n'
    code += '\n'.join('    ' + line for line in body.splitlines())
    code += '\n    print(' + repr(marker) + '+json.dumps(result))\n'
    return fusion.call_script(code, label, marker, read_only)


def documents(fusion):
    return call(fusion, """items=[]
for doc in app.documents:
    data=doc.dataFile
    items.append({'name':doc.name,'lineage':data.id if data else None,'version':data.versionNumber if data else None,'complete':bool(data and data.isComplete),'modified':doc.isModified,'active':doc==app.activeDocument})
result={'documents':items}""", 'documents')['documents']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-disposable-cad',action='store_true')
    args=parser.parse_args()
    if args.allow_disposable_cad:
        raise RuntimeError('Native save/reopen checks are retired. Use Check-UnsavedHandoff.py --run-native only with explicit authorization; documents must remain open and unsaved.')
    root=Path(__file__).resolve().parents[1]
    output=root/'.completion-guard/native-lifecycle-runs'/uuid.uuid4().hex
    output.mkdir(parents=True)
    fusion=Fusion('native-event-check-'+uuid.uuid4().hex,output,timeout=20)
    result={'scope':'Persistent native saving guard/heartbeat registration and cleanup only; no document creation, save, close, reopen or model inference.'}
    try:
        fusion.connect()
        before=documents(fusion)
        result['heartbeat']=fusion.start_tracker()
        assert result['heartbeat']['status']['save_guard']
        assert before==documents(fusion),'Pre-existing native document state changed.'
        result['preexisting_documents_unchanged']=True
    finally:
        result['tracker_cleanup']=fusion.close()
        if result['tracker_cleanup']:
            assert not result['tracker_cleanup'].get('running')
            assert not result['tracker_cleanup'].get('retained')
            assert not (result['tracker_cleanup'].get('status') or {}).get('detach_failed')
        write_json(output/'verification.json',result)
    write_json(root/'.completion-guard/native-lifecycle.json',result)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
