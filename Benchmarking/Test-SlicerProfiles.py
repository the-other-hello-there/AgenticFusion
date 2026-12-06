"""Current-device resolution, mutation and cross-folder regression checks; no slicer I/O."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
import io

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('profiles', ROOT/'AgenticFusionTemplate/.agents/skills/orca-slice/scripts/profiles.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class ProfileChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='profiles Unicode é spaces ')
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def add(self, root, name, **data):
        file = self.root/root/'machine'/(name+'.json')
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(dict(name=name, **data)), encoding='utf-8')
        return file

    def test_parent_ordered_includes_and_local_override_with_independent_expected_values(self):
        self.add('system', 'base', nozzle_diameter=['0.6'], speed='10', nested={'x':[1]})
        self.add('system', 'startup', machine_start_gcode='G28\nM104 S205', speed='20')
        self.add('system', 'end', machine_end_gcode='M104 S0', speed='25')
        self.add('system', 'selected', inherits='base', include=['startup','end'], speed='30')
        before={str(f):f.read_bytes() for f in self.root.rglob('*.json')}
        resolver=p.Resolver([(self.root/'system',0)])
        result=resolver.resolve('machine','selected');resolver.verify_sources()
        self.assertEqual(result, {'name':'selected','nozzle_diameter':['0.6'],'speed':'30','nested':{'x':[1]},
                                  'machine_start_gcode':'G28\nM104 S205','machine_end_gcode':'M104 S0'})
        self.assertEqual(before,{str(f):f.read_bytes() for f in self.root.rglob('*.json')})
        self.assertEqual(len(resolver.dependencies),4)

    def test_new_device_same_profile_name_uses_new_customization_without_snapshot_reuse(self):
        self.add('device A/system','same', nozzle_diameter=['0.4'], printable_height='250')
        self.add('device A/user','same', nozzle_diameter=['0.8'], printable_height='210')
        self.add('renamed device B/system','same', nozzle_diameter=['0.6'], printable_height='180')
        self.add('renamed device B/user','same', nozzle_diameter=['0.25'], printable_height='150')
        a=p.Resolver([(self.root/'device A/system',0),(self.root/'device A/user',1)]).resolve('machine','same')
        b=p.Resolver([(self.root/'renamed device B/system',0),(self.root/'renamed device B/user',1)]).resolve('machine','same')
        self.assertEqual(a['nozzle_diameter'],['0.8']);self.assertEqual(b['nozzle_diameter'],['0.25'])
        self.assertEqual(b['printable_height'],'150')

    def test_dependency_cycles_missing_and_invalid_include_fail_without_generic_fallback(self):
        self.add('system','a',include=['b']);self.add('system','b',inherits='a')
        with self.assertRaisesRegex(ValueError,'Cyclic'):p.Resolver([(self.root/'system',0)]).resolve('machine','a')
        self.add('system','a',include=['missing'])
        with self.assertRaisesRegex(ValueError,'unavailable'):p.Resolver([(self.root/'system',0)]).resolve('machine','a')

    def test_corrupt_user_override_cannot_silently_select_the_system_profile(self):
        self.add('system','same',nozzle_diameter=['0.4'])
        file=self.add('user','same',nozzle_diameter=['0.8']);file.write_text('{broken',encoding='utf-8')
        roots=[(self.root/'system',0),(self.root/'user',1)]
        with self.assertRaisesRegex(ValueError,'Unreadable'):p.Resolver(roots).resolve('machine','same')
        self.add('user','same',nozzle_diameter=['0.8'])
        self.assertEqual(p.Resolver(roots).resolve('machine','same')['nozzle_diameter'],['0.8'])
        for bad in ('template',None,[3],['']):
            self.add('system','a',include=bad)
            with self.subTest(bad=bad),self.assertRaisesRegex(ValueError,'include'):
                p.Resolver([(self.root/'system',0)]).resolve('machine','a')

    def test_changed_dependency_and_corrupt_selected_profile_are_errors(self):
        file=self.add('system','a',speed='10')
        resolver=p.Resolver([(self.root/'system',0)]);resolver.resolve('machine','a')
        self.add('system','a',speed='20')
        with self.assertRaisesRegex(ValueError,'changed'):resolver.verify_sources()
        with self.assertRaisesRegex(ValueError,'changed'):resolver.resolve('machine','a')
        file.write_text('{broken')
        with self.assertRaisesRegex(ValueError,'Unreadable'):p.Resolver([(self.root/'system',0)]).resolve('machine','a')

    def test_ambiguous_system_names_and_vendor_context(self):
        self.add('system/vendor A','base',nozzle_diameter=['0.4'])
        self.add('system/vendor B','base',nozzle_diameter=['0.6'])
        self.add('system/vendor B','selected',inherits='base')
        resolver=p.Resolver([(self.root/'system',0)])
        with self.assertRaisesRegex(ValueError,'Ambiguous'):resolver.resolve('machine','base')
        self.assertEqual(resolver.resolve('machine','selected')['nozzle_diameter'],['0.6'])

    def test_connection_fields_removed_recursively_but_commands_not_executed(self):
        self.add('system','a',api_key='SECRET',print_host='SECRET',nested={'password':'SECRET','value':'keep'},
                 machine_start_gcode='; literal $(not-a-shell)')
        result=p.Resolver([(self.root/'system',0)]).resolve('machine','a')
        self.assertNotIn('SECRET',json.dumps(result));self.assertEqual(result['nested'],{'value':'keep'})
        self.assertEqual(result['machine_start_gcode'],'; literal $(not-a-shell)')
        self.add('system','a',post_process='unapproved program')
        with self.assertRaisesRegex(ValueError,'postprocessing'):p.Resolver([(self.root/'system',0)]).resolve('machine','a')
        self.add('system','safe',inherits='a',post_process=[])
        self.assertEqual(p.Resolver([(self.root/'system',0)]).resolve('machine','safe')['post_process'],[])

    def test_cli_writes_only_new_project_local_utf8_snapshots_and_keeps_response_small(self):
        self.add('system','printer',machine_start_gcode=';'+('long startup é\n'*500))
        for kind,name in [('process','standard'),('filament','material')]:
            file=self.root/'system'/kind/(name+'.json');file.parent.mkdir(parents=True,exist_ok=True)
            file.write_text(json.dumps({'name':name,'type':kind}),encoding='utf-8')
        project=self.root/'copied project 雪';project.mkdir()
        (project/'Project.md').write_text('Verified intent',encoding='utf-8')
        (project/'Agentic-Fusion.md').write_text('Shared instructions',encoding='utf-8')
        args=['--system-root',str(self.root/'system'),'--machine','printer','--process','standard','--filament','material','--project-dir',str(project)]
        before={f:f.read_bytes() for f in (self.root/'system').rglob('*.json')}
        out=io.StringIO()
        with redirect_stdout(out):code=p.main([*args,'--output-dir','Project/Jobs/test/Profiles'])
        self.assertEqual(code,0,out.getvalue());self.assertLess(len(out.getvalue()),1500)
        folder=project/'Project/Jobs/test/Profiles';manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(json.loads((folder/'machine.json').read_text(encoding='utf-8'))['machine_start_gcode'],';'+('long startup é\n'*500))
        self.assertEqual({name:hashlib.sha256((folder/name).read_bytes()).hexdigest() for name in manifest['files']},manifest['files'])
        for dest in ('Project/Jobs/test/Profiles','../outside-job',str(self.root/'outside-job')):
            with redirect_stdout(io.StringIO()):self.assertEqual(p.main([*args,'--output-dir',dest]),2)
        self.assertFalse((self.root/'outside-job').exists())
        self.assertEqual(before,{f:f.read_bytes() for f in (self.root/'system').rglob('*.json')})


if __name__=='__main__':
    unittest.main(verbosity=2)
