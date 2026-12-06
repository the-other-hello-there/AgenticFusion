"""Deletion boundary, changed-state and partial-failure tests; synthetic CAD only."""
import copy
import json
from pathlib import Path
import tempfile
from types import ModuleType,SimpleNamespace
import contextlib
import io
import json
import unittest
from unittest import mock

import benchmark_cleanup as cleanup


class CloudCleanupTests(unittest.TestCase):
    def setUp(self):
        self.events=[]
        root=SimpleNamespace(id='project-root')
        self.folder=SimpleNamespace(id='benchmark-folder',name='For Benchmarking',parentFolder=root,dataFiles=[],dataFolders=[])
        outside=SimpleNamespace(id='outside')
        self.folder_map={'benchmark-folder':self.folder}
        self.app=SimpleNamespace(documents=[])
        self.files={}
        def make(identity,children=()):
            file=SimpleNamespace(id=identity,name=identity,fileExtension='f2d' if identity=='drawing' else 'f3d',versionNumber=1,
                parentFolder=self.folder,isComplete=True,childReferences=[])
            def delete():
                self.events.append(('delete',identity))
                if getattr(file,'fail_delete',False):return False
                self.folder.dataFiles.remove(file);self.files.pop(identity,None);return True
            file.deleteMe=delete;self.folder.dataFiles.append(file);self.files[identity]=file
            return file
        self.model=make('model');self.drawing=make('drawing');self.drawing.childReferences=[self.model]
        foreign=SimpleNamespace(dataFile=SimpleNamespace(id='foreign'),isModified=True,name='User design')
        self.app.documents.append(foreign);self.foreign=foreign
        for file in (self.model,self.drawing):
            document=SimpleNamespace(dataFile=file,isModified=False,name=file.name)
            def close(save,document=document):
                self.events.append(('close',document.dataFile.id,save));self.app.documents.remove(document);return True
            document.close=close;self.app.documents.append(document)
        self.app.data=SimpleNamespace(findFolderById=self.folder_map.get,findFileById=self.files.get)
        core=ModuleType('adsk.core');core.Application=SimpleNamespace(get=lambda:self.app)
        adsk=ModuleType('adsk');adsk.__path__=[];adsk.core=core
        patch=mock.patch.dict('sys.modules',{'adsk':adsk,'adsk.core':core});patch.start();self.addCleanup(patch.stop)
        self.options={'folders':[{'folder_id':'benchmark-folder','parent_id':'project-root'}]}
    def preview(self):return cleanup.native_cleanup('preview',self.options)
    def delete(self,value):
        return cleanup.delete_cloud_sequence(value,self.step)
    def step(self,value):
        return cleanup.native_cleanup('delete',dict(self.options,inventory_sha256=cleanup.canonical_hash(value)))
    def test_preview_never_closes_or_deletes_and_foreign_work_is_excluded(self):
        value=self.preview();self.assertEqual(self.events,[])
        self.assertEqual({file['id'] for file in value['files']},{'model','drawing'})
        self.assertNotIn('foreign',{doc['file_id'] for doc in value['open_documents']})
    def test_explicit_delete_closes_exact_targets_and_deletes_referencing_drawing_first(self):
        result=self.delete(self.preview())
        self.assertEqual(result['status'],'deleted')
        self.assertEqual(self.events,[('close','drawing',False),('delete','drawing'),('close','model',False),('delete','model')])
        self.assertEqual(self.app.documents,[self.foreign])
    def test_changed_version_added_file_renamed_folder_or_unsaved_edit_blocks_before_mutation(self):
        for mode in ('version','modified','folder','upload'):
            with self.subTest(mode=mode):
                value=self.preview()
                if mode=='version':self.model.versionNumber=2
                elif mode=='modified':self.app.documents[-1].isModified=True
                elif mode=='folder':self.folder.name='Other folder'
                else:self.model.isComplete=False
                with self.assertRaises(RuntimeError):self.step(value)
                self.assertEqual(self.events,[])
                self.model.versionNumber=1;self.app.documents[-1].isModified=False;self.folder.name='For Benchmarking';self.model.isComplete=True
    def test_known_unsaved_edits_and_pending_upload_cannot_be_discarded(self):
        self.app.documents[-1].isModified=True
        with self.assertRaisesRegex(RuntimeError,'unsaved'):self.step(self.preview())
        self.assertEqual(self.events,[])
    def test_partial_cloud_failure_reports_exact_deletion_and_retains_remaining_files(self):
        self.model.fail_delete=True
        result=self.delete(self.preview())
        self.assertEqual(result['status'],'partial');self.assertEqual(result['deleted'],['drawing'])
        self.assertEqual(result['failed'][0]['id'],'model');self.assertIn('model',self.files)
        self.assertIn(self.foreign,self.app.documents)
    def test_reference_cycle_blocks_before_any_close_or_delete(self):
        self.model.childReferences=[self.drawing]
        with self.assertRaisesRegex(RuntimeError,'Cyclic'):self.step(self.preview())
        self.assertEqual(self.events,[])
    def test_change_between_native_steps_preserves_exact_partial_journal(self):
        count=0;receipts=[]
        def step(value):
            nonlocal count
            count+=1
            if count==2:self.model.versionNumber=2
            return self.step(value)
        result=cleanup.delete_cloud_sequence(self.preview(),step,lambda value:receipts.append(json.loads(json.dumps(value))))
        self.assertEqual(result['status'],'partial');self.assertEqual(result['deleted'],['drawing'])
        self.assertIn('changed after review',result['failed'][0]['error'])
        self.assertEqual(receipts[-1]['deleted'],['drawing']);self.assertIn('model',self.files)
    def test_empty_nested_folders_are_deleted_leaf_first_and_root_is_retained(self):
        def folder(identity,parent):
            child=SimpleNamespace(id=identity,name=identity,parentFolder=parent,dataFiles=[],dataFolders=[])
            parent.dataFolders.append(child);self.folder_map[identity]=child
            def delete():self.events.append(('folder',identity));parent.dataFolders.remove(child);return True
            child.deleteMe=delete;return child
        parent=folder('parent',self.folder);folder('leaf',parent)
        result=self.delete(self.preview())
        self.assertEqual(result['status'],'deleted');self.assertEqual(result['deleted_folders'],['leaf','parent'])
        self.assertEqual(self.folder.dataFolders,[]);self.assertIn('benchmark-folder',self.folder_map)
    def test_no_progress_does_not_loop_or_report_success(self):
        operation=mock.Mock(return_value={'status':'in_progress','deleted':[],'closed':[],'deleted_folders':[],'failed':[]})
        result=cleanup.delete_cloud_sequence(self.preview(),operation)
        self.assertEqual(result['status'],'blocked');operation.assert_called_once()


class LocalCleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='benchmark cleanup fixture ');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.local=self.root/'Benchmarking/For Benchmarking';self.local.mkdir(parents=True)
        self.source=self.root/'Benchmarking/source.py';self.source.write_text('must remain')
        self.result=self.local/'run/report.json';self.result.parent.mkdir();self.result.write_text('preserved output')
        patch=mock.patch.object(cleanup,'ROOT',self.root);patch.start();self.addCleanup(patch.stop)
    def test_exact_reviewed_root_is_deleted_only_after_cloud_success(self):
        calls=[];reviewed=cleanup.local_inventory(self.local)
        result=cleanup.perform_delete(self.local,reviewed,lambda:(calls.append('cloud') or {'status':'deleted'}))
        self.assertEqual(calls,['cloud']);self.assertTrue(result['local_deleted']);self.assertFalse(self.local.exists())
        self.assertEqual(self.source.read_text(),'must remain')
    def test_partial_cloud_failure_preserves_every_local_byte(self):
        before=cleanup.local_inventory(self.local)
        result=cleanup.perform_delete(self.local,before,lambda:{'status':'partial','deleted':['drawing'],'failed':['model']})
        self.assertFalse(result['local_deleted']);self.assertEqual(cleanup.local_inventory(self.local),before)
    def test_changed_local_output_blocks_before_cloud_deletion(self):
        before=cleanup.local_inventory(self.local);self.result.write_text('new user output')
        cloud=mock.Mock()
        with self.assertRaisesRegex(ValueError,'changed'):cleanup.perform_delete(self.local,before,cloud)
        cloud.assert_not_called();self.assertEqual(self.result.read_text(),'new user output')
    def test_changes_during_cloud_deletion_are_retained_and_reported_partial(self):
        before=cleanup.local_inventory(self.local)
        def cloud():self.result.write_text('concurrent result');return {'status':'deleted'}
        result=cleanup.perform_delete(self.local,before,cloud)
        self.assertEqual(result['status'],'partial');self.assertTrue(self.result.exists())
    def test_source_root_and_parent_paths_cannot_be_deletion_targets(self):
        for path in (self.root,self.local.parent,self.source,self.local/'run'):
            with self.subTest(path=path),self.assertRaises(ValueError):cleanup.local_inventory(path)
    def test_symlink_or_reparse_target_is_rejected(self):
        info=self.local.lstat()
        fake=SimpleNamespace(st_mode=info.st_mode,st_file_attributes=0x400)
        original=Path.lstat
        def lstat(path,*args,**kwargs):return fake if path==self.local else original(path,*args,**kwargs)
        with mock.patch.object(Path,'lstat',lstat),self.assertRaisesRegex(ValueError,'Reparse'):
            cleanup.local_inventory(self.local)
    def test_cleanup_entrypoint_passes_the_marker_and_concrete_folder_to_native_script(self):
        import autonomous_benchmark as bench
        registry=self.root/'registry.json';registry.write_text(json.dumps({'schema':1,'folders':[{'folder_id':'bound-folder','parent_id':'root'}]}))
        calls=[]
        class Fusion:
            active_unknown=False
            def __init__(self,*args):pass
            def connect(self):pass
            def probe(self,action):return {'process_id':123}
            def call_script(self,code,action,marker,read_only):
                compile(code,'native cleanup','exec')
                self_marker=repr(marker);assert self_marker in code
                assert "'folder_id': 'bound-folder'" in code
                calls.append(action);return {'files':[],'folders':[],'open_documents':[]}
            def close(self):pass
        with mock.patch.object(cleanup,'STATE',registry),mock.patch.object(cleanup,'RECEIPTS',self.root/'receipts'),mock.patch.object(cleanup,'LOCAL',self.local),\
             mock.patch.object(bench,'Fusion',Fusion):
            # Use the real lease at an isolated path; no machine-global state.
            original=bench.RunLease
            with mock.patch.object(bench,'RunLease',lambda:original(self.root/'isolated.lock')),mock.patch.object(bench,'process_start',return_value='fixture-birth'),contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(cleanup.main(['--action','preview']),0,output.getvalue())
        self.assertEqual(calls,['preview']);self.assertEqual(json.loads(output.getvalue())['status'],'preview')


if __name__=='__main__':unittest.main(verbosity=2)
