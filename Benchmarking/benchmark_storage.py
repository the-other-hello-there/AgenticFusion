"""Controller-authorized Fusion saves inside an exact registered benchmark folder."""
import inspect
import json
from pathlib import Path
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'Benchmarking/.state/cloud-folders.json'


def native_storage(action, options):
    import adsk.core
    import sys
    import time
    app=adsk.core.Application.get()
    if action=='project':
        project=app.data.activeProject
        if not project:raise RuntimeError('Select an accessible Fusion data project before Start; no project was guessed.')
        hub=app.data.activeHub
        return {'project_id':project.id,'project_name':project.name,'hub_id':hub.id if hub else None}
    if action=='folder':
        project=app.data.activeProject
        if not project or project.id!=options['project_id']:
            raise RuntimeError('Active Fusion project changed before benchmark folder setup.')
        root=project.rootFolder
        if options.get('folder_id'):
            folder=app.data.findFolderById(options['folder_id'])
            if not folder or folder.name!='For Benchmarking' or folder.parentFolder.id!=root.id:
                raise RuntimeError('Registered For Benchmarking folder identity/path changed; no folder was adopted.')
        else:
            candidates=[folder for folder in root.dataFolders if folder.name=='For Benchmarking']
            if len(candidates)>1:raise RuntimeError('Ambiguous For Benchmarking folder path.')
            # The user explicitly named this destination. Resolve it only
            # beneath the exact active project root, then retain its native ID.
            # Existing contents are never removed by a benchmark run; the UI
            # must display them in a fresh inventory before explicit deletion.
            folder=candidates[0] if candidates else root.dataFolders.add('For Benchmarking')
            if not folder:raise RuntimeError('Fusion could not create For Benchmarking.')
        return {'folder_id':folder.id,'project_id':project.id,'project_name':project.name,
                'parent_id':root.id,'name':folder.name,'hub_id':options.get('hub_id')}
    state=sys.modules.get('_agentic_fusion_benchmark_state')
    record=state.documents.get(options['run_id']) if state else None
    if not record or not record['document'].isValid:
        raise RuntimeError('Exact owned benchmark document is unavailable; no document was adopted.')
    folder=app.data.findFolderById(options['folder_id'])
    if not folder or folder.name!='For Benchmarking' or folder.parentFolder.id!=options['parent_id']:
        raise RuntimeError('Benchmark save folder identity/path changed.')
    record['save_folder_id']=folder.id
    record['folder_policy']=True
    document=record['document']
    if action=='drawing_create':
        import adsk.drawing as drawing
        if record.get('drawing_creation_started'):
            raise RuntimeError('Drawing creation was already started; refusing a duplicate cloud file.')
        source=document.dataFile
        if not source or not source.isComplete or source.parentFolder.id!=folder.id:
            raise RuntimeError('A complete saved benchmark source in For Benchmarking is required for the drawing.')
        record['documents_before_drawing']=list(app.documents)
        record['drawing_documents']=[]
        record['drawing_creation_started']=True
        record['drawing_creation_authorized']={'folder_id':folder.id,'source_id':source.id,'expires':time.monotonic()+120}
        manager=drawing.DrawingManager.get()
        creation=manager.createDrawingInput(source,drawing.DrawingCreationModes.ManualDrawingCreationMode)
        if not creation:raise RuntimeError('Native drawing input creation failed.')
        creation.units=drawing.DrawingUnitTypes.MillimeterDrawingUnitType
        record['native_operation_unknown']=True
        created=manager.createDrawing(creation)
        record['native_operation_unknown']=False
        if not created:raise RuntimeError('Native drawing creation returned no result.')
        offline=getattr(created,'offlineDocument',None)
        online=getattr(created,'onlineDocument',None)
        if offline:
            record['drawing_documents']=[offline]
        else:
            data=online if online else created
            record['drawing_creation_file']=data
            record['drawing_created_file_identity']={'id':data.id,'folder_id':data.parentFolder.id}
            if data.parentFolder.id!=folder.id:
                record['native_policy_violation']='Native drawing creation saved outside For Benchmarking.'
                raise RuntimeError(record['native_policy_violation'])
        action='drawing_creation_status'
    if action=='drawing_creation_status':
        data=record.get('drawing_creation_file')
        if data:
            if not data.isComplete:return {'pending':True}
            opened=app.documents.open(data,True)
            if not opened:raise RuntimeError('Created benchmark drawing could not be opened.')
            record['drawing_documents']=[opened]
            record.pop('drawing_creation_file',None)
        documents=record.get('drawing_documents',[])
        if len(documents)!=1:raise RuntimeError('Expected one controller-created drawing document.')
        drawing_document=documents[0]
        if not any(reference.referencedDocument==document or reference.dataFile and reference.dataFile.id==document.dataFile.id
                   for reference in drawing_document.documentReferences):
            raise RuntimeError('Created native drawing does not reference the exact benchmark model.')
        record.pop('drawing_creation_authorized',None)
        return {'pending':False,'name':drawing_document.name,'open':drawing_document.isValid,
                'saved':bool(drawing_document.dataFile),'file_id':drawing_document.dataFile.id if drawing_document.dataFile else None}
    def fields(doc):
        data=doc.dataFile
        if not data:return {'saved':False,'pending':True,'open':doc.isValid}
        parent=data.parentFolder
        if not parent or parent.id!=folder.id:
            record['native_policy_violation']='A benchmark native file was saved outside For Benchmarking.'
            raise RuntimeError(record['native_policy_violation'])
        return {'saved':True,'pending':not data.isComplete,'open':doc.isValid,'modified':doc.isModified,
                'file_id':data.id,'folder_id':parent.id,'name':data.name,'document_name':doc.name,'version':data.versionNumber}
    if action=='save_model':
        data=document.dataFile
        if data and data.parentFolder.id!=folder.id:
            raise RuntimeError('Owned model has a foreign save destination; no Save As or adoption occurred.')
        if not data or document.isModified:
            record['authorized_save']={'document':document,'folder_id':folder.id,'expires':time.monotonic()+60}
            try:
                record['native_operation_unknown']=True
                success=(document.save('Autonomous benchmark checkpoint') if data else
                         document.saveAs(options['model_name'],folder,'Disposable autonomous benchmark',options['run_id']))
                record['native_operation_unknown']=False
                if not success:raise RuntimeError('Native benchmark save returned false.')
            finally:
                record.pop('authorized_save',None)
        record['no_native_save']=False
    elif action=='save_drawings':
        result=[]
        for index,doc in enumerate(record.get('drawing_documents',[])):
            if not doc.isValid:raise RuntimeError('Owned drawing closed before its benchmark save.')
            data=doc.dataFile
            if data and data.parentFolder.id!=folder.id:
                raise RuntimeError('Native drawing is outside the benchmark folder; no foreign file was changed.')
            if not data or doc.isModified:
                record['authorized_save']={'document':doc,'folder_id':folder.id,'expires':time.monotonic()+60}
                try:
                    record['native_operation_unknown']=True
                    success=doc.save('Autonomous benchmark drawing') if data else doc.saveAs(options['model_name']+' Drawing '+str(index+1),folder,'Disposable benchmark drawing',options['run_id'])
                    record['native_operation_unknown']=False
                    if not success:raise RuntimeError('Native drawing save returned false.')
                finally:record.pop('authorized_save',None)
            result.append(fields(doc))
        return {'drawings':result,'pending':any(item['pending'] for item in result)}
    elif action not in {'model_status','drawing_status'}:
        raise RuntimeError('Unsupported benchmark storage action.')
    if action=='drawing_status':
        result=[fields(doc) for doc in record.get('drawing_documents',[])]
        return {'drawings':result,'pending':any(item['pending'] for item in result)}
    return fields(document)


def script(action, options, marker):
    return ('import json,sys\n'+inspect.getsource(native_storage)+'\ndef run(_context=None):\n'
            '    try:\n        result=native_storage('+repr(action)+','+repr(options)+')\n'
            '    except Exception as error:\n'
            '        state=sys.modules.get("_agentic_fusion_benchmark_state")\n'
            '        record=state.documents.get('+repr(options.get('run_id'))+',{}) if state else {}\n'
            '        result={"native_error":str(error),"operation_unknown":bool(record.get("native_operation_unknown")),"created_file":record.get("drawing_created_file_identity")}\n'
            '    print('+repr(marker)+'+json.dumps(result))\n')


def write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    temporary.write_text(json.dumps(value,indent=2)+'\n');temporary.replace(path)


class BenchmarkStorage:
    def __init__(self,fusion,run_id,model_name,output,registry=STATE):
        self.fusion,self.run_id,self.model_name,self.output=fusion,run_id,model_name,Path(output)
        self.registry=Path(registry);self.folder=None;self.saves=[]

    def call(self,action,extra=None):
        options=dict(self.folder or {},run_id=self.run_id,model_name=self.model_name)
        options.update(extra or {})
        marker='AF_STORAGE_'+uuid.uuid4().hex+':'
        result=self.fusion.call_script(script(action,options,marker),'storage-'+action,marker,action in {'project','model_status','drawing_status'})
        if result.get('native_error'):
            write_json(self.output/('storage-error-'+uuid.uuid4().hex+'.json'),result)
            if result.get('operation_unknown'):self.fusion.active_unknown=True
            raise RuntimeError(result['native_error'])
        return result

    def ensure_folder(self):
        context=self.call('project')
        registry=json.loads(self.registry.read_text()) if self.registry.exists() else {'schema':1,'folders':[]}
        if registry.get('schema')!=1 or not isinstance(registry.get('folders'),list):
            raise RuntimeError('Benchmark folder registry is invalid; no cloud folder was guessed.')
        matches=[item for item in registry['folders'] if item['project_id']==context['project_id'] and item.get('hub_id')==context.get('hub_id')]
        if len(matches)>1:raise RuntimeError('Ambiguous benchmark folder registry.')
        self.folder=self.call('folder',dict(context,folder_id=matches[0]['folder_id'] if matches else None))
        write_json(self.output/'cloud-folder.json',self.folder)
        if not matches:
            registry['folders'].append(self.folder);write_json(self.registry,registry)
        return self.folder

    def save(self,drawings=False):
        if self.folder is None:self.ensure_folder()
        result=self.call('save_drawings' if drawings else 'save_model')
        deadline=time.monotonic()+90
        while result.get('pending'):
            if time.monotonic()>deadline:
                self.fusion.active_unknown=True
                raise RuntimeError('Benchmark native save has not finished uploading; retained open with recovery evidence.')
            time.sleep(.25)
            result=self.call('drawing_status' if drawings else 'model_status')
        self.saves.append(result);write_json(self.output/'native-saves.json',self.saves)
        return result

    def create_drawing(self):
        if self.folder is None:self.ensure_folder()
        result=self.call('drawing_create');deadline=time.monotonic()+120
        while result.get('pending'):
            if time.monotonic()>deadline:
                self.fusion.active_unknown=True
                raise RuntimeError('Native drawing creation is still pending; retained with recovery evidence.')
            time.sleep(.25);result=self.call('drawing_creation_status')
        return result
