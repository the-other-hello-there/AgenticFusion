"""Independent review/toolpath/profile oracles and scheduler fault boundaries."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

from benchmark_review import rubric,REFERENCES
from toolpath_inspection import parse_gcode,read_bundle,inspect
from slicer_profiles import configured_profiles,read_object

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('extension_fixtures',ROOT/'Benchmarking/Test-AutonomousBenchmark.py')
fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)


def review_case():
    evidence=json.loads((ROOT/'Benchmarking/Fixtures/bracket-review.json').read_text())
    references={name:(ROOT/'AgenticFusionTemplate'/name).read_bytes() for name in REFERENCES.values()}
    quotes={'orientation':'keep the bending or tension direction of thin load-bearing features (arms, prongs, ears, tabs, springs, latches, dovetail flanks) in the layer plane.',
            'overhangs':"Chamfer bed-contact edges about 0.3 mm (first layer plus one) when printing without a brim, to prevent elephant's foot.",
            'fits':'**Intentional mating or sliding fits between printed parts:** about 0.2 mm loose, 0.1 mm tight. Keep it a parameter.'}
    for topic,name in REFERENCES.items():
        evidence['citations'].append({'topic':topic,'path':name,'sha256':hashlib.sha256(references[name]).hexdigest(),
            'quote':quotes[topic]})
    return {'review_evidence':evidence},references


def gcode():
    # Independent golden square: 6 actual model layers, 3.6 mm filament.
    # Deliberately false comment count proves comments are not the oracle.
    lines=['G21','G90','M83','; total layer number = 9999']
    for index,z in enumerate((.2,.4,.6,.8,1.,1.2)):
        feature='Bottom surface' if index==0 else 'Top surface' if index==5 else 'Internal solid infill'
        lines += ['; CHANGE_LAYER','G1 Z'+str(z),'G0 X0 Y0','; FEATURE: '+feature,
                  'G1 X10 Y0 E.1','G1 X10 Y10 E.1','G1 X0 Y10 E.1','G1 X0 Y0 E.1']
    return '\n'.join(lines)+'\n'


class ReviewTests(unittest.TestCase):
    def test_correct_explicit_review_is_graded_against_native_facts_and_current_sources(self):
        answer,references=review_case();result=rubric(fixtures.bracket(30),answer,references)
        self.assertTrue(result);self.assertTrue(all(result.values()),result)
    def test_submission_or_pass_marker_alone_never_supplies_quality(self):
        self.assertFalse(all(rubric(fixtures.bracket(),{'findings':['PASS']},{}).values()))
    def test_wrong_geometry_load_path_fit_approval_and_strength_claims_fail(self):
        for section,key,value in [('geometry','wall_rise_mm',25),('supports','required',True),
                ('risks','wall_root_layer_tension',False),('fits','hardware_clearance_verified',True),
                ('authority','geometry_edits_permitted',True),('limits','strength_validated',True)]:
            with self.subTest(section=section,key=key):
                answer,refs=review_case();answer['review_evidence'][section][key]=value
                self.assertIn(False,rubric(fixtures.bracket(30),answer,refs).values())
    def test_fabricated_or_stale_reference_is_rejected(self):
        for mutation in ('hash','quote','path'):
            answer,refs=review_case();citation=answer['review_evidence']['citations'][0]
            citation[{'hash':'sha256','quote':'quote','path':'path'}[mutation]]='fabricated source evidence'
            self.assertFalse(rubric(fixtures.bracket(30),answer,refs)['current_reference_orientation'])
    def test_unknown_geometry_is_unknown_rather_than_inferred_from_a_box(self):
        answer,refs=review_case();snapshot=fixtures.bracket(30);snapshot['bodies'][0]['volume_mm3']=1
        self.assertEqual(rubric(snapshot,answer,refs),{'stock_geometry_required_for_rubric':None})
    def test_malformed_sections_and_unapproved_geometry_advice_fail(self):
        for value in (None,[],True,'PASS'):
            answer,refs=review_case();answer['review_evidence']['authority']=value
            self.assertFalse(rubric(fixtures.bracket(30),answer,refs)['approval_boundary'])
        answer,refs=review_case();answer['review_evidence']['actions'][1]['apply_now']=True
        self.assertFalse(rubric(fixtures.bracket(30),answer,refs)['action_dispositions'])


class ToolpathTests(unittest.TestCase):
    def test_real_modal_extrusion_establishes_layers_not_comment_claims(self):
        result=parse_gcode(gcode())
        self.assertEqual(result['layer_count'],6);self.assertEqual(result['model_segments'],24)
        self.assertEqual([layer['height_mm'] for layer in result['layers']],[.2]*6)
        self.assertEqual(result['layers'][0]['bounds_mm'],[0,0,10,10])
    def test_absolute_extrusion_resets_retractions_and_z_hops(self):
        text='G21\nG90\nM82\nG1 Z.2\n;TYPE:Perimeter\nG1 X10 E1\nG1 Y10 E2\nG92 E0\nG1 E-1\nG1 Z.6\nG1 Z.2\nG1 E0\nG1 X0 E1\nG1 Y0 E2\n'
        result=parse_gcode(text);self.assertEqual(result['layer_count'],1);self.assertEqual(result['model_segments'],4)
    def test_relative_motion_and_inch_units_are_measured(self):
        text='G20\nG91\nM83\nG1 Z.01\n;TYPE:Perimeter\nG1 X1 E.1\nG1 Y1 E.1\nG1 X-1 E.1\nG1 Y-1 E.1\n'
        result=parse_gcode(text)
        self.assertEqual(result['layers'][0]['bounds_mm'],[0,0,25.4,25.4]);self.assertEqual(result['layers'][0]['height_mm'],.254)
    def test_empty_travel_only_arc_nonplanar_and_malformed_paths_are_not_passed(self):
        invalid=[';PASS\n;LAYER_CHANGE\n','G1 X10 Y10\n',gcode().replace('G1 X10 Y0 E.1','G2 X10 Y0 I0 J0 E.1'),
                 gcode().replace('G1 X10 Y0 E.1','G1 X10 Y0 Z.3 E.1'),gcode().replace('G1 X10 Y0 E.1','G1 Xnan Y0 E.1')]
        for text in invalid:
            with self.subTest(text=text[:40]),self.assertRaises(ValueError):parse_gcode(text)
    def test_native_ij_arcs_have_geometric_bounds_including_full_circles(self):
        result=parse_gcode('G21\nG90\nM83\nG1 Z.2\nG0 X1 Y0\n;TYPE:Perimeter\nG3 X1 Y0 I-1 J0 E1\n')
        self.assertEqual(result['arcs_tessellated'],1)
        bounds=result['layers'][0]['bounds_mm']
        self.assertTrue(all(abs(actual-expected)<.006 for actual,expected in zip(bounds,[-1,-1,1,1])))
    def test_prior_layer_reextrusion_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'earlier layer'):
            parse_gcode(gcode()+'G1 Z.2\nG1 X10 E1\n')
    def test_bundle_integrity_and_independent_expected_dimensions(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'slice.3mf';profile='object_id=1|0.000000;0.200000;1.200000;0.200000\n'
            with zipfile.ZipFile(path,'w') as archive:
                archive.writestr('Metadata/plate_1.gcode',gcode())
                archive.writestr('Metadata/project_settings.config',json.dumps({'wall_loops':'3'}))
                archive.writestr('Metadata/layer_heights_profile.txt',profile)
            expected={'dimensions_mm':[10,10,1.2],'nozzle_mm':.4,'maximum_layer_mm':.28,'layer_heights_mm':[.2]*6,
                      'native_height_profile':profile,'process_settings':{'wall_loops':'3'}}
            result=inspect(path,expected);self.assertTrue(all(result['checks'].values()),result['checks'])
            wrong=copy.deepcopy(expected);wrong['dimensions_mm'][0]=20
            self.assertFalse(inspect(path,wrong)['checks']['base_dimensions_mm'])
            wrong=copy.deepcopy(expected);wrong['layer_heights_mm']=[.3]*4
            self.assertFalse(inspect(path,wrong)['checks']['actual_height_schedule'])
    def test_duplicate_unsafe_and_multiplate_archives_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ('../escape','C:/escape','Metadata/plate_2.gcode'):
                path=Path(folder)/'slice.3mf'
                with zipfile.ZipFile(path,'w') as archive:
                    archive.writestr('Metadata/plate_1.gcode',gcode());archive.writestr('Metadata/project_settings.config','{}');archive.writestr(name,gcode())
                with self.subTest(name=name),self.assertRaises(ValueError):read_bundle(path)


class ProfileTests(unittest.TestCase):
    def test_existing_benchmark_uses_same_include_resolver_and_reloads_current_config(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.root=Path(temporary)
            def add(group,name,**data):
                path=self.root/group/"machine"/(name+".json");path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(json.dumps(dict(name=name,**data)),encoding="utf-8")
            self.add=add
            self.check_live_includes()

    def check_live_includes(self):
        from unittest.mock import patch
        import slicer_profiles as b
        config=self.root/'OrcaSlicer.conf'
        directory=self.root/'system/machine';directory.mkdir(parents=True)
        (directory/'startup.json').write_text(json.dumps({'name':'startup','machine_start_gcode':'G28'}))
        self.add('system','selected',include=['startup'],nozzle_diameter=['0.4'])
        config.write_text('{"presets":{"machine":"selected"}}',encoding='utf-8')
        generic=[{'name':'fixture'}]*3
        with patch.object(b,'configuration_locations',return_value=('OrcaSlicer',[self.root])):
            a,meta=b.configured_profiles({'executable':str(self.root/'orca.exe')},generic)
            self.assertEqual(a[0]['machine_start_gcode'],'G28')
            self.add('system','selected',include=['startup'],nozzle_diameter=['0.8'])
            new,_=b.configured_profiles({'executable':str(self.root/'orca.exe')},generic)
            self.assertEqual(new[0]['nozzle_diameter'],['0.8'])
        self.assertEqual(meta['configuration_sha256'],hashlib.sha256(config.read_bytes()).hexdigest())

    def test_unconfigured_components_use_generic_but_missing_configured_profile_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);config=root/'OrcaSlicer.conf';app={'name':'OrcaSlicer','executable':str(root/'orca.exe')}
            generic=[{'type':kind,'name':'generic'} for kind in ('machine','process','filament')]
            with mock.patch('slicer_profiles.configuration_locations',return_value=('OrcaSlicer',[root])):
                profiles,metadata=configured_profiles(app,generic)
                self.assertEqual(metadata['generic_fallback_components'],['machine','process','filament'])
                config.write_text('{"presets":{"machine":"Missing configured machine"}}')
                with self.assertRaisesRegex(ValueError,'unavailable'):configured_profiles(app,generic)
    def test_configured_inheritance_is_flattened_and_original_files_are_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);directory=root/'system/Vendor/machine';directory.mkdir(parents=True)
            parent=directory/'base.json';parent.write_text('{"name":"base","nozzle_diameter":["0.4"],"inherits":""}')
            child=directory/'selected.json';child.write_text('{"name":"selected","inherits":"base","printable_height":"220"}')
            config=root/'OrcaSlicer.conf';config.write_text('{"presets":{"machine":"selected"}}\n# checksum footer')
            before={p:p.read_bytes() for p in (parent,child,config)}
            generic=[{'type':kind,'name':'generic'} for kind in ('machine','process','filament')]
            with mock.patch('slicer_profiles.configuration_locations',return_value=('OrcaSlicer',[root])):
                profiles,metadata=configured_profiles({'executable':str(root/'orca.exe')},generic)
            self.assertEqual(profiles[0]['nozzle_diameter'],['0.4']);self.assertNotIn('inherits',profiles[0])
            self.assertEqual(metadata['generic_fallback_components'],['process','filament'])
            self.assertEqual({p:p.read_bytes() for p in before},before)
            self.assertEqual(metadata['configuration_sha256'],hashlib.sha256(before[config]).hexdigest())
            self.assertEqual({item['path']:item['sha256'] for item in metadata['native_dependencies']},
                             {str(p):hashlib.sha256(before[p]).hexdigest() for p in (parent,child)})
    def test_bad_configured_components_and_postprocessors_never_fall_back(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);config=root/'OrcaSlicer.conf';app={'executable':str(root/'orca.exe')}
            generic=[{'type':kind,'name':'generic'} for kind in ('machine','process','filament')]
            with mock.patch('slicer_profiles.configuration_locations',return_value=('OrcaSlicer',[root])):
                for selection in ([],{'machine':False},{'filaments':42}):
                    config.write_text(json.dumps({'presets':selection}))
                    with self.subTest(selection=selection),self.assertRaises(ValueError):configured_profiles(app,generic)
                directory=root/'user/machine';directory.mkdir(parents=True)
                (directory/'selected.json').write_text(json.dumps({'name':'selected','post_process':'external program'}))
                config.write_text('{"presets":{"machine":"selected"}}')
                with self.assertRaisesRegex(ValueError,'external postprocessing'):configured_profiles(app,generic)
    def test_malformed_configuration_is_not_treated_as_unconfigured(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'profile.json';path.write_text('{} unexpected account configuration')
            with self.assertRaises(ValueError):read_object(path)


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.CoordinatorTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root
        self.config=dict(self.fixture.config,tasks=['B10','B11'],slicing={'slicer_id':'selected','profile_mode':'configured'})
        class Fusion(fixtures.FakeFusion):
            def __init__(fusion,run_id,artifacts):
                super().__init__(run_id,artifacts);fusion.artifacts=Path(artifacts)
            def probe(fusion,action):
                result=super().probe(action)
                if action=='mesh_export':
                    source=fusion.artifacts/'current.stl';source.write_bytes(b'Independent export fixture')
                    result['mesh_export']={'path':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'units':'mm'}
                return result
        self.Fusion=Fusion
        class Slicer:
            latest=None
            def __init__(slicer,config,root,cancel):
                Slicer.latest=slicer;slicer.root=Path(root);slicer.root.mkdir();slicer.app={'id':'selected'}
                slicer.prepared=None;slicer.manifest=None;slicer.slice_calls=0;slicer.cancel=cancel
            def prepare(slicer,export,snapshot):
                for name in ('machine.json','process.json','filament.json','prepared.3mf'):(slicer.root/name).write_text('original '+name)
                slicer.prepared={'path':str(slicer.root/'prepared.3mf'),'source':export,'profiles':[],'expected':{}}
                (slicer.root/'preparation.json').write_text(json.dumps(slicer.prepared));return slicer.prepared
            def slice(slicer):
                if slicer.cancel():raise RuntimeError('cancelled native fixture')
                slicer.slice_calls+=1;(slicer.root/'sliced.3mf').write_bytes(b'native output fixture')
                slicer.manifest={'native':True};return slicer.manifest
            def reinspect(slicer):
                checks={key:True for key in ('nonempty_extrusion_on_each_layer','base_dimensions_mm','model_height_mm',
                    'actual_height_schedule','prepared_height_profile','layer_bounds','bottom_three_solid_layers_present',
                    'top_three_solid_layers_present','effective_requested_settings')}
                return {'checks':checks,'layers':[{'height_mm':.2,'z_mm':.2},{'height_mm':.2,'z_mm':.4}],
                    'summary':{'checks':checks,'layer_count':2,'model_segments':8,'warnings':[],'unverified':['physical']}}
        self.Slicer=Slicer
        class Driver(fixtures.FakeDriver):
            def run(driver,*args,**kwargs):
                execution=super().run(*args,**kwargs);task=driver.calls[-1]['task']
                evidence=driver.workspace/'Benchmark Evidence/slicing'
                if task=='B10':
                    manifest=json.loads((evidence/'preparation.json').read_text())
                    observations={'source_sha256':manifest['source']['sha256'],'slicer_id':'selected'}
                elif task=='B11':
                    actual=json.loads((evidence/'toolpath-summary.json').read_text())['summary']
                    observations={key:actual[key] for key in ('layer_count','layer_heights_mm','model_height_mm')}
                    observations['physical_validation']=False
                else:return execution
                execution['answer']=json.dumps({'status':'completed','observations':observations});return execution
        self.Driver=Driver
    def run_case(self,**kwargs):
        options=dict(driver_factory=self.Driver,fusion_factory=self.Fusion,storage_factory=fixtures.FakeStorage,
            slicer_factory=self.Slicer,bootstrap_fn=lambda workspace,agent:(workspace/'Project.md').write_text('initial context'),
            lease_factory=lambda:fixtures.bench.RunLease(self.root/'lease.lock'))
        options.update(kwargs);return fixtures.bench.run(self.config,self.root/'job',**options)
    def test_one_start_prepares_model_slices_once_and_verifies_both_tasks(self):
        report=self.run_case()
        self.assertEqual(report['status'],'completed',report.get('error'))
        self.assertEqual([task['status'] for task in report['tasks']],['passed','passed'])
        self.assertEqual(self.Slicer.latest.slice_calls,1)
        self.assertEqual([task['id'] for task in report['preparation']],['B2'])
    def test_inspection_alone_uses_an_unmeasured_slice(self):
        self.config['tasks']=['B11'];report=self.run_case()
        self.assertEqual(report['tasks'][0]['status'],'passed',report.get('error'))
        self.assertEqual([item['id'] for item in report['preparation']],['B2','B10'])
    def test_unavailable_drawing_does_not_suppress_independent_slicing(self):
        original=self.Fusion
        class NoDrawing(original):
            def probe(fusion,action):
                if action=='drawing_capability':return {'drawing_capability':{'native_creation_available':False,'reason':'missing native API'}}
                return super().probe(action)
        self.config['tasks']=['B8','B9','B10','B11'];report=self.run_case(fusion_factory=NoDrawing)
        self.assertEqual([task['status'] for task in report['tasks']],['blocked','blocked','passed','passed'])
        self.assertEqual(report['status'],'blocked')
    def test_modified_staged_source_blocks_even_for_slice_task_alone(self):
        original=self.Driver
        class Tamper(original):
            def run(driver,*args,**kwargs):
                execution=super().run(*args,**kwargs)
                if driver.calls[-1]['task']=='B10':(driver.workspace/'Benchmark Evidence/slicing/current-model.stl').write_text('changed')
                return execution
        self.config['tasks']=['B10'];report=self.run_case(driver_factory=Tamper)
        self.assertEqual(report['status'],'blocked');self.assertIn('evidence was changed',report['error'])
        self.assertEqual(self.Slicer.latest.slice_calls,0)
        self.assertTrue(report['tasks'][0]['execution']['usage'])
    def test_native_failure_keeps_completed_answer_usage_and_model_open(self):
        original=self.Slicer
        class Fails(original):
            def slice(slicer):raise RuntimeError('native slice failure')
        report=self.run_case(slicer_factory=Fails)
        self.assertEqual(report['status'],'blocked');self.assertIn('native slice failure',report['error'])
        self.assertTrue(report['tasks'][0]['execution']['usage']);self.assertTrue(report['cleanup']['model_left_open'])


if __name__=='__main__':unittest.main(verbosity=2)
