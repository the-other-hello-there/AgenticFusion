"""Actual installed Codex against local fake model/MCP servers; no account or CAD.

Unlike adapter protocol fixtures, the native executable makes the permission
decision. The model response is deterministic HTTP served on loopback. MCP cases
use an unsigned-in temporary home; shell cases use the existing initialized
Windows sandbox with a local fake provider override. No account settings change.
"""
import ctypes
from contextlib import ExitStack
from ctypes import wintypes as w
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock
import uuid

from agent_driver import AgentBlocked, AgentDriver, FUSION_TOOLS
from autonomous_benchmark import copy_runtime, ROOT
from owned_process import OwnedProcess


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, value, status=200):
        payload=json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.send_error(405)

    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path=='/mcp':
            method=body.get('method')
            if method.startswith('notifications/'):
                self.reply({},202);return
            if method=='initialize':
                result={'protocolVersion':'2024-11-05','capabilities':{'tools':{}},'serverInfo':{'name':'offline-permission-oracle','version':'1'}}
            elif method=='tools/list':
                result={'tools':[{'name':name,'description':'Offline fixture only; no CAD operations.',
                    'inputSchema':{'type':'object','properties':{},'additionalProperties':False}}
                    for name in (*FUSION_TOOLS,'forbidden_extra_tool')]}
            elif method=='tools/call':
                self.server.calls.append(body['params']['name'])
                result={'content':[{'type':'text','text':'independent-local-mcp-witness'}]}
            else:
                result={}
            self.reply({'jsonrpc':'2.0','id':body['id'],'result':result});return
        if self.path!='/v1/responses':
            self.send_error(404);return
        self.server.requests.append(body)
        # The mocked model asks for a real native MCP call, then emits a final
        # JSON answer once that call (success or rejection) appears in context.
        call_id='offline-'+self.server.case_id
        has_output=any(item.get('type')=='function_call_output' and item.get('call_id')==call_id
                       for item in body.get('input',[]) if isinstance(item,dict))
        if has_output:
            item={'id':'msg_'+uuid.uuid4().hex,'type':'message','role':'assistant','status':'completed',
                  'content':[{'type':'output_text','text':json.dumps({'status':'completed','summary':'offline fixture','observations':{}})}]}
        else:
            item={'id':'fc_'+uuid.uuid4().hex,'type':'function_call','call_id':call_id,
                  'name':'mcp__fusion__'+self.server.tool,'arguments':'{}'}
            if self.server.tool=='exec_command':
                item.update(name='exec_command',arguments=json.dumps(self.server.command))
                if any(spec.get('name')=='shell_command' for spec in body.get('tools',[])):
                    arguments={'command':self.server.command['cmd'],'login':False,'timeout_ms':10000}
                    if 'sandbox_permissions' in self.server.command:arguments['sandbox_permissions']=self.server.command['sandbox_permissions']
                    item.update(name='shell_command',arguments=json.dumps(arguments))
            for spec in body.get('tools',[]):
                if spec.get('type')=='namespace' and any(tool.get('name')==self.server.tool for tool in spec.get('tools',[])):
                    item.update(name=self.server.tool,namespace=spec['name'])
        response_id='resp_'+uuid.uuid4().hex
        events=[{'type':'response.created','response':{'id':response_id}},
                {'type':'response.output_item.done','output_index':0,'item':item},
                {'type':'response.completed','response':{'id':response_id,'output':[item],
                    'usage':{'input_tokens':1,'output_tokens':1,'total_tokens':2}}}]
        payload=''.join('data: '+json.dumps(event)+'\n\n' for event in events).encode()
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.send_header('Content-Length',str(len(payload)))
        self.end_headers();self.wfile.write(payload)


@unittest.skipUnless(os.name=='nt','Native Windows CLI and desktop boundary')
class NativePermissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native=shutil.which('codex.exe')
        if not cls.native:
            raise RuntimeError('Installed native Codex is required for this verification; no simulated substitute.')
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),FixtureHandler)
        cls.server.daemon_threads=True
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.evidence=[]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=3)
        path=ROOT/'.completion-guard/benchmark-permissions.json'
        data=json.dumps({'scope':'Installed native Codex, fake localhost model/MCP; unsigned-in temporary homes for MCP and existing initialized Windows sandbox for shell; no paid inference, account config changes or CAD',
                         'cases':cls.evidence},indent=2)+'\n'
        path.with_name('benchmark-permissions-'+uuid.uuid4().hex+'.json').write_text(data,encoding='utf-8')
        path.write_text(data,encoding='utf-8')

    def case(self, tool='fusion_mcp_read', grant=True, resume=False, escalate=False, baseline=False, existing_settings=None, window_probe=False, disabled_tool=None):
        if existing_settings is None:existing_settings=tool=='exec_command'
        preserved=ROOT/'.completion-guard/permission-fixtures';preserved.mkdir(exist_ok=True)
        root=Path(tempfile.mkdtemp(prefix='native-spaces-',dir=preserved));workspace=root/'workspace';copy_runtime(workspace)
        home=root/'unsigned-in-home';home.mkdir()
        port=self.server.server_port
        # A local fake provider is the only configured provider. Never use the
        # account's native provider/auth or trust settings in this test.
        config=('model="offline-fixture"\nmodel_provider="offline"\n'
                '[features]\nplugins=false\nremote_plugin=false\napps=false\n'
                '[model_providers.offline]\nname="Offline fixture"\nwire_api="responses"\n'
                f'base_url="http://127.0.0.1:{port}/v1"\nrequires_openai_auth=false\n'
                '[windows]\nsandbox="unelevated"\n')
        if disabled_tool:config+=f'[mcp_servers.fusion]\nurl="http://127.0.0.1:{port}/mcp"\ndisabled_tools='+json.dumps([disabled_tool])+'\n'
        (home/'config.toml').write_text(config,encoding='utf-8')
        original=hashlib.sha256((home/'config.toml').read_bytes()).hexdigest()
        self.server.calls=[];self.server.requests=[];self.server.case_id=uuid.uuid4().hex;self.server.tool=tool
        if tool=='exec_command':
            self.server.command={'cmd':'Get-Content -LiteralPath AGENTS.md','login':False,'yield_time_ms':1000,'max_output_tokens':1500}
            if window_probe:self.server.command['cmd']='Get-Process -Id $PID | Select-Object -ExpandProperty MainWindowHandle'
            if escalate:self.server.command['sandbox_permissions']='require_escalated'
        environment={'CODEX_HOME':str(home),'AGENTIC_BENCHMARK_NO_WINDOWS':'1'}
        executable=self.native
        if existing_settings:
            environment.pop('CODEX_HOME')
            executable=[self.native,'-c','model_provider="offline_permission_fixture"',
                '-c','model_providers.offline_permission_fixture.name="Local offline permission fixture"',
                '-c',f'model_providers.offline_permission_fixture.base_url="http://127.0.0.1:{port}/v1"',
                '-c','model_providers.offline_permission_fixture.wire_api="responses"',
                '-c','model_providers.offline_permission_fixture.requires_openai_auth=false',
                '-c','features.plugins=false','-c','features.remote_plugin=false','-c','features.apps=false']
        account_config=Path.home()/'.codex/config.toml'
        account_hash=hashlib.sha256(account_config.read_bytes()).hexdigest()
        with mock.patch.dict(os.environ,environment), ExitStack() as stack:
            if baseline:
                class BaselineProcess(OwnedProcess):
                    def start(self,command,**kwargs):
                        kwargs['creationflags']=kwargs.get('creationflags',0)|4|subprocess.CREATE_NO_WINDOW
                        self.process=subprocess.Popen(command,**kwargs)
                        self._resume()
                        return self.process
                stack.enter_context(mock.patch('agent_driver.OwnedProcess',BaselineProcess))
            driver=AgentDriver('codex','offline-fixture','low',workspace,f'http://127.0.0.1:{port}/mcp',timeout=35,executable=executable)
            driver.preflight()
            if not grant:
                real=driver.codex_config
                pairs=list(zip(real()[::2],real()[1::2]))
                driver.codex_config=lambda:[arg for pair in pairs if '.approval_mode=' not in pair[1] for arg in pair]
            try:
                result=driver.run('Offline deterministic permission probe; no shell or CAD.',root/'first')
                first_requests=len(self.server.requests)
                metering={'first':{key:result[key] for key in ('usage','usage_raw','usage_accounting')}}
                if resume:
                    self.server.case_id=uuid.uuid4().hex
                    resumed=driver.run('Second offline probe.',root/'resumed')
                    self.assertEqual(result['session'],resumed['session'])
                    second_requests=len(self.server.requests)-first_requests
                    self.assertEqual(result['usage']['input_tokens'],first_requests)
                    self.assertEqual(result['usage']['output_tokens'],first_requests)
                    self.assertEqual(resumed['usage']['input_tokens'],second_requests)
                    self.assertEqual(resumed['usage']['output_tokens'],second_requests)
                    self.assertEqual(resumed['usage_raw']['input_tokens'],len(self.server.requests))
                    self.assertEqual(resumed['usage_raw']['output_tokens'],len(self.server.requests))
                    metering['resumed']={key:resumed[key] for key in ('usage','usage_raw','usage_accounting')}
            finally:
                (root/'model-requests.json').write_text(json.dumps(self.server.requests,indent=2),encoding='utf-8')
            events=[json.loads(line) for line in (root/'first/events.jsonl').read_text().splitlines()]
            calls=[event['item'] for event in events if event.get('type')=='item.completed' and event.get('item',{}).get('type')=='mcp_tool_call']
        self.assertEqual(hashlib.sha256((home/'config.toml').read_bytes()).hexdigest(),original,'Invocation must not persist project trust/approval changes.')
        self.assertEqual(hashlib.sha256(account_config.read_bytes()).hexdigest(),account_hash,'Native test must preserve normal account configuration.')
        self.assertTrue(self.server.requests,'Actual CLI must contact only the offline model provider.')
        witness={'tool':tool,'grant':grant,'resume':resume,'artifacts':str(root),'backend_calls':list(self.server.calls),
                 'native_tool_events':calls,'events':events,'fake_model_requests':len(self.server.requests),'metering':metering}
        self.evidence.append(witness)
        return witness

    def test_without_scoped_approvals_native_cli_reproduces_the_reported_rejection(self):
        result=self.case(grant=False)
        self.assertEqual(result['backend_calls'],[])
        self.assertTrue(any('approval policy is never' in str(call.get('error')) for call in result['native_tool_events']))

    def test_each_authorized_tool_reaches_the_local_backend_and_resume_keeps_permissions(self):
        for tool in FUSION_TOOLS:
            with self.subTest(tool=tool):
                result=self.case(tool=tool,resume=tool=='fusion_mcp_read')
                self.assertEqual(result['backend_calls'],[tool]*(2 if tool=='fusion_mcp_read' else 1))
                self.assertTrue(result['native_tool_events'])
                self.assertTrue(all(call.get('status')=='completed' for call in result['native_tool_events']))

    def test_unlisted_tool_is_not_executed(self):
        result=self.case(tool='forbidden_extra_tool')
        self.assertEqual(result['backend_calls'],[])

    def test_explicitly_disabled_fusion_tool_blocks_before_any_model_request(self):
        with self.assertRaisesRegex(AgentBlocked,'conflicts with the benchmark tool allowlist'):
            self.case(disabled_tool='fusion_mcp_read')
        self.assertEqual(self.server.requests,[])
        self.assertEqual(self.server.calls,[])
        self.evidence.append({'explicit_disabled_tool_blocked_before_model':True})

    def test_native_readonly_shell_turn_succeeds_under_existing_permissions(self):
        result=self.case(tool='exec_command')
        commands=[event['item'] for event in result['events'] if event.get('item',{}).get('type')=='command_execution' and event['type']=='item.completed']
        self.assertTrue(commands)
        self.assertEqual(commands[-1]['exit_code'],0,commands[-1].get('aggregated_output'))
        self.assertIn('# Codex + Agentic Fusion',commands[-1]['aggregated_output'])

    def test_native_readonly_shell_original_process_boundary_baseline(self):
        result=self.case(tool='exec_command',baseline=True)
        commands=[event['item'] for event in result['events'] if event.get('item',{}).get('type')=='command_execution' and event['type']=='item.completed']
        self.assertTrue(commands)
        self.assertEqual(commands[-1]['exit_code'],0,commands[-1].get('aggregated_output'))

    def test_native_shell_with_existing_sandbox_setup_and_only_fake_model_traffic(self):
        result=self.case(tool='exec_command',existing_settings=True,window_probe=True)
        commands=[event['item'] for event in result['events'] if event.get('item',{}).get('type')=='command_execution' and event['type']=='item.completed']
        self.assertTrue(commands)
        self.assertEqual(commands[-1]['exit_code'],0,commands[-1].get('aggregated_output'))
        self.assertEqual(commands[-1]['aggregated_output'].strip(),'0')

    def test_vbs_entrypoint_starts_its_child_without_a_visible_console(self):
        with tempfile.TemporaryDirectory(prefix='No console launcher ') as temporary:
            root=Path(temporary)
            shutil.copyfile(ROOT/'Benchmarking/Run-Benchmark.vbs',root/'Run-Benchmark.vbs')
            (root/'Benchmark.ps1').write_text('''Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public class ConsoleProbe {
 [DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow();
 [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr handle);
}
'@
@{visible=[ConsoleProbe]::IsWindowVisible([ConsoleProbe]::GetConsoleWindow())} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $PSScriptRoot 'witness.json')
''',encoding='utf-8')
            owned=OwnedProcess()
            try:
                child=owned.start(['wscript.exe',str(root/'Run-Benchmark.vbs')],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                child.communicate(timeout=12)
                self.assertEqual(child.returncode,0)
                self.assertTrue(owned.wait_for_children(timeout=12))
                self.assertFalse(json.loads((root/'witness.json').read_text(encoding='utf-8-sig'))['visible'])
                self.evidence.append({'vbs_hidden_console_verified':True})
            finally:owned.close()

    def test_shell_escalation_is_still_denied(self):
        result=self.case(tool='exec_command',escalate=True)
        outputs=[item for request in self.server.requests for item in request.get('input',[]) if item.get('type')=='function_call_output']
        self.assertTrue(any('approval policy' in str(item).lower() and 'never' in str(item).lower() for item in outputs))
        self.assertFalse(any(event.get('item',{}).get('type')=='command_execution' for event in result['events']))

    def test_gui_descendant_is_contained_on_a_private_desktop_without_switching_the_user_desktop(self):
        # Intentionally create a visible-style native window, but only on the
        # private desktop. This never shows it on, or switches, the user's desktop.
        with tempfile.TemporaryDirectory(prefix='Hidden desktop witness ') as temporary:
            root=Path(temporary);script=root/'window.py';witness=root/'window.json'
            script.write_text('''import ctypes,json,subprocess,sys,time
from ctypes import wintypes as w
if len(sys.argv)==2:
    raise SystemExit(subprocess.call([sys.executable,sys.argv[0],sys.argv[1],'child']))
u=ctypes.WinDLL('user32',use_last_error=True);k=ctypes.WinDLL('kernel32')
u.CreateWindowExW.restype=w.HWND
handle=u.CreateWindowExW(0,'STATIC','offline hidden window',0x10000000,0,0,30,30,0,0,0,0)
u.GetThreadDesktop.restype=w.HANDLE
desktop=u.GetThreadDesktop(k.GetCurrentThreadId())
name=ctypes.create_unicode_buffer(256);u.GetUserObjectInformationW(w.HANDLE(desktop),2,name,ctypes.sizeof(name),None)
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({'hwnd':handle,'desktop':name.value}))
time.sleep(2)
''',encoding='utf-8')
            owned=OwnedProcess()
            try:
                child=owned.start([shutil.which('python.exe'),str(script),str(witness)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                deadline=time.monotonic()+5
                while not witness.exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(.02)
                actual=json.loads(witness.read_text())
                self.assertTrue(actual['hwnd'],'The injected child window must actually exist.')
                self.assertEqual(actual['desktop'],owned.desktop_name)
                u=ctypes.WinDLL('user32');u.IsWindow.argtypes=[w.HWND]
                # Native window visibility on a different desktop cannot enter
                # the active desktop's enumeration; we never switch desktops.
                visible=[]
                callback=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
                def visit(hwnd,_):
                    visible.append(int(hwnd));return True
                u.EnumWindows(callback(visit),0)
                self.assertNotIn(actual['hwnd'],visible)
                self.assertIsNone(child.poll(),'Window visibility must be checked while the child is still alive.')
                stdout,stderr=child.communicate(timeout=10)
                self.assertEqual(child.returncode,0,stderr.decode())
                self.evidence.append({'private_desktop_window_witness':actual,'on_user_desktop':False})
            finally:owned.close()


if __name__=='__main__':
    unittest.main(verbosity=2)
