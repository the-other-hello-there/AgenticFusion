"""Lifecycle regression checks using mocked GUI processes; no live app is closed."""
import json
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / "AgenticFusionTemplate/.agents/scripts/application-session.ps1"
FIXTURE = r'''
param([string]$Helper, [string]$Project, [string]$Store, [string]$Case)
$ErrorActionPreference = 'Stop'
. $Helper -LibraryOnly -ProjectDir $Project -StateRoot $Store
$script:fakeApp = [pscustomobject]@{ process_id = 424242; name = 'Fusion360'; executable = 'C:\Apps\Fusion360.exe'; started_utc = [datetime]::UtcNow.AddHours(-13).ToString('o') }
$script:closeCalls = 0; $script:launchCalls = 0; $script:canClose = $true
function Get-AppIdentity([int]$TargetId) { if ($TargetId -eq 424242) { return $script:fakeApp }; return $null }
function Get-SystemMemorySnapshot { return [pscustomobject]@{total_bytes=16000;available_bytes=8000;committed_bytes=8000;commit_limit_bytes=32000} }
function Close-AppProcess($Entry) { $script:closeCalls++; return $script:canClose }
function Start-AppProcess($Entry) { $script:launchCalls++; return 424243 }
function Record-Checkpoint {
    $script:Action = 'Checkpoint'; $script:SavedStateVerified = $true
    $script:CleanupVerified = $true; $script:ApplicationIdle = $true
    $result = Invoke-SessionAction
    $script:CheckpointId = $result.application.checkpoint.id
    return $result
}
$script:ProcessId = 424242
$caught = $null; $result = $null
try {
    if ($Case -eq 'external_state') { $script:StateRoot = Join-Path $Project 'runtime-data' }
    if ($Case -eq 'agent_excluded') { $script:fakeApp.name = 'codex' }
    $script:Action = 'Register'; $registration = Invoke-SessionAction
    if ($Case -eq 'reattach_arguments') {
        $script:ArgumentsJson='["--keep"]';Invoke-SessionAction | Out-Null
        $script:ArgumentsJson='[]';$again=Invoke-SessionAction
        $kept=@($again.application.arguments)
        $script:sessionArgumentsExplicit=$true
        $cleared=Invoke-SessionAction
        $result=@{kept=$kept;cleared=@($cleared.application.arguments);started=$cleared.application.started_utc}
    } elseif ($Case -in @('invalid_health_policy','disabled_health_policy')) {
        $context = Join-Path $Project 'Project\Context'
        New-Item -ItemType Directory -Path $context -Force | Out-Null
        $policy = if ($Case -eq 'invalid_health_policy') { '{"schema":1,"min_available_fraction":2}' } else { '{"schema":1,"enabled":false}' }
        [IO.File]::WriteAllText((Join-Path $context 'Application-Health.json'),$policy,(New-Object Text.UTF8Encoding($false)))
        function Get-SystemMemorySnapshot { throw 'Disabled/invalid optional policy must not sample memory.' }
        $script:Action='Status';$result=Invoke-SessionAction
    } elseif ($Case -eq 'monitor_command') {
        function Start-Process {
            param($FilePath, $ArgumentList, $WindowStyle)
            $script:monitorCommand = @{ file = $FilePath; arguments = $ArgumentList; style = $WindowStyle }
        }
        Start-SessionMonitor
        $result = $script:monitorCommand
    } elseif ($Case -eq 'deadline') {
        $script:Action = 'Register'; $again = Invoke-SessionAction
        $script:Action = 'Status'; $result = Invoke-SessionAction
    } elseif ($Case -eq 'checkpoint_needs_cleanup') {
        $script:Action = 'Checkpoint'; $script:SavedStateVerified = $true; $script:ApplicationIdle = $true
        $result = Invoke-SessionAction
    } else {
        if ($Case -ne 'missing_checkpoint') { $checkpoint = Record-Checkpoint }
        $script:Action = 'Restart'; $script:UserApproved = $true; $script:ApplicationIdle = $true
        if ($Case -eq 'approval_required') { $script:UserApproved = $false }
        if ($Case -eq 'context_changed') { Add-Content -LiteralPath (Join-Path $Project 'Project.md') -Value 'new pending task' }
        if ($Case -eq 'expired_checkpoint') {
            $state = Read-SessionState
            $state.applications[0].checkpoint.saved_utc = [datetime]::UtcNow.AddMinutes(-6).ToString('o')
            Write-SessionState $state
        }
        if ($Case -eq 'pid_reused') { $script:fakeApp.started_utc = [datetime]::UtcNow.ToString('o') }
        if ($Case -eq 'close_blocked') { $script:canClose = $false }
        if ($Case -eq 'unused_close') { $script:Action = 'Close'; $script:UserApproved = $false; $script:UnusedVerified = $true }
        if ($Case -eq 'idle_required') { $script:ApplicationIdle = $false }
        $result = Invoke-SessionAction
    }
} catch { $caught = $_.Exception.Message }
@{ result = $result; error = $caught; close_calls = $script:closeCalls; launch_calls = $script:launchCalls;
    project_exists = (Test-Path -LiteralPath (Join-Path $Project 'Project.md')) } | ConvertTo-Json -Depth 20
'''


@unittest.skipUnless(os.name == "nt", "Windows process lifecycle helper")
class ApplicationSessionChecks(unittest.TestCase):
    def test_reattachment_preserves_options_unless_an_explicit_empty_list_clears_them(self):
        result=self.case('reattach_arguments')
        self.assertIsNone(result['error'])
        self.assertEqual(result['result']['kept'],['--keep'])
        self.assertEqual(result['result']['cleared'],[])
        self.assertEqual(result['close_calls'],0);self.assertEqual(result['launch_calls'],0)

    def test_optional_health_policy_cannot_disable_deadline_or_trigger_application_actions(self):
        for name in ('invalid_health_policy','disabled_health_policy'):
            with self.subTest(name=name):
                result=self.case(name)
                self.assertIsNone(result['error'])
                self.assertTrue(result['result']['block_new_application_work'])
                app=result['result']['applications'][0]
                self.assertTrue(app['maintenance_due'])
                if name=='invalid_health_policy':self.assertIn('policy_error',app['resource_health'])
                else:self.assertIsNone(app['resource_health'])
                self.assertEqual(result['close_calls'],0);self.assertEqual(result['launch_calls'],0)

    def test_unicode_arguments_empty_single_multiple_and_invalid_inputs_round_trip_without_launch(self):
        with tempfile.TemporaryDirectory(prefix='session é 雪 spaces ') as temporary:
            root=Path(temporary);project=root/'project';project.mkdir()
            (project/'Agentic-Fusion.md').write_text('Shared rules',encoding='utf-8')
            (project/'Project.md').write_text('Keep pending work',encoding='utf-8')
            payload=[[],[''],['one'],['é 雪','two words','quote"here','trailing\\'],[]]
            (root/'args.json').write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
            probe=root/'probe.ps1'
            probe.write_text(r'''param($Helper,$Project,$Store,$InputFile)
$ErrorActionPreference='Stop'
. $Helper -LibraryOnly -ProjectDir $Project -StateRoot $Store -ArgumentsJson '[]'
function Get-AppIdentity { return [pscustomobject]@{process_id=424242;name='Fusion360';executable='C:\Apps\Fusion360.exe';started_utc='2026-01-01T00:00:00Z'} }
$script:Action='Register';$script:ProcessId=424242
$cases=Get-Content -LiteralPath $InputFile -Raw -Encoding UTF8 | ConvertFrom-Json
$output=@()
foreach ($item in $cases) {
    $script:ArgumentsJson=ConvertTo-Json -InputObject @($item) -Compress
    $entry=(Invoke-SessionAction).application
    $output+=,@($entry.arguments)
}
$invalid=0
foreach ($bad in @('[null]','[1]','[true]','["one",["nested"]]','{}','null')) {
    $script:ArgumentsJson=$bad
    try { Invoke-SessionAction | Out-Null } catch { $invalid++ }
}
$state=Read-SessionState
@{arguments=$output;invalid=$invalid;project=$state.project;started=$state.applications[0].started_utc} | ConvertTo-Json -Depth 20
''',encoding='utf-8')
            result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                                   '-File',str(probe),str(HELPER),str(project),str(root/'store'),str(root/'args.json')],
                                  capture_output=True,text=True,encoding='utf-8-sig',timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            data=json.loads(result.stdout);self.assertEqual(data['arguments'],payload);self.assertEqual(data['invalid'],6)
            self.assertEqual(data['project'],str(project));self.assertEqual(data['started'],'2026-01-01T00:00:00Z')

    def test_resource_pressure_scales_to_device_and_unknown_is_not_a_healthy_measurement(self):
        with tempfile.TemporaryDirectory() as temporary:
            probe=Path(temporary)/'probe.ps1'
            probe.write_text(r'''param($Helper)
. $Helper -LibraryOnly
$policy=[pscustomobject]@{min_available_fraction=0.1;max_commit_fraction=0.9}
$results=@()
foreach ($sample in @(
    [pscustomobject]@{total_bytes=8000;available_bytes=400;committed_bytes=19000;commit_limit_bytes=20000},
    [pscustomobject]@{total_bytes=64000;available_bytes=3200;committed_bytes=76000;commit_limit_bytes=80000},
    [pscustomobject]@{total_bytes=8000;available_bytes=4000;committed_bytes=5000;commit_limit_bytes=20000},
    [pscustomobject]@{total_bytes=$null;available_bytes=$null;committed_bytes=$null;commit_limit_bytes=$null})) {
    $results+=Get-ResourceHealth $sample $policy
}
function Get-CimInstance {
    param($ClassName,$OperationTimeoutSec,$ErrorAction)
    if ($ClassName -eq 'Win32_OperatingSystem') { return [pscustomobject]@{TotalVisibleMemorySize=8192;FreePhysicalMemory=$null} }
    return [pscustomobject]@{CommittedBytes=$null;CommitLimit=32768}
}
$results+=Get-ResourceHealth (Get-SystemMemorySnapshot) $policy
ConvertTo-Json -InputObject $results -Depth 10
''',encoding='utf-8')
            result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(probe),str(HELPER)],
                                  capture_output=True,text=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);data=json.loads(result.stdout)
            for value in data[:2]:
                self.assertEqual(value['warnings'],['low_available_memory','high_commit_pressure'])
                self.assertTrue(value['checkpoint_recommended']);self.assertFalse(value['automatic_restart'])
            self.assertEqual(data[2]['warnings'],[]);self.assertTrue(data[2]['telemetry_complete'])
            self.assertIsNone(data[3]['available_fraction']);self.assertFalse(data[3]['telemetry_complete'])
            self.assertFalse(data[3]['checkpoint_recommended'])
            self.assertIsNone(data[4]['available_fraction']);self.assertIsNone(data[4]['commit_fraction'])
            self.assertFalse(data[4]['telemetry_complete']);self.assertEqual(data[4]['warnings'],[])

    def test_default_project_is_derived_from_script_after_binding_from_an_unrelated_directory(self):
        # Exercise the real -File entrypoint with no ProjectDir, unlike library fixtures.
        with tempfile.TemporaryDirectory(prefix='Default session path ') as temporary:
            result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                                     '-File',str(HELPER),'-Action','Status','-StateRoot',str(Path(temporary)/'state')],
                                    cwd=temporary,capture_output=True,text=True,timeout=20,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            data=json.loads(result.stdout)
            expected=hashlib.sha256(str(HELPER.parents[2]).lower().encode('utf-8')).hexdigest().upper()[:24]
            self.assertEqual(Path(data['state_file']).name,expected+'.json')

    def test_benchmark_monitor_and_notice_do_not_open_any_windows(self):
        with tempfile.TemporaryDirectory(prefix='Silent lifecycle ') as temporary:
            probe=Path(temporary)/'probe.ps1'
            probe.write_text('''param($Helper)
$env:AGENTIC_BENCHMARK_NO_WINDOWS='1'
. $Helper -LibraryOnly
function Start-Process { throw 'A benchmark monitor must not launch a separate process.' }
function Add-Type { throw 'A benchmark notice must not create UI controls.' }
Start-SessionMonitor
Show-MaintenanceNotice ([pscustomobject]@{kind='Fusion'})
''',encoding='utf-8')
            result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                                   '-File',str(probe),str(HELPER)],capture_output=True,text=True,timeout=20,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('maintenance deadline',result.stdout)

    def case(self, name):
        with tempfile.TemporaryDirectory(prefix="application session spaces ") as temporary:
            root = Path(temporary)
            project = root / "portable project"
            project.mkdir()
            (project / "Agentic-Fusion.md").write_text("Shared rules", encoding="utf-8")
            (project / "Project.md").write_text("# Current state\nPending: resume verified CAD work\n", encoding="utf-8")
            fixture = root / "fixture.ps1"
            fixture.write_text(FIXTURE, encoding="utf-8")
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                     "-File", str(fixture), str(HELPER), str(project), str(root / "external state"), name],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return json.loads(result.stdout)

    def test_deadline_uses_real_process_age_and_reattachment_does_not_reset_it(self):
        result = self.case("deadline")
        self.assertIsNone(result["error"])
        app = result["result"]["applications"][0]
        self.assertGreaterEqual(app["runtime_hours"], 13)
        self.assertTrue(app["maintenance_due"])
        self.assertTrue(app["checkpoint_recommended"])
        self.assertTrue(result["result"]["block_new_application_work"])
        self.assertEqual(result["close_calls"], 0)

    def test_restart_requires_approval_checkpoint_idle_and_unchanged_identity_and_context(self):
        cases = {"approval_required": "approval", "missing_checkpoint": "checkpoint", "context_changed": "context changed",
                 "expired_checkpoint": "current checkpoint", "pid_reused": "identity changed", "idle_required": "idle"}
        for name, message in cases.items():
            with self.subTest(case=name):
                result = self.case(name)
                self.assertIn(message, result["error"])
                self.assertEqual(result["close_calls"], 0)
                self.assertEqual(result["launch_calls"], 0)

    def test_checkpoint_cannot_attest_unperformed_cleanup(self):
        result = self.case("checkpoint_needs_cleanup")
        self.assertIn("completed context-preserving cleanup", result["error"])
        self.assertEqual(result["close_calls"], 0)

    def test_blocked_close_does_not_force_quit_or_start_duplicate(self):
        result = self.case("close_blocked")
        self.assertIsNone(result["error"])
        self.assertEqual(result["result"]["status"], "close_pending_or_blocked")
        self.assertEqual(result["close_calls"], 1)
        self.assertEqual(result["launch_calls"], 0)

    def test_approved_restart_is_graceful_and_requires_post_launch_verification(self):
        result = self.case("approved_restart")
        self.assertIsNone(result["error"])
        self.assertEqual(result["close_calls"], 1)
        self.assertEqual(result["launch_calls"], 1)
        self.assertEqual(result["result"]["status"], "restart_launched_rebind_and_verify_required")
        self.assertTrue(result["project_exists"])

    def test_unused_application_can_close_without_restart_or_extra_approval(self):
        result = self.case("unused_close")
        self.assertIsNone(result["error"])
        self.assertEqual(result["result"]["status"], "closed")
        self.assertEqual(result["launch_calls"], 0)

    def test_ai_agents_and_runtime_inside_project_are_rejected(self):
        for name, message in (("agent_excluded", "AI agents"), ("external_state", "outside the portable project")):
            with self.subTest(case=name):
                result = self.case(name)
                self.assertIn(message, result["error"])
                self.assertEqual(result["close_calls"], 0)

    def test_monitor_uses_the_shipped_helper_and_hidden_window_with_quoted_paths(self):
        result = self.case("monitor_command")
        self.assertIsNone(result["error"])
        command = result["result"]
        self.assertEqual(command["style"], "Hidden")
        args = command["arguments"]
        self.assertEqual(args[args.index("-File") + 1], '"' + str(HELPER) + '"')
        self.assertEqual(args[args.index("-Action") + 1], "Watch")
        self.assertTrue(args[args.index("-ProjectDir") + 1].startswith('"'))


if __name__ == "__main__":
    unittest.main(verbosity=2)
