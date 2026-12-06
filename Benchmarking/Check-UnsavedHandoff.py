"""One explicitly authorized unsaved native check, or offline replay of its proof.

The live check never calls save, close or reopen. Its disposable document stays
open in Fusion. Existing documents are compared using retained native handles.
"""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import uuid

from autonomous_benchmark import Fusion, RunLease, process_start, write_json, copy_runtime, bootstrap

ROOT=Path(__file__).resolve().parents[1]
POINTER=ROOT/'.completion-guard/unsaved-handoff.json'
IMPLEMENTATION=['Benchmarking/autonomous_benchmark.py','Benchmarking/agent_driver.py','Benchmarking/fusion_probe.py',
                'Benchmarking/drawing_probe.py','Benchmarking/fusion_tracker_addin.py','Benchmarking/native_tracker.py',
                'Benchmarking/Check-NativeLifecycle.py','Benchmarking/Check-UnsavedHandoff.py']


def run_native():
    output=ROOT/'.completion-guard/unsaved-handoff-runs'/uuid.uuid4().hex;output.mkdir(parents=True)
    run_id='unsaved-check-'+uuid.uuid4().hex
    fusion=Fusion(run_id,output,timeout=20);lease=RunLease();identity={};observer=None
    result={'scope':__doc__,'saved_in_fusion':False,'closed_by_check':False,'verified':False}
    spec=importlib.util.spec_from_file_location('native_check_helpers',ROOT/'Benchmarking/Check-NativeLifecycle.py')
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    try:
        lease.acquire()
        workspace=output/'workspace';copy_runtime(workspace)
        bootstrap(workspace,'codex')  # Fusion only, hidden helper, no agent/inference.
        fusion.connect()
        send=fusion.client.send
        def record(method,parameters=None,**kwargs):
            if method=='tools/call':write_json(output/('request-'+uuid.uuid4().hex+'.json'),parameters)
            return send(method,parameters,**kwargs)
        fusion.client.send=record
        identity=fusion.probe('identity');identity['process_start']=process_start(identity['process_id'])
        lease.arm(identity,output/'verification.json')
        helper.call(fusion,"""import sys,types
state=sys.modules.setdefault('_af_unsaved_check',types.ModuleType('_af_unsaved_check'))
if not hasattr(state,'runs'):state.runs={}
def fields(doc):
    data=doc.dataFile
    return {'name':doc.name,'modified':doc.isModified,'lineage':data.id if data else None,'version':data.versionNumber if data else None}
state.runs[RUN_ID]={'previous':[(doc,fields(doc)) for doc in app.documents]}
result={'existing_count':len(app.documents)}""".replace('RUN_ID',repr(run_id)),'capture-existing')
        fusion.probe('create')
        helper.call(fusion,"""import sys
owned=sys.modules['_agentic_fusion_benchmark_state'].documents[RUN_ID]['document']
assert owned==app.activeDocument and owned.isValid and not owned.isSaved and owned.dataFile is None
sys.modules['_af_unsaved_check'].runs[RUN_ID]['owned']=owned
design=adsk.fusion.Design.cast(owned.products.itemByProductType('DesignProductType'))
design.userParameters.add('unsaved_policy_probe',adsk.core.ValueInput.createByReal(.125),'mm','Local-only handoff verification')
result={'edited':True,'saved':owned.isSaved}""".replace('RUN_ID',repr(run_id)),'small-edit',False)
        observed=fusion.probe('snapshot')
        assert observed['document']['open'] and observed['document']['is_saved'] is False
        assert not observed['document']['lineage'] and not observed['native_policy_violation']
        assert observed['parameters'][0]['name']=='unsaved_policy_probe' and observed['parameters'][0]['value']==.125
        result['observation']=observed
        result['handoff']=fusion.probe('cleanup')['cleanup']
        assert result['handoff']['status']=='left_open' and result['handoff']['model_left_open']
        assert not result['handoff']['saved_in_fusion'] and not result['handoff']['archive_error']
        result['tracker_cleanup']=fusion.close()
        assert not result['tracker_cleanup']['running'] and not result['tracker_cleanup'].get('retained')
        assert not result['tracker_cleanup']['status']['detach_failed']
        fusion.tracker=None
        # A fresh read-only transport checks the exact retained native objects.
        observer=Fusion(run_id+'-readback',output,timeout=20);observer.connect()
        observed_send=observer.client.send
        def record_readback(method,parameters=None,**kwargs):
            if method=='tools/call':write_json(output/('request-'+uuid.uuid4().hex+'.json'),parameters)
            return observed_send(method,parameters,**kwargs)
        observer.client.send=record_readback
        result['native_after']=helper.call(observer,"""import sys
state=sys.modules['_af_unsaved_check'].runs.pop(RUN_ID)
owned=state['owned']
assert owned.isValid and owned in list(app.documents) and not owned.isSaved and owned.dataFile is None
assert owned==app.activeDocument
for doc,before in state['previous']:
    assert doc.isValid and doc in list(app.documents)
    data=doc.dataFile
    after={'name':doc.name,'modified':doc.isModified,'lineage':data.id if data else None,'version':data.versionNumber if data else None}
    assert after==before,(before,after)
assert len(app.documents)==len(state['previous'])+1
result={'model_left_open':True,'model_unsaved':True,'original_documents_unchanged':True,'original_count':len(state['previous'])}
""".replace('RUN_ID',repr(run_id)),'verify-live-handoff')
        result['verified']=True
    finally:
        try:
            if observer:observer.close()
            if fusion.owned:
                try:result['failure_handoff']=fusion.probe('cleanup').get('cleanup')
                except Exception as error:result['failure_handoff_error']=str(error)
            fusion.close()
        finally:
            if lease.stream:
                if fusion.owned:lease.quarantine(identity,output/'verification.json')
                else:lease.disarm()
                lease.release()
            write_json(output/'verification.json',result)
    binding={'implementation_sha256':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in IMPLEMENTATION},
             'evidence_sha256':{p.relative_to(output).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in output.rglob('*') if p.is_file()}}
    write_json(output/'source-binding.json',binding)
    write_json(POINTER,{'execution':str(output),'binding_sha256':hashlib.sha256((output/'source-binding.json').read_bytes()).hexdigest()})
    print(json.dumps(dict(result,evidence=str(output)),indent=2))


def verify_evidence():
    pointer=json.loads(POINTER.read_text());output=Path(pointer['execution']);binding_path=output/'source-binding.json'
    assert hashlib.sha256(binding_path.read_bytes()).hexdigest()==pointer['binding_sha256']
    binding=json.loads(binding_path.read_text())
    for name,digest in binding['implementation_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    for name,digest in binding['evidence_sha256'].items():assert hashlib.sha256((output/name).read_bytes()).hexdigest()==digest,name
    for path in output.glob('request-*.json'):
        args=json.loads(path.read_text())['arguments'];code=args.get('object',args)['script']
        for node in ast.walk(ast.parse(code)):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):
                assert node.func.attr not in {'save','saveAs','saveMilestone','saveDataVersion','close','open'},node.func.attr
    actual=json.loads((output/'verification.json').read_text())
    assert actual['verified'] and actual['native_after']['model_left_open'] and actual['native_after']['model_unsaved']
    assert actual['native_after']['original_documents_unchanged'] and not actual['handoff']['saved_in_fusion']
    assert not actual['tracker_cleanup']['running'] and not actual['tracker_cleanup']['status']['detach_failed']
    assert not actual['observation']['native_policy_violation']
    assert not any(e.get('matched') and e['event'] in {'documentSaved','documentClosing'} for e in actual['observation']['ownership_events'])
    archive=Path(actual['handoff']['archive'])
    data=subprocess.run(['tar.exe','-xOf',str(archive)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert data.returncode==0,data.stderr.decode(errors='replace')
    result={'verified':True,'scope':'Actual unsaved/open/local-export native handoff, exact current implementation; no save/close/reopen request or paid inference.',
            'execution':str(output),'binding_sha256':pointer['binding_sha256'],'archive_decompressed':True}
    write_json(ROOT/'.completion-guard/unsaved-handoff-verified.json',result)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--run-native',action='store_true');modes.add_argument('--verify-evidence',action='store_true')
    args=parser.parse_args()
    run_native() if args.run_native else verify_evidence()
