"""Read the already-open, saved failed-run model through the actual observer.

No agent, CAD changes, activation, save, close or benchmark setup. Explicit saved
identity is required. The temporary Python ownership record is diagnostic only
and cannot establish historical run ownership or certify the old benchmark.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import uuid

from autonomous_benchmark import Fusion, write_json


def wrap_readonly_observer(code, run_id, lineage):
    signature='def run(_context=None):'
    if code.count(signature)!=1:
        raise ValueError('Unexpected observer entrypoint; no native call was made.')
    code=code.replace(signature,'def diagnostic_observer(_context=None):',1)
    arguments=repr(json.dumps({'run_id':run_id,'lineage':lineage}))
    wrapper='''
def run(_context=None):
    import adsk.core, sys, types
    options=json.loads(DIAGNOSTIC_ARGUMENTS)
    app=adsk.core.Application.get()
    candidates=[document for document in app.documents if document.isValid and document.dataFile and document.dataFile.id==options['lineage']]
    if len(candidates)!=1 or app.activeDocument!=candidates[0]:
        raise RuntimeError('The exact saved diagnostic model must already be open and active; no document was opened or activated.')
    document=candidates[0]
    before=(document.dataFile.id,document.dataFile.versionNumber,bool(document.isModified))
    state=sys.modules.setdefault('_agentic_fusion_benchmark_state',types.ModuleType('_agentic_fusion_benchmark_state'))
    if not hasattr(state,'documents'):state.documents={}
    if options['run_id'] in state.documents:raise RuntimeError('Diagnostic state collision; preserved existing record.')
    state.documents[options['run_id']]={'document':document,'previous':None,'generation':0}
    subscriptions=[]
    try:
        class CapabilityHandler(adsk.core.DocumentEventHandler):
            def __init__(self):super().__init__()
            def notify(self,event_args):pass
        for name in ('documentSaved','documentClosing'):
            event=getattr(app,name)
            handler=CapabilityHandler()
            if not event.add(handler):raise RuntimeError('Native event registration failed: '+name)
            subscriptions.append((event,handler))
        diagnostic_observer(None)
        after=(document.dataFile.id,document.dataFile.versionNumber,bool(document.isModified))
        if before!=after or app.activeDocument!=document:
            raise RuntimeError('Native document state changed during the read-only diagnostic.')
    finally:
        del state.documents[options['run_id']]
        failed=[]
        for event,handler in subscriptions:
            if not event.remove(handler):failed.append((event,handler))
        if failed:
            state.failed_diagnostic_handlers=getattr(state,'failed_diagnostic_handlers',[])+failed
            raise RuntimeError('Native diagnostic event handlers could not be removed; state retained.')
'''.replace('DIAGNOSTIC_ARGUMENTS',arguments)
    return code+wrapper


class ReadOnlyClient:
    def __init__(self, client, run_id, lineage):
        self.client,self.run_id,self.lineage=client,run_id,lineage

    def send(self,method,parameters=None,**kwargs):
        if method!='tools/call':
            raise ValueError('The diagnostic adapter only allows the explicit read-only call.')
        parameters=copy.deepcopy(parameters)
        arguments=parameters['arguments']
        target=arguments.get('object',arguments)
        if not any(key.lower().replace('_','')=='readonly' and value is True for key,value in target.items()):
            raise ValueError('Native diagnostic requires an explicit readOnly flag.')
        keys=[key for key,value in target.items() if isinstance(value,str) and ('script' in key.lower() or 'code' in key.lower())]
        if len(keys)!=1:raise ValueError('Ambiguous diagnostic script field.')
        target[keys[0]]=wrap_readonly_observer(target[keys[0]],self.run_id,self.lineage)
        return self.client.send(method,parameters,**kwargs)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lineage',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    run_id='readonly-diagnostic-'+uuid.uuid4().hex
    fusion=Fusion(run_id,args.output)
    try:
        fusion.connect()
        transport=fusion.client
        fusion.client=ReadOnlyClient(transport,run_id,args.lineage)
        observation=fusion.probe('snapshot')
    finally:
        if isinstance(fusion.client,ReadOnlyClient):fusion.client=fusion.client.client
        fusion.close()
    checks={
        'explicit_native_saved_identity':observation['document']['lineage']==args.lineage,
        'saved_unmodified':bool(observation['document']['version']) and not observation['document']['modified'],
        'one_solid_body':observation['body_count']==1,
        'healthy_features':bool(observation['features']) and not observation['unhealthy'],
        'native_reference_samples_available':all(sample['inside'] is not None for body in observation['bodies'] for sample in body['reference_points']),
        'named_parameters_read':len(observation['parameters'])>=5,
    }
    data={'scope':'Read-only actual observer against the explicitly named retained saved model; no lifecycle mutation, paid model or historical benchmark acceptance.',
          'checks':checks,'observation':observation,
          'native_event_capabilities':'Native saved/closing handlers attached and detached; no save/close event was triggered.',
          'observer_sha256':hashlib.sha256(Path(__file__).with_name('fusion_probe.py').read_bytes()).hexdigest()}
    write_json(args.output/'verification.json',data)
    if not all(checks.values()):raise RuntimeError('Native readback checks failed; see verification.json.')
    print(json.dumps({'scope':data['scope'],'checks':checks},indent=2))


if __name__=='__main__':main()
