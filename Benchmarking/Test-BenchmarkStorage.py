"""Native save authorization/folder identity tests with SDK-shaped fault cases."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace,ModuleType
import unittest
from unittest import mock
import time

from benchmark_storage import native_storage

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('storage_fixtures',ROOT/'Benchmarking/Test-AutonomousBenchmark.py')
fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.NativeProbeLifecycleTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.fixture.probe('create');self.app=self.fixture.app;self.doc=self.app.activeDocument
        self.root=SimpleNamespace(id='project-root',dataFolders=[])
        self.folder=SimpleNamespace(id='benchmark-folder',name='For Benchmarking',parentFolder=self.root)
        self.root.dataFolders.append(self.folder)
        self.project=SimpleNamespace(id='project',name='Fixture project',rootFolder=self.root)
        self.app.data=SimpleNamespace(activeProject=self.project,activeHub=SimpleNamespace(id='hub'),
            findFolderById=lambda identity:self.folder if identity=='benchmark-folder' else None)
        self.options={'run_id':'owned-run','folder_id':'benchmark-folder','parent_id':'project-root','model_name':'Fixture saved bracket'}
        self.events=[]
        def save_as(name,folder,description,tag):
            event=self.app.documentSaving.fire(self.doc)
            self.events.append({'kind':'saveAs','cancelled':event.isOperationCancelled,'folder':folder.id})
            if event.isOperationCancelled:return False
            if getattr(self,'save_fails',False):return False
            self.doc.dataFile=SimpleNamespace(id='model-file',name=name,parentFolder=folder,versionNumber=1,isComplete=True)
            self.doc.name=name;self.doc.isModified=False;self.app.documentSaved.fire(self.doc);return True
        def save(description):
            event=self.app.documentSaving.fire(self.doc)
            self.events.append({'kind':'save','cancelled':event.isOperationCancelled})
            if event.isOperationCancelled:return False
            self.doc.dataFile.versionNumber+=1;self.doc.isModified=False;self.app.documentSaved.fire(self.doc);return True
        self.doc.saveAs=save_as;self.doc.save=save
    @property
    def record(self):return sys.modules['_agentic_fusion_benchmark_state'].documents['owned-run']
    def test_saved_source_is_created_only_through_controller_folder_authorization(self):
        result=native_storage('save_model',self.options)
        self.assertTrue(result['saved']);self.assertEqual(result['folder_id'],'benchmark-folder')
        self.assertTrue(self.doc.isValid);self.assertEqual(self.events,[{'kind':'saveAs','cancelled':False,'folder':'benchmark-folder'}])
        self.assertNotIn('authorized_save',self.record);self.assertNotIn('native_policy_violation',self.record)
    def test_agent_save_is_cancelled_even_inside_the_correct_folder(self):
        native_storage('save_model',self.options);self.doc.isModified=True
        self.assertFalse(self.doc.save('unauthorized direct save'))
        self.assertEqual(self.doc.dataFile.versionNumber,1)
        self.assertTrue(self.events[-1]['cancelled'])
    def test_unchanged_model_is_not_saved_again_but_parameter_edit_gets_a_new_version(self):
        native_storage('save_model',self.options);native_storage('save_model',self.options)
        self.assertEqual(len(self.events),1)
        self.doc.isModified=True;result=native_storage('save_model',self.options)
        self.assertEqual(result['version'],2);self.assertFalse(result['modified']);self.assertEqual(len(self.events),2)
    def test_failed_save_revokes_authorization_and_keeps_the_document_open(self):
        self.save_fails=True
        with self.assertRaisesRegex(RuntimeError,'returned false'):native_storage('save_model',self.options)
        self.assertNotIn('authorized_save',self.record);self.assertTrue(self.doc.isValid)
        self.assertIsNone(self.doc.dataFile)
    def test_foreign_folder_move_or_active_project_change_blocks_before_save(self):
        self.folder.name='Other name'
        with self.assertRaisesRegex(RuntimeError,'folder identity'):native_storage('save_model',self.options)
        self.assertEqual(self.events,[])
        self.folder.name='For Benchmarking';self.project.id='different-project'
        with self.assertRaisesRegex(RuntimeError,'project changed'):
            native_storage('folder',dict(self.options,project_id='project'))
    def test_foreign_saved_model_is_never_saved_as_or_adopted(self):
        self.doc.dataFile=SimpleNamespace(parentFolder=SimpleNamespace(id='outside'))
        with self.assertRaisesRegex(RuntimeError,'foreign save destination'):native_storage('save_model',self.options)
        self.assertEqual(self.events,[])
    def test_exact_explicit_folder_path_is_resolved_without_touching_its_contents(self):
        self.folder.existing_user_file=object()
        result=native_storage('folder',{'project_id':'project','hub_id':'hub'})
        self.assertEqual(result['folder_id'],'benchmark-folder');self.assertTrue(hasattr(self.folder,'existing_user_file'))
        self.assertEqual(self.events,[])
    def test_closed_owner_is_rejected_before_native_saving(self):
        self.doc.isValid=False
        with self.assertRaisesRegex(RuntimeError,'Exact owned'):native_storage('save_model',self.options)
        self.assertEqual(self.events,[])
    def test_expired_authorization_does_not_allow_a_save(self):
        native_storage('save_model',self.options);self.doc.isModified=True
        self.record['authorized_save']={'document':self.doc,'folder_id':self.folder.id,'expires':time.monotonic()-1}
        self.assertFalse(self.doc.save('expired'));self.assertEqual(self.doc.dataFile.versionNumber,1)
    def drawing_api(self,shape='legacy',complete=True,wrong_folder=False):
        native_storage('save_model',self.options)
        data=SimpleNamespace(id='drawing-file',name='Drawing',isComplete=complete,
            parentFolder=SimpleNamespace(id='outside') if wrong_folder else self.folder)
        drawing_doc=SimpleNamespace(name='Drawing',isValid=True,dataFile=None if shape=='offline' else data,
            documentReferences=[SimpleNamespace(referencedDocument=self.doc,dataFile=self.doc.dataFile)])
        class Documents(list):
            def open(documents,file,visible):
                self.events.append(('open',file.id));documents.append(drawing_doc);return drawing_doc
        self.app.documents=Documents(self.app.documents)
        def create(creation):
            self.events.append(('create-drawing',creation.units))
            if shape=='raise':raise RuntimeError('lost native result')
            if shape=='offline':return SimpleNamespace(offlineDocument=drawing_doc,onlineDocument=None)
            if shape=='online':return SimpleNamespace(offlineDocument=None,onlineDocument=data)
            return data
        api=ModuleType('adsk.drawing')
        api.DrawingCreationModes=SimpleNamespace(ManualDrawingCreationMode='manual')
        api.DrawingUnitTypes=SimpleNamespace(MillimeterDrawingUnitType='mm')
        api.DrawingManager=SimpleNamespace(get=lambda:SimpleNamespace(
            createDrawingInput=lambda source,mode:SimpleNamespace(),createDrawing=create))
        patch=mock.patch.dict(sys.modules,{'adsk.drawing':api});patch.start();self.addCleanup(patch.stop)
        patch=mock.patch.object(sys.modules['adsk'],'drawing',api);patch.start();self.addCleanup(patch.stop)
        return data,drawing_doc
    def test_native_drawing_legacy_online_and_offline_return_shapes(self):
        for shape in ('legacy','online','offline'):
            with self.subTest(shape=shape):
                self.record.pop('drawing_creation_started',None)
                data,doc=self.drawing_api(shape)
                result=native_storage('drawing_create',self.options)
                self.assertFalse(result['pending']);self.assertTrue(result['open'])
                self.assertEqual(self.record['drawing_documents'],[doc])
                self.assertNotIn('drawing_creation_authorized',self.record)
                with self.assertRaisesRegex(RuntimeError,'duplicate'):native_storage('drawing_create',self.options)
    def test_pending_drawing_is_not_opened_until_native_upload_completes(self):
        data,doc=self.drawing_api(complete=False)
        self.assertEqual(native_storage('drawing_create',self.options),{'pending':True})
        self.assertNotIn(('open','drawing-file'),self.events)
        data.isComplete=True
        self.assertTrue(native_storage('drawing_creation_status',self.options)['open'])
        self.assertEqual(self.events.count(('open','drawing-file')),1)
    def test_wrong_drawing_destination_preserves_actual_file_identity(self):
        data,doc=self.drawing_api(wrong_folder=True)
        with self.assertRaisesRegex(RuntimeError,'outside'):native_storage('drawing_create',self.options)
        self.assertEqual(self.record['drawing_created_file_identity'],{'id':'drawing-file','folder_id':'outside'})
        self.assertNotIn(('open','drawing-file'),self.events)
    def test_native_creation_exception_preserves_uncertainty_and_refuses_duplicate(self):
        self.drawing_api('raise')
        with self.assertRaisesRegex(RuntimeError,'lost native'):native_storage('drawing_create',self.options)
        self.assertTrue(self.record['native_operation_unknown'])
        with self.assertRaisesRegex(RuntimeError,'duplicate'):native_storage('drawing_create',self.options)


if __name__=='__main__':unittest.main(verbosity=2)
