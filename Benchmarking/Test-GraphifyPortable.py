"""Local structural extraction and relocation tests; no inference or native CAD."""
from contextlib import redirect_stdout
import importlib.util
import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT/'AgenticFusionTemplate/.agents/skills/graphify/scripts/graph_context.py'
spec=importlib.util.spec_from_file_location('graph_context',HELPER)
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
RUNTIME=ROOT/'.local/graphify-test-env/Scripts/python.exe'


class PortableGraphChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='portable graph é spaces ')
        self.root=Path(self.temp.name)/'first project';self.root.mkdir()
        (self.root/'Project.md').write_text('# Current state\nKeep the exact approved interface.\n',encoding='utf-8')
        (self.root/'Project/Context').mkdir(parents=True)
        (self.root/'Project/Context/current.md').write_text('# Current calibration\n'+'a'*1500+' unique tail clearance fact\n',encoding='utf-8')
        self.ctx=g.Context(self.root)

    def tearDown(self):self.temp.cleanup()

    def call(self,*args):
        out=io.StringIO()
        with redirect_stdout(out):code=g.main([*args,'--project-dir',str(self.root)])
        return code,out.getvalue()

    def test_long_lines_preserve_every_nonblank_character_and_column_citation(self):
        raw=('x'*201+' tail needle\nnext line\n').encode()
        nodes,_=g.passages('Project/Context/a.md',raw,200)
        chunks=[n for n in nodes if n.get('node_kind')=='source_passage']
        self.assertEqual(''.join(n['label'] for n in chunks),raw.decode())
        self.assertEqual(chunks[1]['source_location'],'L1:C201')
        self.assertTrue(all(len(n['label'])<=200 for n in chunks))

    def test_init_is_local_idempotent_and_preserves_existing_custom_settings(self):
        with patch.object(g.subprocess,'run',side_effect=AssertionError('No install or extraction')):
            self.assertEqual(self.call('init')[0],0)
            settings=g.load_json(self.ctx.settings_path);settings['presets']={'fit':'approved clearance'}
            g.write_json(self.ctx.settings_path,settings)
            before=self.ctx.settings_path.read_bytes()
            self.assertEqual(self.call('init')[0],0)
            self.assertEqual(self.ctx.settings_path.read_bytes(),before)
        self.assertIn('Project/Graphify.settings.json',(self.root/'Project.md').read_text())
        self.assertNotIn('Project/Graphify.settings.json',g.Context(self.root).files()[0])

    def test_runtime_moved_missing_and_escape_never_fall_back_to_global_install(self):
        settings=json.loads(json.dumps(g.DEFAULT_SETTINGS));settings['runtime']='Project/.graphify/venv/Scripts/python.exe'
        g.write_json(self.ctx.settings_path,settings)
        with patch.object(g.shutil,'which',side_effect=AssertionError('No implicit global substitute')):
            code,out=self.call('refresh');self.assertEqual(code,2);self.assertIn('recreate',out)
        settings['runtime']='../other-project/python.exe';g.write_json(self.ctx.settings_path,settings)
        self.assertEqual(self.call('status')[0],2)

    def test_settings_changes_invalidate_freshness_and_invalid_bounds_are_rejected(self):
        settings=json.loads(json.dumps(g.DEFAULT_SETTINGS));settings['query']['budget']=1000
        g.write_json(self.ctx.settings_path,settings)
        self.assertFalse(self.ctx.config_is_current())
        settings['query']['depth']=0;g.write_json(self.ctx.settings_path,settings)
        self.assertEqual(self.call('status')[0],2)

    def test_source_change_during_structural_extraction_cannot_publish_new_graph_or_receipt(self):
        files=self.ctx.files()[0];self.ctx.output.mkdir(parents=True)
        graph=self.ctx.output/'graph.json';graph.write_text('{"nodes":[],"edges":[]}',encoding='utf-8')
        receipt={'schema':1,'location':g.digest(str(self.root).encode()),'config':self.ctx.config_hash,
                 'sources':{p:g.digest(v) for p,v in files.items()},'helper':g.digest(HELPER.read_bytes()),
                 'graph':g.digest(graph.read_bytes()),'pending':[],'version':g.GRAPHIFY_VERSION,'mode':'code-only'}
        g.write_json(self.ctx.state/'receipt.json',receipt)
        before=graph.read_bytes(),(self.ctx.state/'receipt.json').read_bytes()
        def inject(ctx,command,env,timeout):
            g.write_json(Path(command[-1]),{'nodes':[],'edges':[]})
            (self.root/'Project.md').write_text('# Concurrent edit\n',encoding='utf-8')
            log=ctx.state/'injected.log';log.write_text('Injected source change before publish',encoding='utf-8')
            return 0,'',log,0.0
        args=type('Arguments',(),{'executable':str(RUNTIME)})()
        with patch.object(g,'executable',return_value=[sys.executable,'-m','graphify']),patch.object(g,'run_cli',side_effect=inject):
            with self.ctx.locked(),self.assertRaisesRegex(g.Unavailable,'Sources/settings changed'):
                g.refresh_structural(self.ctx,files,args)
        self.assertEqual(before,(graph.read_bytes(),(self.ctx.state/'receipt.json').read_bytes()))

    @unittest.skipUnless(RUNTIME.is_file(),'Install reviewed Graphify test environment explicitly for native package checks')
    def test_real_structural_refresh_query_relocation_noop_and_stale_sources(self):
        settings=json.loads(json.dumps(g.DEFAULT_SETTINGS));settings['presets']={'fit':'clearance'}
        settings['query']['max_chars']=500;settings['query']['depth']=1
        g.write_json(self.ctx.settings_path,settings)
        env=os.environ.copy();env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
        def run(*args):
            result=subprocess.run([str(RUNTIME),'-B',str(HELPER),*args,'--project-dir',str(self.root),
                                   '--executable',str(RUNTIME)],capture_output=True,text=True,encoding='utf-8',
                                  timeout=120,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            return result.stdout
        result=json.loads(run('refresh'));self.assertEqual(result['state'],'fresh');self.assertFalse(result['semantic_inference'])
        graph=g.load_json(self.ctx.output/'graph.json')
        self.assertTrue(any('unique tail clearance fact' in n.get('label','') for n in graph['nodes']))
        answer=run('query','--preset','fit');self.assertIn('clearance',answer.lower());self.assertLessEqual(len(answer),501)
        before=(self.ctx.output/'graph.json').stat().st_mtime_ns
        self.assertFalse(json.loads(run('refresh'))['refreshed'])
        self.assertEqual((self.ctx.output/'graph.json').stat().st_mtime_ns,before)
        cache=self.ctx.output/'cache-sentinel';cache.write_text('retain',encoding='utf-8')
        moved=self.root.parent/'renamed project 雪';shutil.move(str(self.root),str(moved));self.root=moved
        ctx=g.Context(self.root);self.assertEqual(ctx.status(ctx.files()[0])['state'],'stale')
        self.assertEqual(json.loads(run('refresh'))['state'],'fresh')
        self.assertEqual((ctx.output/'cache-sentinel').read_text(),'retain')
        (self.root/'Project.md').write_text('# Changed current decision\n',encoding='utf-8')
        self.assertEqual(ctx.status(ctx.files()[0])['state'],'stale')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--runtime',type=Path)
    args,remaining=parser.parse_known_args()
    if args.runtime is not None:RUNTIME=args.runtime.resolve()
    case=PortableGraphChecks.test_real_structural_refresh_query_relocation_noop_and_stale_sources
    case.__unittest_skip__=not RUNTIME.is_file()
    case.__unittest_skip_why__='Reviewed Graphify runtime unavailable; pass --runtime explicitly.'
    unittest.main(argv=[__import__('sys').argv[0],*remaining],verbosity=2)

