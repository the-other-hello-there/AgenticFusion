"""Preview and explicitly delete registered For Benchmarking contents.

No deletion occurs on import, preview, benchmark completion or window close.
The delete command requires the exact inventory hash displayed by the UI.
"""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import shutil
import stat
import uuid

from benchmark_storage import STATE,write_json

ROOT=Path(__file__).resolve().parents[1]
LOCAL=ROOT/'Benchmarking/For Benchmarking'
RECEIPTS=ROOT/'Benchmarking/.state/cleanup'


def native_cleanup(action,options):
    import adsk.core
    import hashlib
    import json
    app=adsk.core.Application.get()
    def inventory():
        files=[];folders=[];seen=set()
        def visit(folder,root_id,depth):
            if depth>20 or folder.id in seen:raise RuntimeError('Cyclic/deep cloud folder tree.')
            seen.add(folder.id);folders.append({'id':folder.id,'root_id':root_id,'name':folder.name,'parent_id':folder.parentFolder.id})
            for file in folder.dataFiles:
                if len(files)>=1000:raise RuntimeError('Benchmark cloud inventory exceeds bounds.')
                files.append({'id':file.id,'name':file.name,'extension':file.fileExtension,'version':file.versionNumber,
                    'folder_id':folder.id,'root_id':root_id,'complete':bool(file.isComplete),
                    'children':sorted(child.id for child in file.childReferences)})
            for child in folder.dataFolders:visit(child,root_id,depth+1)
        for identity in options['folders']:
            folder=app.data.findFolderById(identity['folder_id'])
            if not folder or folder.name!='For Benchmarking' or folder.parentFolder.id!=identity['parent_id']:
                raise RuntimeError('Registered cloud folder is missing, renamed or moved; no target was guessed.')
            visit(folder,folder.id,0)
        ids={file['id'] for file in files};documents=[]
        for document in app.documents:
            data=document.dataFile
            if data and data.id in ids:
                documents.append({'file_id':data.id,'name':document.name,'modified':bool(document.isModified)})
        return {'files':sorted(files,key=lambda item:item['id']),'folders':sorted(folders,key=lambda item:item['id']),
                'open_documents':sorted(documents,key=lambda item:item['file_id'])}
    current=inventory()
    if action=='preview':return current
    if action!='delete':raise RuntimeError('Unknown benchmark cleanup action.')
    canonical=lambda value:json.dumps(value,sort_keys=True,separators=(',',':')).encode()
    if hashlib.sha256(canonical(current)).hexdigest()!=options['inventory_sha256']:
        raise RuntimeError('Cloud files or open-document state changed after review; preview again.')
    if any(not file['complete'] for file in current['files']):raise RuntimeError('A benchmark file is still uploading; no deletion started.')
    if any(document['modified'] for document in current['open_documents']):
        raise RuntimeError('A listed benchmark document has unsaved edits; save/resolve those edits before deletion.')
    remaining={file['id']:file for file in current['files']};order=[]
    while remaining:
        referenced={child for file in remaining.values() for child in file['children'] if child in remaining}
        ready=sorted(set(remaining)-referenced)
        if not ready:raise RuntimeError('Cyclic benchmark file references prevent safe deletion.')
        for identity in ready:order.append(remaining.pop(identity))
    result={'deleted':[],'closed':[],'deleted_folders':[],'failed':[],'status':'deleted'}
    child_folders=[folder for folder in current['folders'] if folder['id']!=folder['root_id']]
    if not order and child_folders:
        parents={folder['parent_id'] for folder in child_folders}
        leaves=sorted((folder for folder in child_folders if folder['id'] not in parents),key=lambda item:item['id'])
        if not leaves:raise RuntimeError('Cyclic cloud subfolders prevent deletion.')
        item=leaves[0];folder=app.data.findFolderById(item['id'])
        if not folder or folder.parentFolder.id!=item['parent_id'] or list(folder.dataFiles) or list(folder.dataFolders):
            raise RuntimeError('Cloud folder changed before deletion.')
        if not folder.deleteMe():raise RuntimeError('Fusion refused empty benchmark subfolder deletion.')
        result['deleted_folders']=[item['id']]
        result['status']='in_progress' if len(child_folders)>1 else 'deleted'
        return result
    # One irreversible target per MCP call. The controller persists a journal
    # and revalidates the remaining exact inventory before each subsequent call.
    for file in order[:1]:
        try:
            actual=app.data.findFileById(file['id'])
            if not actual or actual.parentFolder.id!=file['folder_id'] or actual.versionNumber!=file['version']:
                raise RuntimeError('File identity/folder/version changed before deletion.')
            for document in list(app.documents):
                if document.dataFile and document.dataFile.id==file['id']:
                    if document.isModified:raise RuntimeError('Benchmark document acquired unsaved edits; retained.')
                    if not document.close(False):raise RuntimeError('Benchmark document did not close; retained.')
                    result['closed'].append(file['id'])
            if not actual.deleteMe():raise RuntimeError('Fusion refused deletion, possibly because another file references it.')
            result['deleted'].append(file['id'])
            result['status']='in_progress' if len(order)>1 or child_folders else 'deleted'
        except Exception as error:
            result['failed'].append({'id':file['id'],'error':str(error)})
            result['status']='partial' if result['deleted'] else 'blocked'
            break
    return result


def native_script(action,options,marker):
    return ('import json\n'+inspect.getsource(native_cleanup)+'\ndef run(_context=None):\n'
            '    result=native_cleanup('+repr(action)+','+repr(options)+')\n'
            '    print('+repr(marker)+'+json.dumps(result))\n')


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def delete_cloud_sequence(reviewed,operation,record=lambda journal:None):
    remaining=json.loads(json.dumps(reviewed))
    journal={'status':'in_progress','deleted':[],'closed':[],'deleted_folders':[],'failed':[]}
    for index in range(2001):
        journal['next_inventory']=remaining;record(journal)
        try:
            step=operation(remaining)
        except Exception as error:
            journal['failed'].append({'error':str(error)})
            journal['status']='partial' if journal['deleted'] or journal['deleted_folders'] else 'blocked'
            record(journal);return journal
        for key in ('deleted','closed','deleted_folders','failed'):journal[key].extend(step.get(key,[]))
        removed=set(step.get('deleted',[]));closed=set(step.get('closed',[]));folders=set(step.get('deleted_folders',[]))
        remaining['files']=[file for file in remaining['files'] if file['id'] not in removed]
        remaining['open_documents']=[doc for doc in remaining['open_documents'] if doc['file_id'] not in closed]
        remaining['folders']=[folder for folder in remaining['folders'] if folder['id'] not in folders]
        if step['status'] not in {'deleted','in_progress'}:
            journal['status']='partial' if journal['deleted'] or journal['deleted_folders'] else 'blocked';record(journal);return journal
        targets=bool(remaining['files'] or any(folder['id']!=folder['root_id'] for folder in remaining['folders']))
        if step['status']=='deleted' and not targets:
            journal['status']='deleted';record(journal);return journal
        if not removed and not folders or step['status']=='deleted':
            journal['failed'].append({'error':'Cloud cleanup made no progress or left unaccounted targets.'})
            journal['status']='partial' if journal['deleted'] or journal['deleted_folders'] else 'blocked';record(journal);return journal
    journal['failed'].append({'error':'Cloud cleanup exceeded its bounded target count.'});journal['status']='partial';record(journal);return journal


def local_inventory(root):
    root=Path(root).absolute()
    if root.name!='For Benchmarking' or root.parent.resolve()!=(ROOT/'Benchmarking').resolve():
        raise ValueError('Local cleanup root must be this workspace Benchmarking/For Benchmarking directory.')
    if not root.exists():return []
    files=[]
    for path in [root,*root.rglob('*')]:
        info=path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
            raise ValueError('Reparse points/symlinks are not allowed inside benchmark cleanup targets.')
        if not path.resolve().is_relative_to(root.resolve()):raise ValueError('Local cleanup path escaped its verified root.')
        if path.is_file():
            if len(files)>=50000:raise ValueError('Local benchmark inventory exceeds bounds.')
            with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
            files.append({'path':path.relative_to(root).as_posix(),'size':info.st_size,
                          'sha256':digest})
    return sorted(files,key=lambda item:item['path'])


def perform_delete(local_root,reviewed_local,cloud_delete):
    """Cloud removal precedes local artifacts; partial cloud failure retains logs."""
    if local_inventory(local_root)!=reviewed_local:raise ValueError('Local files changed after review; preview again.')
    result=cloud_delete()
    if result['status']!='deleted':return {'status':result['status'],'cloud':result,'local_deleted':False}
    if local_inventory(local_root)!=reviewed_local:
        return {'status':'partial','cloud':result,'local_deleted':False,'error':'Local files changed during cloud cleanup; retained.'}
    resolved=Path(local_root).resolve()
    expected=(ROOT/'Benchmarking/For Benchmarking').resolve()
    if resolved!=expected:raise ValueError('Resolved recursive deletion target is outside the exact benchmark directory.')
    if resolved.exists():shutil.rmtree(resolved)
    return {'status':'deleted','cloud':result,'local_deleted':True}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action',choices=['preview','delete'],required=True)
    parser.add_argument('--ticket');parser.add_argument('--expected-sha256')
    args=parser.parse_args(argv)
    from autonomous_benchmark import Fusion,RunLease,process_start
    RECEIPTS.mkdir(parents=True,exist_ok=True)
    output=RECEIPTS/uuid.uuid4().hex;output.mkdir()
    lease=RunLease();fusion=None;identity={};result={}
    try:
        lease.acquire()
        registry=json.loads(STATE.read_text()) if STATE.exists() else {'schema':1,'folders':[]}
        if registry.get('schema')!=1:raise ValueError('Invalid benchmark folder registry.')
        folders=registry['folders']
        if folders:
            fusion=Fusion('cleanup-'+output.name,output);fusion.connect()
            identity=fusion.probe('identity');identity['process_start']=process_start(identity['process_id'])
            lease.arm(identity,output/'result.json')
        def call(action,extra=None):
            if not folders:return {'files':[],'folders':[],'open_documents':[]} if action=='preview' else {'status':'deleted','deleted':[],'closed':[],'failed':[]}
            marker='AF_CLEANUP_'+uuid.uuid4().hex+':'
            return fusion.call_script(native_script(action,dict(extra or {},folders=folders),marker),action,marker,action=='preview')
        if args.action=='preview':
            value={'schema':1,'workspace':str(ROOT),'local_root':str(LOCAL),'local':local_inventory(LOCAL),
                   'cloud':call('preview'),'registered_folders':folders}
            write_json(output/'inventory.json',value)
            result={'status':'preview','ticket':str(output/'inventory.json'),'sha256':hashlib.sha256((output/'inventory.json').read_bytes()).hexdigest(),
                    'local_files':len(value['local']),'cloud_files':len(value['cloud']['files']),
                    'cloud':value['cloud'],'local':value['local'],'local_root':str(LOCAL),'registered_folders':folders}
        else:
            ticket=Path(args.ticket or '').resolve(strict=True)
            if not ticket.is_relative_to(RECEIPTS.resolve()) or ticket.name!='inventory.json':raise ValueError('Select a cleanup inventory generated by this workspace.')
            if hashlib.sha256(ticket.read_bytes()).hexdigest()!=args.expected_sha256:raise ValueError('Cleanup inventory changed after UI review.')
            value=json.loads(ticket.read_text())
            if value['workspace']!=str(ROOT) or value['local_root']!=str(LOCAL) or value['registered_folders']!=folders:
                raise ValueError('Cleanup scope changed after review.')
            result=perform_delete(LOCAL,value['local'],lambda:delete_cloud_sequence(value['cloud'],
                lambda remaining:call('delete',{'inventory_sha256':canonical_hash(remaining)}),
                lambda journal:write_json(output/'cloud-progress.json',journal)))
        if lease.marker is not None and not (fusion and fusion.active_unknown):lease.disarm()
        result['recovery_required']=lease.marker is not None
    except Exception as error:
        result={'status':'blocked','error':str(error),'local_deleted':False}
        if lease.marker is not None and not (fusion and fusion.active_unknown):lease.disarm()
    finally:
        if fusion:
            try:fusion.close()
            except Exception as error:result['transport_cleanup_error']=str(error)
        lease.release();write_json(output/'result.json',result)
    print(json.dumps(dict(result,receipt=str(output/'result.json')),indent=2))
    return 0 if result.get('status') in {'preview','deleted'} else 2


if __name__=='__main__':raise SystemExit(main())
