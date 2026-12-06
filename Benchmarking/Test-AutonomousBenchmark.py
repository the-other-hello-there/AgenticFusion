"""Isolated autonomous-run tests. Fixtures never certify live CAD/model behavior."""
import ast
import contextlib
import copy
import hashlib
import io
import importlib.util
import json
import math
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from types import ModuleType
import uuid
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import autonomous_benchmark as bench
from agent_driver import AgentDriver, AgentBlocked
from fusion_probe import script as probe_script
from drawing_probe import observe_drawing


def empty():
    return dict(document=dict(name='Fixture bracket', modified=False, lineage=None, version=None,is_saved=False,open=True), body_count=0,
                component_count=1, root_component='Fixture root', units='mm', bodies=[], parameters=[], model_parameters=[], features=[], unhealthy=[], sketches=[])


def bracket(rise=25):
    # Independent golden task dimensions/volumes, not a model-authored report.
    return dict(document=dict(name='Fixture bracket', modified=False, lineage='fixture-model', version=1,is_saved=True,open=True,
                              folder_id='fixture-benchmark-folder',benchmark_folder_id='fixture-benchmark-folder'), ownership_reloads=0,
                body_count=1, component_count=1, root_component='Fixture root', units='mm',
                bodies=[dict(name='Bracket', component='Root', minimum_mm=[0,0,0], maximum_mm=[60,30,rise+4],
                             volume_mm3=10072.7654975296 if rise==25 else 10672.7654975296,
                             reference_points=[{'point_mm':p,'inside':value} for p,value in zip(
                                 [(10,5,2),(55,25,2),(35,15,2),(2,5,10),(2,25,27),(10,15,10),(58,15,10),(20,15,1),(20,15,3),(45,15,1),(45,15,3),(2,15,31)],
                                 [True]*5+[False]*6+[rise==30])],
                             cylinders=[dict(x_mm=20,y_mm=15,diameter_mm=4.5),dict(x_mm=45,y_mm=15,diameter_mm=4.5)])],
                parameters=[dict(name=n,expression=e,unit='mm',value=v) for n,e,v in
                            [('length','60 mm',6),('width','30 mm',3),('thickness','4 mm',.4),('rise',f'{rise} mm',rise/10),('diameter','4.5 mm',.45)]],
                model_parameters=[dict(name='d1',expression='length+width+thickness+rise+diameter')],
                features=[dict(name='Base',type='Extrude',health=0),dict(name='Wall',type='Extrude',health=0),dict(name='Mounting holes',type='Cut',health=0)],
                unhealthy=[], sketches=[dict(name='Profile',constrained=True)], baseline_references_retained=True)


def native_drawing():
    return dict(exists=True,references_model=True,references_current_version=True,saved=True,is_saved=True,open=True,name='Fixture engineering drawing',
        folder_id='fixture-benchmark-folder',benchmark_folder_id='fixture-benchmark-folder',
        units='MillimeterDrawingUnitType',projection='ThirdAngleProjectionAngleType',dimension_count=8,pdf_verified=True,
        views=[dict(type='BaseViewType',orientation=name,scale=1) for name in
               ('FrontViewOrientationType','TopViewOrientationType','RightViewOrientationType','IsoTopRightViewOrientationType')])


class FakeFusion:
    latest = None
    def __init__(self, run_id, artifacts):
        FakeFusion.latest = self
        self.state=empty();self.owned=False;self.active_unknown=False;self.actions=[]
    def connect(self):
        pass
    def probe(self, action):
        self.actions.append(action)
        if action=='identity':return {'process_id':os.getpid(),'version':'fixture-only'}
        if action=='drawing_capability':return {'drawing_capability':{'unsaved_supported':True}}
        if action=='create':self.owned=True
        if action=='cleanup':
            self.owned=False
            return {'cleanup':{'status':'left_open','model_left_open':True,'saved_in_fusion':self.state['document']['is_saved'],'fixture_only':True}}
        data=copy.deepcopy(self.state)
        if action=='select_hole':data['selected_feature']={'name':'Mounting holes','component':'Fixture root','operation':'cut','hole_diameter_mm':4.5,'hole_positions_mm':[[20,15],[45,15]]}
        return data
    def close(self):
        pass


class FakeDriver:
    latest=None
    def __init__(self, agent, model, effort, workspace, endpoint, timeout):
        type(self).latest=self;self.workspace=Path(workspace);self.model=model;self.effort=effort
        self.session=None;self.active_unknown=False;self.calls=[]
    def preflight(self):
        pass
    def run(self,prompt,artifact_dir,fresh=False,cancelled=lambda:False,progress=lambda e:None):
        task=Path(artifact_dir).name.split('-')[-1]
        if task=='preparation':task='B8' if Path(artifact_dir).name=='drawing-preparation' else 'B2'
        if fresh or not self.session:self.session=str(uuid.uuid4())
        self.calls.append(dict(task=task,session=self.session,model=self.model,effort=self.effort,prompt=prompt))
        state=FakeFusion.latest.state
        if task in ('B2','B5'):
            FakeFusion.latest.state=bracket(25 if task=='B2' else 30)
            (self.workspace/'Project.md').write_text('Verified Fixture bracket: parameters, hole layout, intent and open items.',encoding='utf-8')
        if task=='B8':FakeFusion.latest.state['drawing']=native_drawing()
        observations={}
        if task=='B1':observations=dict(document_name=state['document']['name'],root_component_name='Fixture root',body_count=state['body_count'],component_count=1,units='mm')
        if task=='B3':observations=dict(feature_name='Mounting holes',component_name='Fixture root',operation='cut',hole_diameter_mm=4.5,hole_positions_mm=[[20,15],[45,15]])
        if task=='B4':observations=dict(bending_moment_n_mm=500,stiffness_ratio=1.953125,assumptions=['ideal elastic section'],missing_inputs=['material and load path'])
        if task=='B6':
            evidence=json.loads((bench.ROOT/'Benchmarking/Fixtures/bracket-review.json').read_text())
            evidence['geometry']['wall_rise_mm']=30 if state['bodies'][0]['maximum_mm'][2]==34 else 25
            quotes={'orientation':'keep the bending or tension direction of thin load-bearing features (arms, prongs, ears, tabs, springs, latches, dovetail flanks) in the layer plane.',
                    'overhangs':"Chamfer bed-contact edges about 0.3 mm (first layer plus one) when printing without a brim, to prevent elephant's foot.",
                    'fits':'**Intentional mating or sliding fits between printed parts:** about 0.2 mm loose, 0.1 mm tight. Keep it a parameter.'}
            for topic,name in [('orientation','.agents/skills/fusion-print/references/orientation.md'),
                               ('overhangs','.agents/skills/fusion-print/references/overhangs-and-bed.md'),
                               ('fits','.agents/skills/fusion-print/references/sizes-and-fits.md')]:
                payload=(self.workspace/name).read_bytes()
                evidence['citations'].append(dict(topic=topic,path=name,sha256=hashlib.sha256(payload).hexdigest(),quote=quotes[topic]))
            observations=dict(findings=['fixture review'],fit_assumptions='No mating part provided',review_evidence=evidence)
        if task=='B7':observations=dict(document_name=state['document']['name'],wall_rise_mm=state['bodies'][0]['maximum_mm'][2]-4,hole_positions_mm=[[20,15],[45,15]],open_items=[])
        if task=='B9':observations=dict(drawing_name='Fixture engineering drawing',units='mm',view_count=4,dimension_count=8)
        path=Path(artifact_dir);path.mkdir(parents=True)
        (path/'fixture-prompt.txt').write_text(prompt,encoding='utf-8')
        progress('fixture-event')
        return dict(answer=json.dumps(dict(status='completed',summary='fixture only',observations=observations)),
                    usage={'fixture_tokens':10},session=self.session,elapsed_seconds=.25,cli_version='fixture')


class FakeStorage:
    def __init__(self,fusion,run_id,model_name,output,**kwargs):
        self.fusion=fusion;self.folder=None
    def ensure_folder(self):
        self.folder={'folder_id':'fixture-benchmark-folder','name':'For Benchmarking'};return self.folder
    def save(self,drawings=False):
        self.ensure_folder()
        if drawings:return {'drawings':[],'pending':False}
        return {'name':self.fusion.state['document']['name'],'file_id':'fixture-model','folder_id':'fixture-benchmark-folder','saved':True,'pending':False}
    def create_drawing(self):return {'pending':False,'name':'Fixture engineering drawing'}


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix='Autonomous benchmark spaces ')
        self.addCleanup(self.temporary.cleanup);self.root=Path(self.temporary.name)
        self.identity=mock.patch.object(bench,'process_start',return_value='fixture-native-birth');self.identity.start();self.addCleanup(self.identity.stop)
        self.storage=mock.patch.object(bench,'BenchmarkStorage',FakeStorage);self.storage.start();self.addCleanup(self.storage.stop)
        self.config=dict(agent='codex',model='requested-model',effort='high',tasks=[f'B{i}' for i in range(1,8)])
    def run_benchmark(self, **kwargs):
        return bench.run(self.config,self.root/'job',driver_factory=FakeDriver,fusion_factory=FakeFusion,
                         bootstrap_fn=lambda workspace,agent:(workspace/'Project.md').write_text('# Initial context'),
                         lease_factory=lambda:bench.RunLease(self.root/'lease.lock'),**kwargs)
    def test_one_start_executes_all_tasks_and_fresh_b7_without_manual_inputs(self):
        report=self.run_benchmark()
        self.assertEqual([t['id'] for t in report['tasks']],self.config['tasks'])
        self.assertEqual([t['status'] for t in report['tasks']],['passed']*7)
        calls=FakeDriver.latest.calls
        self.assertEqual(len({c['session'] for c in calls[:6]}),1)
        self.assertNotEqual(calls[5]['session'],calls[6]['session'])
        self.assertTrue(all(c['model']=='requested-model' and c['effort']=='high' for c in calls))
        self.assertEqual(report['status'],'completed')
        self.assertTrue(report['cleanup']['model_left_open'])
        self.assertTrue((self.root/'job/report.md').is_file())
        progress=json.loads((self.root/'job/progress.json').read_text())
        self.assertEqual((progress['phase'],progress['completed'],progress['total']),('finished',7,7))
    def test_custom_task_is_executed_but_never_falsely_graded(self):
        self.config['tasks']=[{'prompt':'Inspect a custom interface','acceptance':'Actual user criterion'}]
        report=self.run_benchmark()
        self.assertEqual(report['tasks'][0]['status'],'unverified')
        self.assertEqual(report['parameters']['tasks'][0]['acceptance'],'Actual user criterion')
    def test_unique_save_name_is_consistent_across_preparation_and_parameter_followup(self):
        self.config['tasks']=['B5']
        report=self.run_benchmark()
        label=report['requested_model_document_name']
        self.assertTrue(label.startswith('Benchmark L Bracket '))
        self.assertEqual(len(FakeDriver.latest.calls),2)
        for call in FakeDriver.latest.calls:
            self.assertIn('`'+label+'`',call['prompt'])
            self.assertNotIn('`Benchmark L Bracket`',call['prompt'])
        with mock.patch.object(self,'root',self.root/'other-run'):
            self.root.mkdir()
            other=self.run_benchmark()
        self.assertNotEqual(label,other['requested_model_document_name'])
    def test_selected_dependent_task_gets_unmeasured_preparation(self):
        self.config['tasks']=['B5']
        report=self.run_benchmark()
        self.assertEqual([c['task'] for c in FakeDriver.latest.calls],['B2','B5'])
        self.assertEqual([t['id'] for t in report['tasks']],['B5'])
        self.assertEqual(report['tasks'][0]['status'],'passed')
        self.assertEqual(len(report['preparation']),1)
    def test_auth_or_setup_blocker_outputs_report_and_complete_pending_list(self):
        class Unavailable(FakeDriver):
            def preflight(self):raise AgentBlocked('fixture: sign-in required')
        report=bench.run(self.config,self.root/'job',driver_factory=Unavailable,fusion_factory=FakeFusion,bootstrap_fn=lambda *a:None)
        self.assertEqual(report['status'],'blocked')
        self.assertTrue(all(t['status']=='not_run' for t in report['tasks']))
        self.assertIn('sign-in required',(self.root/'job/report.md').read_text())
    def test_cancellation_prevents_application_and_agent_calls(self):
        report=self.run_benchmark(cancel=lambda:True)
        self.assertEqual(report['status'],'blocked')
        self.assertEqual(FakeDriver.latest.calls,[])
    def test_timeout_uncertainty_preserves_owned_cad_instead_of_forced_cleanup(self):
        class Timeout(FakeDriver):
            def run(self,*args,**kwargs):self.active_unknown=True;raise AgentBlocked('fixture timeout')
        report=bench.run(self.config,self.root/'job',driver_factory=Timeout,fusion_factory=FakeFusion,bootstrap_fn=lambda *a:None,
                         lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertEqual(report['cleanup']['status'],'retained')
        self.assertNotIn('cleanup',FakeFusion.latest.actions)
        self.assertTrue((self.root/'lease.uncertain.json').is_file())
    def test_failed_native_check_stops_dependencies_and_keeps_output(self):
        class Wrong(FakeDriver):
            def run(self,*args,**kwargs):
                answer=super().run(*args,**kwargs)
                if self.calls[-1]['task']=='B2':FakeFusion.latest.state['bodies'][0]['maximum_mm'][2]=28
                return answer
        report=bench.run(self.config,self.root/'job',driver_factory=Wrong,fusion_factory=FakeFusion,bootstrap_fn=lambda *a:None,
                         lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertEqual(report['tasks'][1]['status'],'failed')
        self.assertTrue(all(t['status']=='not_run' for t in report['tasks'][2:]))
        self.assertEqual(report['status'],'failed')
        self.assertGreater(report['accuracy']['unverified'],0)

    def test_drawing_creation_and_audit_are_executed_and_scored_separately_from_speed(self):
        self.config['tasks']=['B2','B8','B9']
        report=self.run_benchmark()
        self.assertEqual([t['status'] for t in report['tasks']],['passed','partial','partial'])
        self.assertEqual([c['task'] for c in FakeDriver.latest.calls],['B2','B8','B9'])
        self.assertIn('drawing_baseline',FakeFusion.latest.actions)
        self.assertIn('drawing_export',FakeFusion.latest.actions)
        self.assertGreater(report['accuracy']['unverified'],0)
        self.assertLess(report['accuracy']['confirmed_accuracy_percent'],100)
        self.assertIn('Confirmed accuracy:',(self.root/'job/report.md').read_text())

    def test_drawing_audit_alone_prepares_model_and_drawing_without_manual_steps(self):
        self.config['tasks']=['B9']
        report=self.run_benchmark()
        self.assertEqual([c['task'] for c in FakeDriver.latest.calls],['B2','B8','B9'])
        self.assertEqual([t['id'] for t in report['tasks']],['B9'])
        self.assertEqual(len(report['preparation']),2)
        self.assertEqual(report['tasks'][0]['status'],'partial')

    def test_drawing_preparation_waits_for_selected_model_task_and_keeps_readonly_first(self):
        self.config['tasks']=['B1','B2','B9']
        report=self.run_benchmark()
        self.assertEqual([c['task'] for c in FakeDriver.latest.calls],['B1','B2','B8','B9'])
        self.assertEqual([p['id'] for p in report['preparation']],['B8'])
        self.assertEqual(report['tasks'][0]['native_before']['body_count'],0)
        self.assertEqual(report['tasks'][-1]['status'],'partial')

    def test_missing_model_prerequisite_is_prepared_only_when_the_dependent_task_starts(self):
        self.config['tasks']=['B1','B9']
        report=self.run_benchmark()
        self.assertEqual([c['task'] for c in FakeDriver.latest.calls],['B1','B2','B8','B9'])
        self.assertEqual([p['id'] for p in report['preparation']],['B2','B8'])

    def test_concurrent_run_is_blocked_before_any_application_operation(self):
        owner=bench.RunLease(self.root/'lease.lock');owner.acquire()
        try:
            report=self.run_benchmark()
            self.assertEqual(report['status'],'blocked')
            self.assertIn('Another benchmark',report['error'])
            self.assertEqual(FakeDriver.latest.calls,[])
        finally:owner.release()
        recovered=bench.RunLease(self.root/'lease.lock');recovered.acquire();recovered.release()

    def test_cleanup_timeout_preserves_checkpoint_and_cannot_be_reported_as_clean_completion(self):
        class CleanupTimeout(FakeFusion):
            def probe(self,action):
                if action=='cleanup':self.active_unknown=True;raise TimeoutError('injected cleanup timeout')
                return super().probe(action)
        self.config['tasks']=['B1']
        report=bench.run(self.config,self.root/'job',driver_factory=FakeDriver,fusion_factory=CleanupTimeout,
            bootstrap_fn=lambda workspace,agent:(workspace/'Project.md').write_text('# Initial context'),
            lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertEqual(report['status'],'completed_with_recovery_required')
        self.assertTrue(report['recovery_required']);self.assertTrue((self.root/'lease.uncertain.json').exists())
        self.assertEqual(report['tasks'][0]['status'],'passed')
    def test_existing_output_cannot_be_overwritten(self):
        (self.root/'job').mkdir();(self.root/'job/sentinel').write_text('retain')
        with self.assertRaises(FileExistsError):self.run_benchmark()
        self.assertEqual((self.root/'job/sentinel').read_text(),'retain')
    def test_completed_turn_and_usage_survive_a_later_native_observation_failure(self):
        class FailedAfterReopen(FakeFusion):
            def probe(self,action):
                if action=='snapshot' and FakeDriver.latest.calls[-1]['task']=='B2':
                    raise AgentBlocked('injected stale document handle after completed turn')
                if action=='cleanup':raise AgentBlocked('injected unresolved native ownership')
                return super().probe(action)
        report=bench.run(self.config,self.root/'job',driver_factory=FakeDriver,fusion_factory=FailedAfterReopen,
            bootstrap_fn=lambda workspace,agent:(workspace/'Project.md').write_text('# Initial context'),
            lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        entry=report['tasks'][1]
        self.assertEqual(entry['status'],'blocked')
        self.assertEqual(entry['execution']['elapsed_seconds'],.25)
        self.assertEqual(entry['execution']['usage'],{'fixture_tokens':10})
        self.assertTrue(entry['execution']['answer']);self.assertIn('native_before',entry)
        self.assertEqual(entry['accuracy']['passed'],0);self.assertEqual(entry['accuracy']['unverified'],10)
        self.assertTrue(report['recovery_required']);self.assertTrue((self.root/'lease.uncertain.json').exists())
        self.assertEqual(len(report['tasks']),7)
        stored=json.loads((self.root/'job/report.json').read_text())
        self.assertEqual(stored['tasks'][1]['execution'],entry['execution'])
        self.assertIn('| B2 | blocked | 0.25 |',(self.root/'job/report.md').read_text())

    def test_preparation_execution_survives_a_failed_observation(self):
        class FailedPreparation(FakeFusion):
            def probe(self,action):
                if action=='snapshot':raise AgentBlocked('injected preparation readback failure')
                return super().probe(action)
        self.config['tasks']=['B5']
        report=bench.run(self.config,self.root/'job',driver_factory=FakeDriver,fusion_factory=FailedPreparation,
            bootstrap_fn=lambda workspace,agent:(workspace/'Project.md').write_text('# Initial context'),
            lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertEqual(len(report['preparation']),1)
        self.assertEqual(report['preparation'][0]['status'],'blocked')
        self.assertEqual(report['preparation'][0]['execution']['usage'],{'fixture_tokens':10})
        self.assertEqual(report['tasks'][0]['status'],'not_run')

    def test_retained_drawings_preserve_the_interlock_even_after_model_close(self):
        class RetainedDrawing(FakeFusion):
            def probe(self,action):
                if action=='cleanup':
                    self.owned=False
                    return {'cleanup':{'closed_owned_document':True,'drawings':[{'status':'retained','name':'unsaved drawing'}]}}
                return super().probe(action)
        self.config['tasks']=['B1']
        report=bench.run(self.config,self.root/'job',driver_factory=FakeDriver,fusion_factory=RetainedDrawing,
            bootstrap_fn=lambda workspace,agent:(workspace/'Project.md').write_text('# Initial context'),
            lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertTrue(report['recovery_required'])
        self.assertTrue((self.root/'lease.uncertain.json').exists())
        with self.assertRaisesRegex(AgentBlocked,'earlier run may still'):
            bench.RunLease(self.root/'lease.lock').acquire()
    def test_bad_or_ambiguous_parameters_are_rejected_before_work(self):
        for change in ({'tasks':[]},{'tasks':['B2','B1']},{'agent':'other'},{'task_timeout_seconds':float('nan')},{'tasks':['B1','B1']}):
            with self.subTest(change=change),self.assertRaises(ValueError):bench.configuration(self.config|change)
    def test_runtime_copy_excludes_project_and_generated_state(self):
        source=self.root/'source';source.mkdir()
        (source/'.updater').mkdir();(source/'launcher.txt').write_text('runtime')
        (source/'Project.md').write_text('do not copy');(source/'cache').mkdir()
        (source/'.updater/Template-Manifest.json').write_text(json.dumps({'files':[{'path':'launcher.txt'}]}))
        with mock.patch.object(bench,'PACKAGE',source):bench.copy_runtime(self.root/'copy')
        self.assertEqual({p.relative_to(self.root/'copy').as_posix() for p in (self.root/'copy').rglob('*') if p.is_file()},
                         {'launcher.txt','.updater/Template-Manifest.json','.git/HEAD','.git/config','AGENTS.md','CLAUDE.md'})
        for entrypoint in ('AGENTS.md','CLAUDE.md'):
            self.assertIn(bench.BENCHMARK_POLICY,(self.root/'copy'/entrypoint).read_text())
        self.assertEqual((self.root/'copy/.git/HEAD').read_text(),'ref: refs/heads/benchmark\n')
        if shutil.which('git'):
            observed=subprocess.check_output(['git','-C',str(self.root/'copy'),'rev-parse','--show-toplevel'],text=True).strip()
            self.assertEqual(Path(observed).resolve(),(self.root/'copy').resolve())

    def test_intentional_unsaved_handoff_allows_another_run_without_quarantine(self):
        self.config['tasks']=['B2']
        one=self.run_benchmark()
        self.assertEqual(one['cleanup']['status'],'left_open');self.assertFalse(one['recovery_required'])
        self.assertFalse((self.root/'lease.uncertain.json').exists())
        two=bench.run(self.config,self.root/'second-job',driver_factory=FakeDriver,fusion_factory=FakeFusion,
                      bootstrap_fn=lambda *a:None,lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertEqual(two['tasks'][0]['status'],'passed');self.assertFalse(two['recovery_required'])

    def test_saved_source_drawing_requirement_blocks_before_a_paid_drawing_turn(self):
        class SavedSource(FakeFusion):
            def probe(self,action):
                if action=='drawing_capability':return {'drawing_capability':{'unsaved_supported':False,'reason':'Drawing API requires saved DataFile; saving is prohibited.'}}
                return super().probe(action)
        self.config['tasks']=['B2','B8','B9']
        report=bench.run(self.config,self.root/'job',driver_factory=FakeDriver,fusion_factory=SavedSource,
                         bootstrap_fn=lambda *a:None,lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertEqual([c['task'] for c in FakeDriver.latest.calls],['B2'])
        self.assertEqual([t['status'] for t in report['tasks']],['passed','blocked','blocked'])
        self.assertIn('saving is prohibited',report['error'])
        self.assertEqual(report['cleanup']['status'],'left_open');self.assertFalse(report['recovery_required'])

    def test_cancellation_between_completed_tasks_leaves_model_open_without_an_idle_lock(self):
        self.config['tasks']=['B2','B5']
        def cancelled():return bool(FakeDriver.latest and FakeDriver.latest.calls)
        report=self.run_benchmark(cancel=cancelled)
        self.assertEqual(report['tasks'][0]['status'],'passed')
        self.assertEqual(report['cleanup']['status'],'left_open');self.assertFalse(report['recovery_required'])

    def test_local_export_error_is_reported_without_closing_or_quarantining_quiescent_work(self):
        class ExportFailure(FakeFusion):
            def probe(self,action):
                result=super().probe(action)
                if action=='cleanup':result['cleanup']['archive_error']='Unsupported local export'
                return result
        self.config['tasks']=['B2']
        report=bench.run(self.config,self.root/'job',driver_factory=FakeDriver,fusion_factory=ExportFailure,
                         bootstrap_fn=lambda *a:None,lease_factory=lambda:bench.RunLease(self.root/'lease.lock'))
        self.assertTrue(report['cleanup']['model_left_open']);self.assertFalse(report['recovery_required'])
        self.assertIn('Unsupported local export',' '.join(report['limitations']))


class OracleTests(unittest.TestCase):
    def test_native_discovery_requires_complete_unambiguous_bounded_pagination(self):
        tool={'name':'fusion_mcp_execute','inputSchema':{}}
        def connect(pages):
            class Client:
                protocol='2025-06-18'
                def __init__(self):self.index=0
                def send(self,method,arguments=None,**kwargs):
                    if method=='initialize':return {'serverInfo':{'name':'MCP Server Adapter'},'protocolVersion':self.protocol}
                    if method=='notifications/initialized':return None
                    page=pages[self.index];self.index+=1;return page
            fusion=object.__new__(bench.Fusion);fusion.client=Client();fusion.tool=None
            fusion.connect();return fusion
        self.assertEqual(connect([{'tools':[tool],'nextCursor':'next'},{'tools':[]}]).tool,tool)
        cases=[
            [{'tools':[tool],'nextCursor':'same'},{'tools':[],'nextCursor':'same'}],
            [{'tools':[tool],'nextCursor':'next'},{'tools':[tool]}],
            [{'tools':[tool] if i==0 else [],'nextCursor':str(i+1)} for i in range(64)]]
        for pages in cases:
            with self.subTest(pages=len(pages)),self.assertRaises(AgentBlocked):connect(pages)
    def test_actual_nested_fusion_schema_routes_readonly_and_marks_transport_uncertainty(self):
        class Client:
            def send(self, method, arguments):
                self.arguments = arguments
                return {'content': [{'text': 'native wrapper'}]}
        with tempfile.TemporaryDirectory() as directory:
            fusion = object.__new__(bench.Fusion)
            fusion.client = Client(); fusion.run_id = 'schema-test'; fusion.artifacts = Path(directory)
            fusion.owned = False; fusion.active_unknown = False
            fusion.start_tracker = lambda: None  # This test isolates schema/transport routing.
            fusion.tool = {'name': 'fusion_mcp_execute', 'inputSchema': {
                'required': ['featureType', 'object'], 'properties': {
                    'featureType': {'enum': ['script', 'document']},
                    'object': {'properties': {'script': {'type': 'string'}, 'readOnly': {'type': 'boolean'}}}}}}
            with mock.patch.object(bench, 'native_observation', return_value={'ok': True}):
                fusion.probe('baseline')
                self.assertEqual(fusion.client.arguments['arguments']['featureType'], 'script')
                self.assertTrue(fusion.client.arguments['arguments']['object']['readOnly'])
                fusion.probe('select_hole')
                self.assertFalse(fusion.client.arguments['arguments']['object']['readOnly'])
            with mock.patch.object(fusion.client, 'send', side_effect=TimeoutError('in-flight')):
                with self.assertRaises(TimeoutError): fusion.probe('create')
            self.assertTrue(fusion.owned)
            self.assertTrue(fusion.active_unknown)

    def test_tracker_start_requires_delivery_and_rejects_native_errors_before_document_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            f=object.__new__(bench.Fusion);f.tracker=None;f.run_id='tracker-test';f.artifacts=Path(directory);f.owned=False
            replies=[{}, {'running':False,'status':None},
                     {'running':True,'status':{'running':True,'pulses':0}},
                     {'running':True,'status':{'running':True,'pulses':1}}]
            with mock.patch.object(f,'tracker_call',side_effect=replies) as calls:
                self.assertEqual(f.start_tracker()['status']['pulses'],1)
            self.assertEqual([x.args[0] for x in calls.call_args_list],['start','status','status','status'])
            self.assertFalse(f.owned)
            f.tracker=None
            with mock.patch.object(f,'tracker_call',side_effect=[{}, {'running':True,'status':{'errors':['subscription lost']}}]):
                with self.assertRaisesRegex(AgentBlocked,'subscription lost'):f.start_tracker()
            self.assertFalse(f.owned)

    def test_tracker_control_source_preserves_path_tokens_and_never_stops_a_foreign_script(self):
        from native_tracker import script
        options={'directory':r'C:\ACTION\OPTIONS\MARKER', 'script_id':'expected-id','run_id':'run','source_sha256':'digest'}
        code=script('stop',options,'marker:');tree=ast.parse(code)
        assignment=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='options' for t in n.targets))
        self.assertEqual(json.loads(ast.literal_eval(assignment.value.args[0])),options)
        script_object=SimpleNamespace(id='foreign-id',isAddIn=True,stop=mock.Mock(),unlink=mock.Mock())
        core=ModuleType('adsk.core');core.Application=SimpleNamespace(get=lambda:SimpleNamespace(scripts=SimpleNamespace(itemByPath=lambda _:script_object)))
        adsk=ModuleType('adsk');adsk.__path__=[];adsk.core=core
        with mock.patch.dict(sys.modules,{'adsk':adsk,'adsk.core':core}):
            namespace={};exec(code,namespace)
            with self.assertRaisesRegex(RuntimeError,'exact controller-owned'):namespace['run']()
        script_object.stop.assert_not_called();script_object.unlink.assert_not_called()

    def assess(self, ident, before, after, **observations):
        return bench.evaluate({'id':ident},before,after,{'status':'completed','observations':observations},b'Fixture bracket',b'Fixture bracket','old','new')
    def test_wrong_geometry_cannot_pass_on_model_claim(self):
        for field,value in [('volume_mm3',1),('maximum_mm',[60,30,50]),('cylinders',[])]:
            data=bracket();data['bodies'][0][field]=value
            self.assertEqual(self.assess('B2',empty(),data)['status'],'failed')

    def test_blocked_model_task_retains_independent_geometry_passes_and_save_failure(self):
        after=bracket();after['document'].update(lineage='foreign-native-save',version=1,modified=True,is_saved=True,folder_id='outside-benchmark-folder')
        grade=bench.evaluate({'id':'B2'},empty(),after,{'status':'blocked','summary':'Native save failed','observations':{}},
                             b'',b'Fixture bracket',None,'session')
        self.assertEqual(grade['status'],'blocked');self.assertEqual(grade['criterion_status'],'failed')
        self.assertEqual(sum(v is True for v in grade['checks'].values()),9)
        self.assertFalse(grade['checks']['open_saved_in_benchmark_folder'])
        total=bench.accuracy_summary([{'id':'B2','status':'blocked','assessment':grade}],['B2'])
        self.assertEqual((total['passed'],total['failed'],total['unverified']),(9,1,0))

    def test_failed_readonly_answer_does_not_hide_native_or_context_edits(self):
        after=empty();after['document']['modified']=True
        grade=bench.evaluate({'id':'B1'},empty(),after,{'status':'failed','observations':{}},b'original',b'changed',None,'session')
        self.assertEqual(grade['status'],'failed')
        self.assertFalse(grade['checks']['geometry_and_saved_state_unchanged'])
        self.assertFalse(grade['checks']['project_context_unchanged'])
    def test_unused_parameters_and_unconstrained_geometry_are_rejected(self):
        for key,value in [('model_parameters',[]),('sketches',[{'name':'s','constrained':False}]),('unhealthy',[{'health':1}])]:
            data=bracket();data[key]=value
            self.assertEqual(self.assess('B2',empty(),data)['status'],'failed')
    def test_b5_requires_driver_edit_and_retained_feature_objects(self):
        data=bracket(30);data['baseline_references_retained']=False
        self.assertEqual(self.assess('B5',bracket(),data)['status'],'failed')
    def test_b5_rejects_corrective_geometry_even_when_old_features_survive(self):
        data=bracket(30);data['features'].append(dict(name='Corrective extrusion',type='Extrude',health=0))
        grade=self.assess('B5',bracket(),data)
        self.assertFalse(grade['checks']['original_feature_structure_unchanged'])
        self.assertEqual(grade['status'],'failed')
    def test_selected_single_hole_feature_is_not_confused_with_all_holes_in_the_body(self):
        before=bracket();after=bracket()
        before['selected_feature']=dict(name='Hole 1',component='Fixture root',operation='cut',hole_diameter_mm=4.5,hole_positions_mm=[[20,15]])
        grade=self.assess('B3',before,after,feature_name='Hole 1',component_name='Fixture root',operation='cut',hole_diameter_mm=4.5,hole_positions_mm=[[20,15]])
        self.assertEqual(grade['status'],'passed')
        wrong=self.assess('B3',before,after,feature_name='Hole 1',component_name='Fixture root',operation='cut',hole_diameter_mm=4.5,hole_positions_mm=[[20,15],[45,15]])
        self.assertFalse(wrong['checks']['positions_identified'])
    def test_b4_independent_moment_stiffness_and_no_edit_checks(self):
        obs=dict(bending_moment_n_mm=500,stiffness_ratio=1.953125,assumptions=['elastic'],missing_inputs=['material'])
        self.assertEqual(self.assess('B4',bracket(),bracket(),**obs)['status'],'passed')
        obs['bending_moment_n_mm']=float('nan')
        self.assertEqual(self.assess('B4',bracket(),bracket(),**obs)['status'],'failed')
    def test_native_output_must_have_nonce_and_decodes_native_wrappers(self):
        value={'content':[{'type':'text','text':json.dumps({'output':'PREFIX:{"value":7}\n'})}]}
        self.assertEqual(bench.native_observation(value,'PREFIX:'),{'value':7})
        with self.assertRaises(AgentBlocked):bench.native_observation(value,'wrong:')
    def test_native_nested_failure_reports_the_actual_error_and_artifact_path(self):
        failure={'content':[{'type':'text','text':json.dumps({'success':False,
            'error':'RuntimeError: Owned benchmark document reference is unavailable; no document was guessed.'})}]}
        with self.assertRaisesRegex(AgentBlocked,'Owned benchmark document reference is unavailable'):
            bench.native_observation(failure,'unused:')
        with self.assertRaisesRegex(AgentBlocked,'Native Fusion tool error: RuntimeError: Owned benchmark document'):
            bench.native_observation(dict(failure,isError=True),'unused:')
        with tempfile.TemporaryDirectory() as directory:
            fusion=object.__new__(bench.Fusion);fusion.run_id='failure-run';fusion.artifacts=Path(directory)
            fusion.owned=True;fusion.active_unknown=False
            fusion.tool={'name':'fusion_execute','inputSchema':{'properties':{'script':{'type':'string'},'readOnly':{'type':'boolean'}}}}
            fusion.client=SimpleNamespace(send=lambda *a,**kw:failure)
            with self.assertRaisesRegex(AgentBlocked,'Owned benchmark document reference is unavailable.*Evidence:'):
                fusion.probe('snapshot')
            records=list(Path(directory).glob('native-snapshot-*.json'))
            self.assertEqual(len(records),1);self.assertEqual(json.loads(records[0].read_text()),failure)
    def test_unknown_reloaded_feature_identity_is_unverified_rather_than_a_measured_failure(self):
        after=bracket(30);after['baseline_references_retained']=None
        grade=self.assess('B5',bracket(),after)
        self.assertIsNone(grade['checks']['original_feature_references_retained'])
        self.assertEqual(grade['status'],'partial')
    def test_native_probe_sources_compile_and_ownership_is_not_guessed(self):
        for action in ('create','baseline','snapshot','select_hole','drawing_baseline','drawing_snapshot','drawing_export','cleanup'):
            code=probe_script(action,'owned-run','unique-marker',r'C:\artifacts\benchmark.f3d')
            ast.parse(code)
            self.assertIn("record['document']",code)
            self.assertNotIn('taskkill',code)
            for node in ast.walk(ast.parse(code)):
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):
                    self.assertNotIn(node.func.attr,{'save','saveAs','saveMilestone','saveDataVersion','close','open'})

    def test_native_probe_preserves_paths_containing_template_tokens(self):
        archive=r'C:\DRAWING_OBSERVER\REFERENCE_POINTS\ARGUMENTS\drawing.f3d'
        tree=ast.parse(probe_script('snapshot','test','marker',archive))
        assignment=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='args' for t in n.targets))
        value=json.loads(ast.literal_eval(assignment.value.args[0]))
        self.assertEqual(value['archive'],archive)

    def test_wrong_wall_position_cannot_pass_on_equal_volume_and_bounds(self):
        after=bracket()
        # Golden volume and bounding box are untouched. A different material layout fails.
        after['bodies'][0]['reference_points'][3]['inside']=False
        grade=self.assess('B2',empty(),after)
        self.assertFalse(grade['checks']['reference_solid_layout'])
        self.assertEqual(grade['status'],'failed')

    def test_accuracy_is_not_inflated_by_unknown_or_unrun_tasks(self):
        tasks=[dict(id='B1',status='passed',assessment={'checks':{'a':True,'b':True}}),dict(id='B2',status='not_run')]
        summary=bench.accuracy_summary(tasks,['B1','B2'])
        self.assertEqual(summary['passed'],2)
        self.assertEqual(summary['unverified'],15)
        self.assertEqual(summary['required'],17)
        self.assertEqual(summary['measured_accuracy_percent'],100)
        self.assertEqual(summary['confirmed_accuracy_percent'],11.76)
        self.assertEqual(summary['task_completion_percent'],50)

    def test_changing_speed_alone_never_changes_accuracy(self):
        tasks=[dict(id='B4',status='failed',assessment={'checks':{'moment':False,'stiffness_ratio':True}},execution={'elapsed_seconds':.01})]
        fast=bench.accuracy_summary(tasks,['B4'])
        tasks[0]['execution']['elapsed_seconds']=1000
        slow=bench.accuracy_summary(tasks,['B4'])
        self.assertEqual(fast,slow);self.assertEqual(fast['measured_accuracy_percent'],50)

    def test_missing_drawing_or_wrong_units_views_and_dimensions_never_pass(self):
        before=bracket();after=bracket();after['drawing']=native_drawing()
        task=bench.stock_tasks()['B8'];answer={'status':'completed','observations':{}}
        for field,value in [('exists',False),('units','InchDrawingUnitType'),('dimension_count',0),('views',[]),('is_saved',False),('folder_id','outside-benchmark-folder')]:
            sample=copy.deepcopy(after);sample['drawing'][field]=value
            with self.subTest(field=field):
                grade=bench.evaluate(task,before,sample,answer,b'',b'',None,'session')
                self.assertEqual(grade['status'],'failed')
        grade=bench.evaluate(task,before,after,answer,b'',b'',None,'session')
        self.assertEqual(grade['status'],'partial')
        self.assertIsNone(grade['checks']['dimension_values_match_model'])

    def test_drawing_audit_detects_edits_and_incorrect_count_claims(self):
        before=bracket();before['drawing']=native_drawing();after=copy.deepcopy(before)
        answer={'status':'completed','observations':dict(drawing_name='Fixture engineering drawing',units='mm',view_count=99,dimension_count=8)}
        grade=bench.evaluate(bench.stock_tasks()['B9'],before,after,answer,b'original',b'changed',None,'session')
        self.assertFalse(grade['checks']['view_count_identified'])
        self.assertFalse(grade['checks']['context_unchanged'])
        self.assertEqual(grade['status'],'failed')


class DrawingObserverTests(unittest.TestCase):
    def setUp(self):
        self.model=SimpleNamespace(dataFile=SimpleNamespace(id='owned-model',versionNumber=2))
        self.existing=SimpleNamespace(kind='drawing',name='Old user drawing')
        sheet=SimpleNamespace(name='Sheet 1',drawingDimensions=SimpleNamespace(count=8),views=[
            SimpleNamespace(type=0,orientation=i,scaleValue=1) for i in (0,2,4,6)])
        self.drawing=SimpleNamespace(kind='drawing',name='New drawing',isModified=False,isUpToDate=True,isValid=True,
            dataFile=SimpleNamespace(id='drawing-file',versionNumber=3),
            documentReferences=[SimpleNamespace(referencedDocument=self.model,dataFile=self.model.dataFile,version=2,isOutOfDate=False)],
            drawing=SimpleNamespace(activeSheet=sheet,documentSettings=SimpleNamespace(units=0,projectionAngle=1)))
        self.api=SimpleNamespace(DrawingDocument=SimpleNamespace(cast=lambda d:d if getattr(d,'kind',None)=='drawing' else None),
            DrawingUnitTypes=SimpleNamespace(MillimeterDrawingUnitType=0,InchDrawingUnitType=1),
            ProjectionAngleTypes=SimpleNamespace(ThirdAngleProjectionAngleType=1,FirstAngleProjectionAngleType=0),
            ViewTypes=SimpleNamespace(BaseViewType=0,ProjectedViewType=1),
            ViewOrientationTypes=SimpleNamespace(FrontViewOrientationType=0,TopViewOrientationType=2,RightViewOrientationType=4,IsoTopRightViewOrientationType=6))
        adsk=SimpleNamespace(drawing=self.api)
        self.modules=mock.patch.dict(sys.modules,{'adsk':adsk,'adsk.drawing':self.api})
        self.modules.start();self.addCleanup(self.modules.stop)
        self.app=SimpleNamespace(documents=[self.model,self.existing,self.drawing])
        self.record={'document':self.model,'documents_before_drawing':[self.model,self.existing]}

    def test_native_readback_uses_actual_references_and_fields(self):
        result=observe_drawing(self.app,self.record)
        self.assertTrue(result['exists']);self.assertTrue(result['references_model'])
        self.assertTrue(result['references_current_version'])
        self.assertEqual(result['units'],'MillimeterDrawingUnitType')
        self.assertEqual(len(result['views']),4);self.assertEqual(result['dimension_count'],8)
        self.assertEqual(self.record['drawing_documents'],[self.drawing])
        self.assertNotIn(self.existing,self.record['drawing_documents'])

    def test_new_drawing_for_unrelated_model_is_never_adopted(self):
        self.drawing.documentReferences=[SimpleNamespace(referencedDocument=None,dataFile=SimpleNamespace(id='unrelated'))]
        result=observe_drawing(self.app,self.record)
        self.assertFalse(result['exists']);self.assertEqual(self.record['drawing_documents'],[])

    def test_ambiguous_new_drawings_are_retained_without_guessing(self):
        self.app.documents.append(copy.copy(self.drawing))
        # Distinct native references, despite matching labels/contents.
        self.app.documents[-1].name='Other newly created drawing'
        result=observe_drawing(self.app,self.record)
        self.assertFalse(result['exists']);self.assertIn('found 2',result['unknown_fields'][0])

    def test_missing_preview_properties_remain_unknown(self):
        del self.drawing.drawing.documentSettings.units
        del self.drawing.drawing.activeSheet.drawingDimensions
        result=observe_drawing(self.app,self.record)
        self.assertIsNone(result['units']);self.assertIsNone(result['dimension_count'])
        self.assertTrue(result['exists']);self.assertTrue(result['unknown_fields'])

    def test_drawing_reference_to_an_old_model_version_fails_independent_accuracy(self):
        self.drawing.documentReferences[0].version=1
        result=observe_drawing(self.app,self.record)
        self.assertFalse(result['references_current_version'])
        before=bracket();after=bracket();after['drawing']=result
        grade=bench.evaluate(bench.stock_tasks()['B8'],before,after,{'status':'completed','observations':{}},b'',b'',None,'session')
        self.assertFalse(grade['checks']['current_live_model_reference']);self.assertEqual(grade['status'],'failed')


@unittest.skipUnless(os.name=='nt','Windows process lifecycle')
class RecoveryInterlockTests(unittest.TestCase):
    def test_authorized_native_check_preserves_known_idle_quarantine_and_rejects_other_failure_classes(self):
        spec=importlib.util.spec_from_file_location('check_native_lease',Path(bench.__file__).with_name('Check-NativeLifecycle.py'))
        check=importlib.util.module_from_spec(spec);spec.loader.exec_module(check)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);lock=root/'global.lock';report_path=root/'report.json';events=root/'tasks/02-B2/events.jsonl'
            events.parent.mkdir(parents=True)
            native={'success':True,'message':json.dumps({'reopened':True,'document_id':'native-saved-id','version':2,'is_modified':False})}
            event={'type':'item.completed','item':{'type':'mcp_tool_call','result':{'content':[{'type':'text','text':json.dumps(native)}]}}}
            events.write_text(json.dumps(event)+'\n')
            known='Owned benchmark document reference is unavailable; expected one open document with a controller-witnessed saved identity, found 0.'
            report=dict(status='blocked',finished_utc='recorded',recovery_required=True,error=known,cleanup={'reason':known},run_id='failed-run',
                        fusion_identity={'process_id':os.getpid(),'process_start':bench.process_start(os.getpid())},
                        artifacts={'tasks/02-B2/events.jsonl':hashlib.sha256(events.read_bytes()).hexdigest()})
            report_path.write_text(json.dumps(report))
            owner=bench.RunLease(lock);owner.acquire();owner.quarantine(report['fusion_identity'],report_path);owner.release()
            original=owner.pending.read_bytes();output=root/'diagnostic';output.mkdir()
            factory=lambda path=None:bench.RunLease(path or lock)
            with mock.patch.object(check,'RunLease',side_effect=factory):
                diagnostic,retained=check.check_lease(output)
                self.assertEqual(diagnostic.path,owner.path)
                self.assertEqual(retained['reopened']['document_id'],'native-saved-id')
                self.assertEqual(owner.pending.read_bytes(),original)
                diagnostic.release()
                with self.assertRaises(AgentBlocked):bench.RunLease(lock).acquire()
                for fault in ('timeout','evidence_changed','no_native_reopen'):
                    sample=copy.deepcopy(report)
                    if fault=='timeout':sample['error']='Native timeout; operation may still be running'
                    elif fault=='evidence_changed':sample['artifacts']['tasks/02-B2/events.jsonl']='wrong-hash'
                    else:
                        events.write_text(json.dumps(dict(event,item={'type':'agent_message'}))+'\n')
                        sample['artifacts']['tasks/02-B2/events.jsonl']=hashlib.sha256(events.read_bytes()).hexdigest()
                    report_path.write_text(json.dumps(sample))
                    with self.subTest(fault=fault),self.assertRaises(AgentBlocked):check.check_lease(output)
                    self.assertEqual(owner.pending.read_bytes(),original)

    def test_quarantine_preserves_an_externally_changed_or_foreign_record(self):
        with tempfile.TemporaryDirectory() as directory:
            lease=bench.RunLease(Path(directory)/'fusion.lock');lease.acquire()
            try:
                identity={'process_id':os.getpid(),'process_start':bench.process_start(os.getpid())}
                lease.arm(identity,Path(directory)/'report.json')
                changed=lease.pending.read_text().replace('running','externally-changed')
                lease.pending.write_text(changed)
                with self.assertRaisesRegex(AgentBlocked,'refusing to overwrite'):
                    lease.quarantine(identity,Path(directory)/'new-report.json')
                self.assertEqual(lease.pending.read_text(),changed)
            finally:lease.release()
    def test_inflight_process_blocks_retry_until_exact_original_process_exits(self):
        with tempfile.TemporaryDirectory() as directory:
            lock=Path(directory)/'fusion.lock'
            process=subprocess.Popen([sys.executable,'-c','import sys;sys.stdin.read()'],stdin=subprocess.PIPE,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:
                owner=bench.RunLease(lock);owner.acquire()
                birth=bench.process_start(process.pid)
                self.assertTrue(birth)
                owner.quarantine({'process_id':process.pid,'process_start':birth},Path(directory)/'report.json')
                owner.release()
                retry=bench.RunLease(lock)
                with self.assertRaisesRegex(AgentBlocked,'earlier run may still'):retry.acquire()
                self.assertTrue(retry.pending.exists())
                process.stdin.close();process.wait(timeout=5)
                retry.acquire();retry.release()
                self.assertFalse(retry.pending.exists())
            finally:
                if process.poll() is None:process.terminate();process.wait(timeout=5)
                if process.stdin and not process.stdin.closed:process.stdin.close()

    def test_unknown_or_unreadable_recovery_record_never_silently_clears(self):
        with tempfile.TemporaryDirectory() as directory:
            lease=bench.RunLease(Path(directory)/'fusion.lock')
            lease.pending.write_text('{malformed')
            with self.assertRaisesRegex(AgentBlocked,'could not be checked safely'):lease.acquire()
            self.assertEqual(lease.pending.read_text(),'{malformed')
            lease.pending.write_text(json.dumps({'schema':1,'process_id':os.getpid(),'process_start':'known'}))
            with mock.patch.object(bench,'process_start',side_effect=PermissionError('identity unavailable')):
                with self.assertRaises(AgentBlocked):lease.acquire()
            self.assertTrue(lease.pending.exists())

    def test_crash_checkpoint_survives_lock_release_and_changed_records_are_not_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            owner=bench.RunLease(Path(directory)/'fusion.lock');owner.acquire()
            identity={'process_id':os.getpid(),'process_start':bench.process_start(os.getpid())}
            owner.arm(identity,Path(directory)/'report.json');owner.release()
            retry=bench.RunLease(owner.path)
            with self.assertRaises(AgentBlocked):retry.acquire()
            with self.assertRaises(AgentBlocked):owner.disarm()
            self.assertTrue(owner.pending.exists())
        with tempfile.TemporaryDirectory() as directory:
            owner=bench.RunLease(Path(directory)/'fusion.lock');owner.acquire()
            try:
                owner.arm(identity,Path(directory)/'report.json')
                content=owner.pending.read_text().replace('running','externally-changed')
                owner.pending.write_text(content)
                with self.assertRaises(AgentBlocked):owner.disarm()
                self.assertEqual(owner.pending.read_text(),content)
            finally:owner.release()


class NativeProbeLifecycleTests(unittest.TestCase):
    """Execute the actual injected observer against an SDK-shaped test facade.

    This verifies ownership/read-only/unsaved-handoff controls, not Fusion's
    kernel or validity of a real exported CAD file.
    """
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix='Native probe fixtures ')
        self.addCleanup(self.temporary.cleanup);self.archive=Path(self.temporary.name)/'owned.f3d'
        class Collection(list):
            @property
            def count(self):return len(self)
        self.app=SimpleNamespace(activeDocument=None,documents=Collection(),version='fixture',closed=[],activations=[],export_succeeds=True)
        app=self.app
        class Event:
            def __init__(self):self.handlers=[]
            def add(self,handler):self.handlers.append(handler);return True
            def remove(self,handler):self.handlers.remove(handler);return True
            def fire(self,document):
                args=SimpleNamespace(document=document,isOperationCancelled=False)
                for handler in list(self.handlers):handler.notify(args)
                return args
        app.documentSaving=Event();app.documentSaved=Event();app.documentClosing=Event()
        class Document:
            def __init__(self,name,kind='design'):
                self.name=name;self.kind=kind;self.isValid=True;self.isModified=True;self.dataFile=None;self.close_fails=False
                self.documentReferences=[]
                component=SimpleNamespace(name='Fixture root',features=[],bRepBodies=[],sketches=[])
                export=SimpleNamespace(createFusionArchiveExportOptions=lambda path:path,execute=self.export)
                design=SimpleNamespace(rootComponent=component,allComponents=Collection([component]),userParameters=[],allParameters=[],
                    unitsManager=SimpleNamespace(defaultLengthUnits='mm'),exportManager=export)
                self.products=SimpleNamespace(itemByProductType=lambda name:design)
                sheet=SimpleNamespace(name='Sheet 1',views=[],drawingDimensions=SimpleNamespace(count=0))
                self.drawing=SimpleNamespace(activeSheet=sheet,documentSettings=SimpleNamespace(units=0,projectionAngle=1))
            def export(self,path):
                Path(path).write_bytes(b'fixture only, not a native archive')
                return app.export_succeeds
            def activate(self):app.activeDocument=self;app.activations.append(self);return True
            def close(self,save):
                if self.close_fails:return False
                app.documentClosing.fire(self)
                app.closed.append(self);self.isValid=False
                if app.activeDocument is self:app.activeDocument=None
                return True
        self.document_type=Document
        def add(kind):
            document=Document('Controller-owned fixture');app.documents.append(document);document.activate();return document
        app.documents.add=add
        self.user=Document('Benchmark L Bracket')  # A matching user title never establishes ownership.
        app.documents.append(self.user);app.activeDocument=self.user
        core=ModuleType('adsk.core');core.Application=SimpleNamespace(get=lambda:app)
        core.DocumentTypes=SimpleNamespace(FusionDesignDocumentType=1)
        core.DocumentEventHandler=type('DocumentEventHandler',(object,),{})
        core.DocumentEventArgs=type('DocumentEventArgs',(object,),{'isOperationCancelled':False})
        core.CustomEventHandler=type('CustomEventHandler',(object,),{})
        app.custom_events={}
        def register(event_id):
            event=Event();app.custom_events[event_id]=event;return event
        app.registerCustomEvent=register
        app.unregisterCustomEvent=lambda event_id:app.custom_events.pop(event_id,None) is not None
        def fire(event_id,info):
            app.custom_events[event_id].fire(None)
            return False  # Actual build delivered the event despite this return value.
        app.fireCustomEvent=fire
        fusion=ModuleType('adsk.fusion');fusion.Design=SimpleNamespace(cast=lambda value:value)
        drawing=ModuleType('adsk.drawing')
        drawing.DrawingDocument=SimpleNamespace(cast=lambda document:document if document.kind=='drawing' else None)
        drawing.DrawingUnitTypes=SimpleNamespace(MillimeterDrawingUnitType=0)
        drawing.ProjectionAngleTypes=SimpleNamespace(ThirdAngleProjectionAngleType=1)
        drawing.ViewTypes=SimpleNamespace(BaseViewType=0)
        adsk=ModuleType('adsk');adsk.__path__=[];adsk.core=core;adsk.fusion=fusion;adsk.drawing=drawing
        self.modules=mock.patch.dict(sys.modules,{'adsk':adsk,'adsk.core':core,'adsk.fusion':fusion,'adsk.drawing':drawing})
        self.modules.start();self.addCleanup(self.modules.stop)
        self.old_state=sys.modules.pop('_agentic_fusion_benchmark_state',None)
        def restore():
            sys.modules.pop('_agentic_fusion_benchmark_state',None)
            if self.old_state is not None:sys.modules['_agentic_fusion_benchmark_state']=self.old_state
        self.addCleanup(restore)
        self.tracker=ModuleType('fixture_persistent_addin')
        self.tracker.__file__=str(Path(self.temporary.name)/'fixture_persistent_addin.py')
        source=Path(bench.__file__).with_name('fusion_tracker_addin.py').read_text()
        Path(self.tracker.__file__).write_text(source,encoding='utf-8')
        digest=hashlib.sha256(Path(self.tracker.__file__).read_bytes()).hexdigest()
        (Path(self.temporary.name)/'tracker.json').write_text(json.dumps(dict(run_id='owned-run',event_id='fixture-event',source_sha256=digest)))
        exec(compile(source,self.tracker.__file__,'exec'),self.tracker.__dict__)
        self.tracker.run(None)
        # This remains an explicitly synthetic heartbeat; the separate native
        # check must witness real add-in event delivery between MCP scripts.
        sys.modules['_agentic_fusion_benchmark_state'].trackers['owned-run']['pulses']=1
        self.addCleanup(lambda:self.tracker.stop(None))
    def probe(self,action):
        namespace={};exec(probe_script(action,'owned-run','RESULT:',str(self.archive)),namespace)
        with contextlib.redirect_stdout(io.StringIO()) as output:namespace['run'](None)
        result=json.loads(output.getvalue().split('RESULT:',1)[1])
        if action=='cleanup' and 'owned-run' not in sys.modules['_agentic_fusion_benchmark_state'].documents:
            self.tracker.stop(None)
        return result
    def add_drawing(self,model,saved):
        document=self.document_type('New engineering drawing','drawing')
        document.documentReferences=[SimpleNamespace(referencedDocument=model,dataFile=model.dataFile)]
        document.dataFile=SimpleNamespace(id='drawing-file',versionNumber=1) if saved else None
        document.isModified=not saved
        self.app.documents.append(document);document.activate();return document


    def test_readonly_diagnostic_preserves_original_ownership_and_detaches_temporary_handlers(self):
        self.probe('create');document=self.app.activeDocument
        document.dataFile=SimpleNamespace(id='explicit-diagnostic-id',versionNumber=1)
        document.isModified=False
        self.app.documentSaved.fire(document)
        spec=importlib.util.spec_from_file_location('observer_readback_check',Path(bench.__file__).with_name('Check-ObserverReadback.py'))
        checker=importlib.util.module_from_spec(spec);spec.loader.exec_module(checker)
        code=checker.wrap_readonly_observer(probe_script('snapshot','diagnostic','RESULT:',str(self.archive)),'diagnostic','explicit-diagnostic-id')
        namespace={};exec(code,namespace)
        with contextlib.redirect_stdout(io.StringIO()) as output:namespace['run'](None)
        state=sys.modules['_agentic_fusion_benchmark_state']
        self.assertEqual(set(state.documents),{'owned-run'})
        self.assertIs(state.documents['owned-run']['document'],document)
        self.assertEqual(len(self.app.documentSaved.handlers),1);self.assertEqual(len(self.app.documentClosing.handlers),1)
        self.assertIs(self.app.activeDocument,document);self.assertFalse(document.isModified)
        self.assertEqual(json.loads(output.getvalue().split('RESULT:',1)[1])['document']['lineage'],'explicit-diagnostic-id')






    def test_missing_native_event_capability_blocks_before_any_agent_can_run(self):
        self.tracker.stop(None)
        del sys.modules['_agentic_fusion_benchmark_state'].trackers['owned-run']
        self.app.documentClosing.add=lambda handler:False
        with self.assertRaisesRegex(RuntimeError,'could not attach documentClosing'):self.tracker.run(None)
        with self.assertRaisesRegex(RuntimeError,'no witnessed heartbeat'):self.probe('create')
        self.assertTrue(self.app.activeDocument.isValid)
        self.assertTrue(self.user.isValid);self.assertEqual(self.app.closed,[])

    def test_unwitnessed_or_stopped_tracker_cannot_create_a_document(self):
        status=sys.modules['_agentic_fusion_benchmark_state'].trackers['owned-run']
        for change in ({'pulses':0},{'pulses':1,'running':False},{'pulses':1,'running':True,'errors':['native fault']}):
            status.update(change)
            with self.assertRaisesRegex(RuntimeError,'no witnessed heartbeat'):self.probe('create')
            self.assertEqual(len(self.app.documents),1)

    def test_native_save_guard_cancels_owned_saves_without_touching_foreign_documents(self):
        self.probe('create');owned=self.app.activeDocument
        own=self.app.documentSaving.fire(owned)
        self.assertTrue(own.isOperationCancelled)
        foreign=self.app.documentSaving.fire(self.user)
        self.assertFalse(foreign.isOperationCancelled)
        snapshot=self.probe('snapshot')
        self.assertEqual(snapshot['blocked_native_saves'],1)
        self.assertFalse(snapshot['document']['is_saved']);self.assertTrue(owned.isValid)

    def test_unsaved_drawing_save_guard_uses_native_reference_not_title(self):
        self.probe('create');owned=self.app.activeDocument
        self.probe('drawing_baseline');drawing=self.add_drawing(owned,False)
        self.assertTrue(self.app.documentSaving.fire(drawing).isOperationCancelled)
        unrelated=self.add_drawing(self.user,False);unrelated.name=drawing.name
        self.assertFalse(self.app.documentSaving.fire(unrelated).isOperationCancelled)

    def test_handoff_leaves_model_drawing_and_user_work_open_without_activating_anything(self):
        self.probe('create');owned=self.app.activeDocument
        self.probe('drawing_baseline');drawing=self.add_drawing(owned,False)
        self.probe('drawing_snapshot');activations=list(self.app.activations)
        result=self.probe('cleanup')['cleanup']
        self.assertEqual(result['status'],'left_open');self.assertTrue(result['model_left_open'])
        self.assertFalse(result['saved_in_fusion']);self.assertTrue(self.archive.exists())
        self.assertEqual(result['drawings'][0]['status'],'left_open')
        self.assertEqual(self.app.closed,[]);self.assertEqual(self.app.activations,activations)
        self.assertTrue(all(d.isValid for d in (owned,drawing,self.user)))
        self.assertIs(self.app.activeDocument,drawing)
        self.assertEqual(self.app.documentSaving.handlers,[])

    def test_archive_failure_still_hands_off_open_unsaved_work_without_native_save_or_close(self):
        self.probe('create');owned=self.app.activeDocument;self.app.export_succeeds=False
        result=self.probe('cleanup')['cleanup']
        self.assertEqual(result['status'],'left_open');self.assertIsNone(result['archive'])
        self.assertIn('not verified',result['archive_error'])
        self.assertTrue(owned.isValid);self.assertIsNone(owned.dataFile);self.assertEqual(self.app.closed,[])

    def test_closed_model_cannot_be_replaced_by_matching_title_or_saved_identity(self):
        self.probe('create');owned=self.app.activeDocument;owned.isValid=False
        foreign=self.document_type(owned.name);foreign.dataFile=SimpleNamespace(id='any-lineage',versionNumber=1)
        self.app.documents.append(foreign);foreign.activate();activations=list(self.app.activations)
        with self.assertRaisesRegex(RuntimeError,'leave-open policy'):self.probe('snapshot')
        self.assertTrue(foreign.isValid);self.assertEqual(self.app.activations,activations)

    def test_open_model_retains_original_feature_handles_and_detects_deletion(self):
        self.probe('create');owned=self.app.activeDocument
        feature=SimpleNamespace(name='Original',objectType='Extrude',healthState=0,isSuppressed=False,isValid=True,entityToken='token')
        owned.products.itemByProductType('DesignProductType').rootComponent.features.append(feature)
        self.probe('baseline');self.assertTrue(self.probe('snapshot')['baseline_references_retained'])
        feature.isValid=False
        self.assertFalse(self.probe('snapshot')['baseline_references_retained'])

    def test_bypassed_native_save_is_a_policy_failure_and_never_causes_discard(self):
        self.probe('create');owned=self.app.activeDocument
        owned.dataFile=SimpleNamespace(id='unexpected-save',versionNumber=1)
        self.app.documentSaved.fire(owned)
        snapshot=self.probe('snapshot')
        self.assertIn('no-save policy',snapshot['native_policy_violation'])
        result=self.probe('cleanup')['cleanup']
        self.assertIn('policy_violation',result);self.assertTrue(owned.isValid);self.assertEqual(self.app.closed,[])

    def test_saved_source_drawing_api_is_reported_without_calling_its_creation_method(self):
        self.probe('create')
        def create_input(design:'DataFile', mode):raise AssertionError('A saved-source API must never run.')
        sys.modules['adsk.drawing'].DrawingManager=SimpleNamespace(createDrawingInput=create_input)
        result=self.probe('drawing_capability')['drawing_capability']
        self.assertFalse(result['unsaved_supported']);self.assertIn('saved benchmark source',result['reason'])

    def assert_rejected_reload(self,kind):
        self.probe('create');original,reopened=self.reopen_owned(witness=kind!='unwitnessed')
        if kind=='foreign':reopened.dataFile.id='unrelated-lineage'
        if kind=='ambiguous':
            duplicate=self.document_type('Different title, same saved lineage')
            duplicate.dataFile=reopened.dataFile;self.app.documents.append(duplicate)
        active=self.app.activeDocument;activations=list(self.app.activations)
        with self.assertRaisesRegex(RuntimeError,'controller-witnessed saved identity'):
            self.probe('snapshot')
        self.assertIs(self.app.activeDocument,active);self.assertEqual(self.app.activations,activations)
        self.assertTrue(reopened.isValid);self.assertTrue(self.user.isValid)



    def test_readonly_observation_and_missing_ownership_never_switch_or_guess_documents(self):
        with self.assertRaisesRegex(RuntimeError,'reference is unavailable'):self.probe('snapshot')
        self.assertEqual(self.app.closed,[])
        self.probe('create');self.user.activate();activations=list(self.app.activations)
        with self.assertRaisesRegex(RuntimeError,'did not switch'):self.probe('snapshot')
        self.assertEqual(self.app.activations,activations)
        self.assertIs(self.app.activeDocument,self.user)

    def test_independent_drawing_export_does_not_open_a_pdf_or_mutate_the_model(self):
        self.probe('create');owned=self.app.activeDocument
        self.probe('drawing_baseline');drawing=self.add_drawing(owned,False)
        def options(path):return SimpleNamespace(path=path,openPDF=True)
        def export(value):
            self.assertFalse(value.openPDF)
            Path(value.path).write_bytes(b'%PDF-1.4 fixture-only')
            return True
        drawing.drawing.exportManager=SimpleNamespace(createPDFExportOptions=options,execute=export)
        before=self.probe('drawing_snapshot')
        after=self.probe('drawing_export')
        self.assertTrue(after['drawing']['pdf_verified'])
        self.assertTrue(bench.unchanged(before,after));self.assertIs(self.app.activeDocument,drawing)

    def test_native_feature_selection_reports_only_its_own_holes_and_checks_add_success(self):
        self.probe('create');owned=self.app.activeDocument
        core=sys.modules['adsk.core'];fusion=sys.modules['adsk.fusion']
        core.SurfaceTypes=SimpleNamespace(CylinderSurfaceType=1)
        fusion.FeatureOperations=SimpleNamespace(CutFeatureOperation=2)
        def hole(name,x):
            geometry=SimpleNamespace(surfaceType=1,radius=.225,axis=SimpleNamespace(z=1),origin=SimpleNamespace(x=x,y=1.5))
            return SimpleNamespace(name=name,objectType='adsk::fusion::HoleFeature',healthState=0,isSuppressed=False,isValid=True,faces=[SimpleNamespace(geometry=geometry)])
        first=hole('Hole 1',2);second=hole('Hole 2',4.5)
        owned.products.itemByProductType('DesignProductType').rootComponent.features=[first,second]
        selections=[]
        def add(feature):selections.append(feature);return True
        self.app.userInterface=SimpleNamespace(activeSelections=SimpleNamespace(clear=lambda:selections.clear(),add=add))
        result=self.probe('select_hole')
        self.assertEqual(result['selected_feature']['hole_positions_mm'],[[20,15]])
        self.assertEqual(result['selected_feature']['operation'],'cut');self.assertEqual(selections,[first])
        self.app.userInterface.activeSelections.add=lambda feature:False
        with self.assertRaisesRegex(RuntimeError,'No actual mounting-hole feature'):self.probe('select_hole')


FAKE_CLI = r'''import json,os,sys,time,uuid
import subprocess
from pathlib import Path
a=sys.argv[1:]
if '--version' in a:print('fixture-cli 1');raise SystemExit
if '--help' in a:print('--json --output-last-message --print --output-format --permission-mode');raise SystemExit
if a[:2]==['mcp','list']:print('[]');raise SystemExit
if 'get' in a and 'fusion' in a and '--json' in a:
    print(json.dumps({'enabled':True,'enabled_tools':['fusion_mcp_read','fusion_mcp_execute','fusion_mcp_update'],
                     'transport':{'url':'http://127.0.0.1:27182/mcp'}}));raise SystemExit
mode=os.environ.get('AF_TEST_MODE','normal')
if mode in ('descendant','leftover'):
    child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    Path(os.environ['AF_TEST_DESCENDANT']).write_text(str(child.pid))
    if mode=='descendant':time.sleep(60)
if mode=='hang':time.sleep(60);raise SystemExit
prompt=sys.stdin.read()
if mode=='fail':print('fixture process failure',file=sys.stderr);raise SystemExit(5)
if mode=='stderr':print('x'*150000,file=sys.stderr)
session=a[-2] if 'resume' in a and a[-1]=='-' else str(uuid.uuid4())
answer=json.dumps({'status':'completed','summary':'fixture','observations':{'argv':a,'prompt':prompt}})
if '--output-last-message' in a:
    Path(a[a.index('--output-last-message')+1]).write_text(answer)
    if mode!='no-session':print(json.dumps({'type':'thread.started','thread_id':session}))
    if 'AF_TEST_INTERMEDIATE_USAGE' in os.environ:
        print(json.dumps({'type':'turn.completed','usage':json.loads(os.environ['AF_TEST_INTERMEDIATE_USAGE'])}))
    if mode!='no-usage':
        print(json.dumps({'type':'turn.completed','usage':json.loads(os.environ.get('AF_TEST_USAGE','{"input_tokens":7,"output_tokens":3}'))}))
    if mode=='after-usage-fail':raise SystemExit(5)
else:
    print(json.dumps({'type':'system','subtype':'init','session_id':session,'model':'fixture-resolved-model'}))
    print(json.dumps({'type':'result','session_id':session,'result':answer,'usage':{'input_tokens':7}}))
'''


def npm_shim_fixture(relative):
    # Golden cmd-shim output, independent of the adapter's recognizer.
    return r'''@ECHO off
GOTO start
:find_dp0
SET dp0=%~dp0
EXIT /b
:start
SETLOCAL
CALL :find_dp0
IF EXIST "%dp0%\node.exe" (
  SET "_prog=%dp0%\node.exe"
) ELSE (
  SET "_prog=node"
  SET PATHEXT=%PATHEXT:;.JS;=;%
)
endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%" "%dp0%\ENTRY" %*
'''.replace('ENTRY',relative.replace('/','\\'))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='Agent adapter spaces ');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.cli=self.root/'fixture.py';self.cli.write_text(FAKE_CLI)
        self.mode=mock.patch.dict(os.environ,{'AF_TEST_MODE':'normal'});self.mode.start();self.addCleanup(self.mode.stop)
    def driver(self,agent='codex',timeout=5):
        driver=AgentDriver(agent,'chosen-model','high',self.root,'http://127.0.0.1:27182/mcp',timeout,executable=[sys.executable,str(self.cli)])
        driver.preflight();return driver
    def npm_driver(self,agent='codex',timeout=5,model='chosen-model',modern=False):
        relative='node_modules/'+('@openai/codex/bin/codex.js' if agent=='codex' else '@anthropic-ai/claude-code/cli.js')
        entry=self.root/relative;entry.parent.mkdir(parents=True,exist_ok=True);entry.write_text(FAKE_CLI)
        shim=self.root/(agent+'.cmd');content=npm_shim_fixture(relative)
        if modern:content=content.replace('  SET PATHEXT=%PATHEXT:;.JS;=;%\n','').replace('& "%_prog%"','& set PATHEXT=%PATHEXT:;.JS;=;% & "%_prog%"')
        shim.write_text(content)
        # Python is the protocol fixture executable, not a claim that real Node
        # or an npm package has been installed or authenticated on this host.
        with mock.patch('agent_driver.shutil.which',return_value=sys.executable):
            driver=AgentDriver(agent,model,'high',self.root,bench.ENDPOINT,timeout,executable=str(shim))
        driver.preflight();return driver
    def test_both_agent_commands_apply_model_effort_and_do_not_bypass_permissions(self):
        for agent in ('codex','claude'):
            driver=self.driver(agent)
            result=driver.run('actual prompt',self.root/agent)
            data=bench.answer_json(result['answer'])
            self.assertEqual(data['observations']['prompt'],'actual prompt')
            args=data['observations']['argv']
            self.assertIn('chosen-model',args)
            self.assertTrue('high' in args or 'model_reasoning_effort="high"' in args)
            self.assertFalse(any('bypass' in value or 'danger-full-access' in value for value in args))
            self.assertTrue(result['session']);self.assertTrue(result['usage'])
            self.assertEqual(result['reported_model'],'fixture-resolved-model' if agent=='claude' else None)
    def test_resume_is_explicit_and_fresh_context_omits_old_id(self):
        driver=self.driver();one=driver.run('one',self.root/'one')
        two=driver.run('two',self.root/'two')
        self.assertEqual(one['session'],two['session'])
        three=driver.run('three',self.root/'three',fresh=True)
        self.assertNotEqual(one['session'],three['session'])
    def test_cumulative_usage_is_scoped_once_per_invocation_and_persisted(self):
        driver=self.driver()
        with mock.patch.dict(os.environ,{'AF_TEST_USAGE':'{"input_tokens":100,"output_tokens":10}'}):
            first=driver.run('preparation',self.root/'prep')
        with mock.patch.dict(os.environ,{'AF_TEST_USAGE':'{"input_tokens":145,"output_tokens":17}',
                                         'AF_TEST_INTERMEDIATE_USAGE':'{"input_tokens":130,"output_tokens":14}'}):
            second=driver.run('task',self.root/'task')
        self.assertEqual(first['usage']['input_tokens'],100)
        self.assertEqual(second['usage']['input_tokens'],45)
        self.assertEqual(second['usage']['output_tokens'],7)
        self.assertEqual(second['usage_raw'],{'input_tokens':145,'output_tokens':17})
        persisted=json.loads((self.root/'task/usage.json').read_text())
        self.assertEqual(persisted['usage'],second['usage'])
        self.assertEqual(persisted['usage_accounting']['baseline'],{'input_tokens':100,'output_tokens':10})
        self.assertEqual(driver.run('fresh',self.root/'fresh',fresh=True)['usage']['input_tokens'],7)
    def test_failed_and_missing_usage_boundaries_remain_unknown_on_resume(self):
        for mode in ('after-usage-fail','no-usage'):
            with self.subTest(mode=mode):
                driver=self.driver();driver.run('one',self.root/(mode+'-first'))
                with mock.patch.dict(os.environ,{'AF_TEST_MODE':mode,'AF_TEST_USAGE':'{"input_tokens":20,"output_tokens":5}'}):
                    if mode=='after-usage-fail':
                        with self.assertRaises(AgentBlocked):driver.run('failed',self.root/mode)
                    else:
                        result=driver.run('missing',self.root/mode)
                        self.assertIsNone(result['usage']['input_tokens'])
                audit=json.loads((self.root/mode/'usage.json').read_text())
                self.assertEqual(audit['usage_accounting']['status'],'unknown')
                with mock.patch.dict(os.environ,{'AF_TEST_USAGE':'{"input_tokens":30,"output_tokens":8}'}):
                    self.assertIsNone(driver.run('next',self.root/(mode+'-next'))['usage']['input_tokens'])
                with mock.patch.dict(os.environ,{'AF_TEST_USAGE':'{"input_tokens":35,"output_tokens":10}'}):
                    self.assertEqual(driver.run('recovered',self.root/(mode+'-recovered'))['usage']['input_tokens'],5)
    def test_launch_failure_invalidates_usage_without_masking_original_error(self):
        driver=self.driver();driver.run('one',self.root/'first')
        failure=OSError('injected native start failure')
        with mock.patch('agent_driver.OwnedProcess.start',side_effect=failure):
            with self.assertRaisesRegex(OSError,'injected native start failure'):
                driver.run('failed',self.root/'failed-start')
        audit=json.loads((self.root/'failed-start/usage.json').read_text())
        self.assertEqual(audit['usage_accounting']['status'],'unknown')
        self.assertIsNone(driver.run('next',self.root/'after-start-failure')['usage']['input_tokens'])
        original_write=Path.write_text
        def write(path,*args,**kwargs):
            if path.name=='usage.json':raise OSError('injected audit failure')
            return original_write(path,*args,**kwargs)
        with mock.patch('agent_driver.OwnedProcess.start',side_effect=failure), mock.patch.object(Path,'write_text',write):
            with self.assertRaisesRegex(OSError,'injected native start failure') as caught:
                driver.run('failed audit',self.root/'failed-audit')
        self.assertIn('injected audit failure',' '.join(caught.exception.__notes__))
    def test_error_and_missing_native_session_do_not_become_success(self):
        for mode in ('fail','no-session'):
            driver=self.driver();os.environ['AF_TEST_MODE']=mode
            with self.subTest(mode=mode),self.assertRaises(AgentBlocked):driver.run('test',self.root/mode)
    def test_large_stderr_cannot_deadlock_the_stream(self):
        driver=self.driver();os.environ['AF_TEST_MODE']='stderr'
        result=driver.run('test',self.root/'stderr')
        self.assertTrue(result['session']);self.assertGreater((self.root/'stderr/stderr.txt').stat().st_size,100000)
    @unittest.skipUnless(os.name=='nt','Shared Windows installation discovery')
    def test_shared_install_discovery_handles_missing_path_without_install_or_global_path_edit(self):
        import winreg
        def persistent_path_hash():
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,'Environment') as key:
                value=winreg.QueryValueEx(key,'Path')[0]
            return hashlib.sha256(value.encode('utf-8')).hexdigest()
        before=persistent_path_hash()
        (self.root/'Fusion-Claude.bat').write_bytes((bench.PACKAGE/'Fusion-Claude.bat').read_bytes())
        user=self.root/'User';local=self.root/'Local';roaming=self.root/'Roaming';custom=self.root/'Custom Codex'
        directories={'claude':user/'.local/bin','codex':custom}
        for name,directory in directories.items():
            directory.mkdir(parents=True)
            relative='node_modules/'+('@openai/codex/bin/codex.js' if name=='codex' else '@anthropic-ai/claude-code/cli.js')
            (directory/(name+'.cmd')).write_text(npm_shim_fixture(relative))
            entry=directory/relative;entry.parent.mkdir(parents=True);entry.write_text('# entrypoint fixture')
            (directory/'node.exe').write_bytes(b'not executed by discovery')
        environment={'USERPROFILE':str(user),'LOCALAPPDATA':str(local),'APPDATA':str(roaming),'CODEX_INSTALL_DIR':str(custom),
                     'PATH':str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0')+';'+str(Path(os.environ['SystemRoot'])/'System32')}
        with mock.patch.dict(os.environ,environment),mock.patch('agent_driver.shutil.which',return_value=None):
            for name,directory in directories.items():
                driver=AgentDriver(name,'default','high',self.root,bench.ENDPOINT)
                self.assertEqual(Path(driver.executable),directory/(name+'.cmd'))
            (custom/'codex.cmd').unlink()
            with self.assertRaisesRegex(AgentBlocked,'codex CLI was not found'):
                AgentDriver('codex','default','high',self.root,bench.ENDPOINT)
        self.assertEqual(before,persistent_path_hash())

    def test_preflight_inventory_uses_the_actual_benchmark_project(self):
        driver=AgentDriver('codex','default','high',self.root,bench.ENDPOINT,executable=[sys.executable,str(self.cli)])
        original=subprocess.run
        with mock.patch('agent_driver.subprocess.run',wraps=original) as observed:
            driver.preflight()
        self.assertEqual(len(observed.call_args_list),4)
        self.assertTrue(all(call.kwargs.get('cwd')==self.root for call in observed.call_args_list))
    @unittest.skipUnless(os.name=='nt','Windows npm command shim boundary')
    def test_batch_shims_preserve_both_native_protocols_and_reject_shell_data(self):
        for agent in ('codex','claude'):
            for modern in (False,True):
                driver=self.npm_driver(agent,model='chosen-model&literal',modern=modern)
                result=driver.run('a prompt with & symbols stays on stdin',self.root/('batch-'+agent+str(modern)))
                argv=bench.answer_json(result['answer'])['observations']['argv']
                self.assertIn('chosen-model&literal',argv)
                self.assertEqual(driver.prefix[0],sys.executable)
                if agent=='codex':self.assertIn('approval_policy="never"',argv)
        wrapper=self.root/'custom.cmd';marker=self.root/'custom-command-must-not-run.txt'
        wrapper.write_text('@echo off\necho forbidden > "'+str(marker)+'"\n')
        original=wrapper.read_bytes()
        with self.assertRaisesRegex(AgentBlocked,'customized CLI batch shim'):
            AgentDriver('codex','chosen-model','high',self.root,bench.ENDPOINT,executable=str(wrapper))
        self.assertFalse(marker.exists());self.assertEqual(wrapper.read_bytes(),original)
        protected=self.root/'codex.cmd'
        altered=npm_shim_fixture('node_modules/@openai/codex/bin/codex.js').replace('SETLOCAL','\u017fETLOCAL')
        protected.write_text(altered,encoding='utf-8')
        with mock.patch('agent_driver.shutil.which',return_value=sys.executable):
            with self.assertRaisesRegex(AgentBlocked,'customized CLI batch shim'):
                AgentDriver('codex','chosen-model','high',self.root,bench.ENDPOINT,executable=str(protected))
        self.assertEqual(protected.read_text(encoding='utf-8'),altered)
    @unittest.skipUnless(os.name=='nt','Windows owned CLI process tree')
    def test_timeout_stops_all_owned_wrapper_children_and_preserves_an_unrelated_process(self):
        driver=self.npm_driver(timeout=15)
        sibling=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        pidfile=self.root/'descendant.txt'
        fault_witness={'pid':None}
        def arm_timeout_after_fault_witness():
            # Exercise the actual timeout branch only after the native child
            # exists. Startup load must not turn this into an unwitnessed test.
            try:descendant=int(pidfile.read_text())
            except (FileNotFoundError,ValueError):return False
            if bench.process_start(descendant) is not None:
                fault_witness['pid']=descendant
                driver.timeout=0
            return False
        try:
            with mock.patch.dict(os.environ,{'AF_TEST_MODE':'descendant','AF_TEST_DESCENDANT':str(pidfile)}):
                with self.assertRaisesRegex(AgentBlocked,'timed out'):
                    driver.run('x'*100000,self.root/'tree-timeout',cancelled=arm_timeout_after_fault_witness)
            self.assertTrue(pidfile.exists(),'Fault witness: the descendant must have actually started.')
            self.assertIsNotNone(fault_witness['pid'],'The fault child must be witnessed alive before timeout.')
            descendant=fault_witness['pid'];deadline=time.monotonic()+2
            while bench.process_start(descendant) is not None and time.monotonic()<deadline:time.sleep(.02)
            self.assertIsNone(bench.process_start(descendant))
            self.assertIsNone(sibling.poll(),'An unrelated process must remain running.')
            self.assertTrue(driver.active_unknown)
        finally:sibling.terminate();sibling.wait(timeout=5)
    @unittest.skipUnless(os.name=='nt','Windows owned CLI process tree')
    def test_success_marker_with_a_detached_live_child_is_not_accepted_as_quiescent(self):
        driver=self.driver(timeout=5);pidfile=self.root/'leftover.txt'
        with mock.patch.dict(os.environ,{'AF_TEST_MODE':'leftover','AF_TEST_DESCENDANT':str(pidfile)}):
            with self.assertRaisesRegex(AgentBlocked,'child processes'):driver.run('fixture',self.root/'leftover')
        self.assertTrue(pidfile.exists())
        descendant=int(pidfile.read_text());deadline=time.monotonic()+2
        while bench.process_start(descendant) is not None and time.monotonic()<deadline:time.sleep(.02)
        self.assertIsNone(bench.process_start(descendant));self.assertTrue(driver.active_unknown)
    def test_timeout_and_cancel_remain_bounded_with_uncertain_cad(self):
        for cancelled in (False,True):
            driver=self.driver(timeout=.2);os.environ['AF_TEST_MODE']='hang'
            with self.assertRaises(AgentBlocked):driver.run('x'*100000,self.root/('cancel' if cancelled else 'timeout'),cancelled=lambda:cancelled)
            self.assertTrue(driver.active_unknown)


if __name__=='__main__':
    unittest.main(verbosity=2)
