"""Separately authorized native save/drawing/export/cleanup check; no paid AI.

Creates one small disposable model and one native drawing. Saves only in the
registered For Benchmarking folder and verifies open handoff. Optional cleanup
is limited to those two files and runs only if that folder was otherwise empty.
Existing documents/files are never saved, closed or deleted by this check.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import uuid

from autonomous_benchmark import Fusion,RunLease,process_start,write_json
from benchmark_storage import BenchmarkStorage
from benchmark_cleanup import native_script,canonical_hash,delete_cloud_sequence
from benchmark_slicing import mesh_info

ROOT=Path(__file__).resolve().parents[1]
POINTER=ROOT/'.completion-guard/managed-native.json'
SOURCES=['Benchmarking/Check-ManagedBenchmark.py','Benchmarking/autonomous_benchmark.py',
    'Benchmarking/fusion_probe.py','Benchmarking/drawing_probe.py','Benchmarking/fusion_tracker_addin.py',
    'Benchmarking/native_tracker.py','Benchmarking/benchmark_storage.py','Benchmarking/benchmark_cleanup.py',
    'Benchmarking/benchmark_slicing.py','Benchmarking/toolpath_inspection.py']
spec=importlib.util.spec_from_file_location('managed_native_helpers',ROOT/'Benchmarking/Check-NativeLifecycle.py')
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)


def run_native(cleanup):
    output=ROOT/'Benchmarking/For Benchmarking'/('maintenance-native-'+uuid.uuid4().hex)
    output.mkdir(parents=True)
    run_id='managed-check-'+uuid.uuid4().hex
    fusion=Fusion(run_id,output,timeout=40);lease=RunLease();identity={}
    result={'scope':__doc__,'verified':False,'cleanup_requested':cleanup}
    try:
        lease.acquire();fusion.connect()
        identity=fusion.probe('identity');identity['process_start']=process_start(identity['process_id'])
        result['identity']=identity
        result['before']=helper.documents(fusion)
        helper.call(fusion,"""import sys,types
state=sys.modules.setdefault('_af_managed_checks',types.ModuleType('_af_managed_checks'))
state.previous=[(doc,doc.name,doc.isModified,doc.dataFile.id if doc.dataFile else None,
                 doc.dataFile.versionNumber if doc.dataFile else None) for doc in app.documents]
result={'captured':len(state.previous)}""",'capture-previous')
        lease.arm(identity,output/'verification.json')
        storage=BenchmarkStorage(fusion,run_id,'Benchmark lifecycle '+output.name,output)
        folder=storage.ensure_folder();options={'folders':[folder]}
        def cloud(action,extra=None):
            marker='AF_MANAGED_'+uuid.uuid4().hex+':'
            return fusion.call_script(native_script(action,dict(options,**(extra or {})),marker),'managed-'+action,marker,action=='preview')
        before=cloud('preview');result['initial_folder_inventory']=before
        fusion.probe('create')
        helper.call(fusion,"""import sys
doc=sys.modules['_agentic_fusion_benchmark_state'].documents[RUN_ID]['document']
design=adsk.fusion.Design.cast(doc.products.itemByProductType('DesignProductType'))
root=design.rootComponent
sketch=root.sketches.add(root.xYConstructionPlane)
sketch.sketchCurves.sketchLines.addTwoPointRectangle(adsk.core.Point3D.create(0,0,0),adsk.core.Point3D.create(1,1,0))
feature=root.features.extrudeFeatures.addSimple(sketch.profiles.item(0),adsk.core.ValueInput.createByReal(.12),adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
result={'body_count':root.bRepBodies.count,'feature_valid':feature.isValid}""".replace('RUN_ID',repr(run_id)),'create-small-solid',False)
        result['model_save']=storage.save()
        assert result['model_save']['saved'] and not result['model_save']['pending']
        assert result['model_save']['folder_id']==folder['folder_id'] and result['model_save']['open']
        exported=fusion.probe('mesh_export');result['mesh']=mesh_info(exported['mesh_export']['path'])
        assert abs(result['mesh']['volume_mm3']-120)<.02
        assert result['mesh']['minimum_mm']==[0,0,0]
        assert all(abs(a-b)<.001 for a,b in zip(result['mesh']['maximum_mm'],[10,10,1.2]))
        result['drawing_creation']=storage.create_drawing()
        result['drawing_save']=storage.save(drawings=True)
        drawing=result['drawing_save']['drawings'][0]
        assert drawing['saved'] and drawing['open'] and drawing['folder_id']==folder['folder_id'] and not drawing['pending']
        result['handoff']=fusion.probe('cleanup')['cleanup']
        assert result['handoff']['status']=='left_open' and result['handoff']['model_left_open']
        result['tracker_cleanup']=fusion.close();fusion.tracker=None
        assert not result['tracker_cleanup']['running']
        fusion.connect()
        result['open_handoff']=helper.call(fusion,"""import sys
record=sys.modules['_agentic_fusion_benchmark_state'].documents[RUN_ID]
owned=[record['document'],*record['drawing_documents']]
assert len(owned)==2 and all(doc.isValid and doc in list(app.documents) and not doc.isModified for doc in owned)
for doc,name,modified,lineage,version in sys.modules['_af_managed_checks'].previous:
    assert doc.isValid and doc in list(app.documents)
    data=doc.dataFile
    assert (doc.name,doc.isModified,data.id if data else None,data.versionNumber if data else None)==(name,modified,lineage,version)
result={'both_open_saved':True,'previous_documents_unchanged':True}""".replace('RUN_ID',repr(run_id)),'verify-open-handoff')
        targets={result['model_save']['file_id'],drawing['file_id']}
        inventory=cloud('preview');result['cleanup_inventory']=inventory
        if cleanup and not before['files'] and len(before['folders'])==1 and {item['id'] for item in inventory['files']}==targets:
            result['deletion']=delete_cloud_sequence(inventory,lambda remaining:cloud('delete',{'inventory_sha256':canonical_hash(remaining)}),
                lambda journal:write_json(output/'cloud-progress.json',journal))
            assert result['deletion']['status']=='deleted',result['deletion']
            assert set(result['deletion']['deleted'])==targets
            result['after_cleanup']=cloud('preview');assert result['after_cleanup']['files']==[]
            result['previous_after_cleanup']=helper.call(fusion,"""import sys
for doc,name,modified,lineage,version in sys.modules['_af_managed_checks'].previous:
    assert doc.isValid and doc in list(app.documents)
    data=doc.dataFile
    assert (doc.name,doc.isModified,data.id if data else None,data.versionNumber if data else None)==(name,modified,lineage,version)
assert len(app.documents)==len(sys.modules['_af_managed_checks'].previous)
result={'previous_documents_unchanged':True}""",'verify-previous-after-cleanup')
        else:
            result['deletion']={'status':'not_run','reason':'Explicit cleanup not allowed or folder contains pre-existing/changed contents; both check documents remain open.'}
        result['verified']=True
    except Exception as error:
        result['error']=str(error);raise
    finally:
        if fusion.owned and not fusion.active_unknown:
            try:result['failure_handoff']=fusion.probe('cleanup').get('cleanup')
            except Exception as error:result['failure_handoff_error']=str(error)
        try:fusion.close()
        finally:
            if lease.stream:
                if fusion.owned or fusion.active_unknown:lease.quarantine(identity,output/'verification.json')
                else:lease.disarm()
                lease.release()
            write_json(output/'verification.json',result)
            binding={'source_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in SOURCES},
                'evidence_sha256':{file.relative_to(output).as_posix():hashlib.sha256(file.read_bytes()).hexdigest() for file in output.rglob('*') if file.is_file()}}
            write_json(output/'source-binding.json',binding)
            write_json(POINTER,{'execution':str(output),'binding_sha256':hashlib.sha256((output/'source-binding.json').read_bytes()).hexdigest()})
    print(json.dumps(dict(result,execution=str(output)),indent=2))


def verify():
    pointer=json.loads(POINTER.read_text());output=Path(pointer['execution']);path=output/'source-binding.json'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==pointer['binding_sha256']
    binding=json.loads(path.read_text())
    for name,digest in binding['source_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    for name,digest in binding['evidence_sha256'].items():assert hashlib.sha256((output/name).read_bytes()).hexdigest()==digest,name
    actual=json.loads((output/'verification.json').read_text());assert actual['verified'],actual
    assert actual['open_handoff']['both_open_saved'] and actual['open_handoff']['previous_documents_unchanged']
    assert actual['deletion']['status']=='deleted','Native deletion remains unverified: '+str(actual['deletion'])
    print(json.dumps({'verified':True,'execution':str(output),'scope':__doc__}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--run-native',action='store_true');modes.add_argument('--verify-evidence',action='store_true')
    parser.add_argument('--allow-cleanup-if-empty',action='store_true');args=parser.parse_args()
    run_native(args.allow_cleanup_if_empty) if args.run_native else verify()
