"""Non-interactive native CLI adapters. No permission/sandbox bypass flags."""
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import threading
import time
from owned_process import OwnedProcess
from usage_meter import UsageMeter


class AgentBlocked(RuntimeError):
    pass


FUSION_TOOLS = ('fusion_mcp_read', 'fusion_mcp_execute', 'fusion_mcp_update')


class AgentDriver:
    def __init__(self, agent, model, effort, workspace, endpoint, timeout=900, executable=None):
        self.agent, self.model, self.effort = agent, model, effort
        self.workspace, self.endpoint = Path(workspace), endpoint
        self.timeout = timeout
        self.executable = executable or shutil.which(agent + ('.exe' if os.name == 'nt' else '')) or shutil.which(agent)
        if not self.executable and os.name == 'nt':
            self.executable = self.find_installed_agent()
        if not self.executable:
            raise AgentBlocked(f'{agent} CLI was not found. Install/sign in before starting a run.')
        self.prefix = list(self.executable) if isinstance(self.executable, (tuple, list)) else [self.executable]
        if any(str(value).lower().endswith(('.cmd','.bat')) for value in self.prefix):
            if len(self.prefix)!=1:
                raise AgentBlocked('Custom compound batch CLI wrappers are unsupported for unattended benchmarks.')
            self.prefix = self.npm_prefix(Path(self.prefix[0]).resolve())
        self.disabled_servers = []
        self.session = None
        self.process = None
        self.active_unknown = False
        self.version = ''
        self.usage_meter = UsageMeter()

    def npm_prefix(self, shim):
        """Recognize stock npm launchers; never discard custom wrapper policy.

        Invoke Node directly so arguments remain data and Windows package brokers
        cannot move shim descendants outside the owned CLI Job.
        Stock forms: https://github.com/npm/cmd-shim/blob/main/lib/index.js
        """
        relative = {'codex':'node_modules/@openai/codex/bin/codex.js',
                    'claude':'node_modules/@anthropic-ai/claude-code/cli.js'}[self.agent]
        target = relative.replace('/', '\\')
        head='@ECHO off\nGOTO start\n:find_dp0\nSET dp0=%~dp0\nEXIT /b\n:start\nSETLOCAL\nCALL :find_dp0\n'
        branch='IF EXIST "%dp0%\\node.exe" (\nSET "_prog=%dp0%\\node.exe"\n) ELSE (\nSET "_prog=node"\n'
        tail='endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & '
        invoke='"%_prog%" "%dp0%\\'+target+'" %*'
        forms=[head+branch+'SET PATHEXT=%PATHEXT:;.JS;=;%\n)\n'+tail+invoke,
               head+branch+')\n'+tail+'set PATHEXT=%PATHEXT:;.JS;=;% & '+invoke]
        normalize=lambda text:'\n'.join(re.sub(r'[ \t]+',' ',line.strip()).casefold() for line in text.splitlines() if line.strip())
        payload=shim.read_text(encoding='utf-8-sig',errors='replace') if shim.stat().st_size<=16384 else ''
        standard_characters=all(32<=ord(char)<=126 or char in '\r\n\t' for char in payload)
        if not standard_characters or normalize(payload) not in {normalize(form) for form in forms}:
            raise AgentBlocked('Unrecognized/customized CLI batch shim: its policy was preserved and not bypassed. Use the native CLI or an unmodified npm installation.')
        entry=shim.parent/relative
        node=shim.parent/'node.exe'
        if not node.is_file():
            found=shutil.which('node.exe')
            node=Path(found) if found else None
        if not entry.is_file() or node is None or not node.is_file():
            raise AgentBlocked('The npm CLI package entrypoint or native Node executable is missing; repair that installation before benchmarking.')
        return [str(node),str(entry)]

    def find_installed_agent(self):
        """Reuse launcher discovery without installation or persistent PATH changes."""
        launcher = self.workspace / 'Fusion-Claude.bat'
        if not launcher.is_file():
            return None
        environment = dict(os.environ, AF_BENCHMARK_LAUNCHER=str(launcher), AF_BENCHMARK_AGENT=self.agent)
        code = r'''$ErrorActionPreference='Stop'
$source=[IO.File]::ReadAllText($env:AF_BENCHMARK_LAUNCHER)
$source=$source.Substring($source.LastIndexOf('#PS_BEGIN'))
$errors=$null
$tree=[Management.Automation.Language.Parser]::ParseInput($source,[ref]$null,[ref]$errors)
if($errors){throw 'Launcher discovery could not be parsed.'}
$functions=@($tree.EndBlock.Statements|Where-Object {$_ -is [Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -in @('Get-AgentInstallInfo','Find-AgentCommand')})
if($functions.Count -ne 2){throw 'Shared discovery functions are unavailable.'}
Invoke-Expression (($functions|ForEach-Object {$_.Extent.Text}) -join "`n")
function Add-ToPath {param([string]$Dir)}
$path=Find-AgentCommand -Info (Get-AgentInstallInfo -Agent $env:AF_BENCHMARK_AGENT)
if($path){Write-Output $path}
'''
        result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],
            env=environment, capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        path = result.stdout.strip()
        return path if not result.returncode and Path(path).is_file() else None

    def preflight(self):
        result = subprocess.run([*self.prefix, '--version'], capture_output=True, text=True, timeout=15,
                                cwd=self.workspace,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise AgentBlocked('Selected CLI version probe failed: ' + result.stderr[-1000:])
        self.version = result.stdout.strip()
        command = [*self.prefix, 'exec', '--help'] if self.agent == 'codex' else [*self.prefix, '--help']
        help_result = subprocess.run(command, capture_output=True, text=True, timeout=15,
                                     cwd=self.workspace,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        required = ['--json', '--output-last-message'] if self.agent == 'codex' else ['--print', '--output-format', '--permission-mode']
        if help_result.returncode or any(flag not in help_result.stdout for flag in required):
            raise AgentBlocked('Selected CLI lacks the required non-interactive/event interface.')
        if self.agent == 'codex':
            inventory = subprocess.run([*self.prefix, 'mcp', 'list', '--json'], capture_output=True, text=True, timeout=20,
                                       cwd=self.workspace,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if inventory.returncode:
                raise AgentBlocked('Codex MCP inventory could not be checked for this isolated benchmark.')
            servers = json.loads(inventory.stdout)
            if not isinstance(servers, list):
                raise AgentBlocked('Unrecognized Codex MCP inventory format.')
            self.disabled_servers = [s['name'] for s in servers if isinstance(s, dict) and isinstance(s.get('name'), str) and s['name'] != 'fusion']
            # Validate the same explicit, invocation-scoped configuration before
            # application startup/inference. Fresh projects need no persisted
            # trust: their Fusion config is supplied through trusted CLI args.
            checked = subprocess.run([*self.prefix, *self.codex_config(), 'mcp', 'get', 'fusion', '--json'],
                                     capture_output=True, text=True, timeout=20, cwd=self.workspace,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if checked.returncode:
                raise AgentBlocked('Codex cannot apply the scoped benchmark MCP permissions: ' + checked.stderr[-1000:])
            effective = json.loads(checked.stdout)
            if (effective.get('enabled') is not True or effective.get('disabled_reason') or
                set(effective.get('enabled_tools') or []) != set(FUSION_TOOLS) or
                set(effective.get('disabled_tools') or []) & set(FUSION_TOOLS) or
                effective.get('transport', {}).get('url') != self.endpoint):
                raise AgentBlocked('Codex Fusion configuration conflicts with the benchmark tool allowlist or endpoint; no agent/CAD work started.')

    def codex_config(self):
        values = ['approval_policy="never"', 'sandbox_mode="workspace-write"',
                  'features.plugins=false', 'features.remote_plugin=false', 'features.apps=false',
                  'model_reasoning_effort=' + json.dumps(self.effort),
                  'mcp_servers.fusion.url=' + json.dumps(self.endpoint),
                  'mcp_servers.fusion.enabled=true',
                  'mcp_servers.fusion.enabled_tools=' + json.dumps(FUSION_TOOLS),
                  'mcp_servers.fusion.default_tools_approval_mode="prompt"']
        # Start authorizes these three local Fusion tools for this benchmark.
        # Other tools/servers and shell escalations receive no new approval.
        values += ['mcp_servers.fusion.tools.' + tool + '.approval_mode="approve"' for tool in FUSION_TOOLS]
        values += ['mcp_servers.' + json.dumps(name) + '.enabled=false' for name in self.disabled_servers]
        return [arg for value in values for arg in ('-c', value)]

    def command(self, output, fresh=False):
        if fresh:
            self.session = None
        if self.agent == 'codex':
            command = [*self.prefix, 'exec']
            if self.session:
                command += ['resume']
            command += ['--json', '--skip-git-repo-check', '--output-last-message', str(output), *self.codex_config()]
            if self.model != 'default':
                command += ['--model', self.model]
            if self.session:
                command += [self.session]
            return command + ['-']
        command = [*self.prefix, '--print', '--verbose', '--output-format', 'stream-json',
                   '--permission-mode', 'dontAsk', '--permission-prompts', 'none',
                   '--allowedTools', 'Read,Write,Edit,mcp__fusion__fusion_mcp_read,mcp__fusion__fusion_mcp_execute,mcp__fusion__fusion_mcp_update',
                   '--strict-mcp-config', '--mcp-config', str(self.workspace / '.benchmark-mcp.json'),
                   '--settings', str(self.workspace / 'settings.json'),
                   '--plugin-dir', str(self.workspace / '.agents'), '--effort', self.effort]
        if self.model != 'default':
            command += ['--model', self.model]
        if self.session:
            command += ['--resume', self.session]
        return command

    def run(self, prompt, artifact_dir, fresh=False, cancelled=lambda: False, progress=lambda value: None):
        artifact_dir = Path(artifact_dir)
        artifact_dir.mkdir(parents=True, exist_ok=False)
        (artifact_dir / 'prompt.txt').write_text(prompt, encoding='utf-8')
        output = artifact_dir / 'answer.txt'
        command = self.command(output, fresh)
        requested_session = self.session
        (artifact_dir / 'command.json').write_text(json.dumps(command, indent=2), encoding='utf-8')
        environment = dict(os.environ)
        # Inherit normal account storage; never put credentials/runtime homes in a project.
        environment.pop('CLAUDE_CONFIG_DIR', None)
        environment['PYTHONDONTWRITEBYTECODE'] = '1'
        environment['AGENTIC_BENCHMARK_NO_WINDOWS'] = '1'
        environment.pop('AGENTIC_BENCHMARK_NO_NATIVE_SAVE', None)
        environment['AGENTIC_BENCHMARK_CONTROLLER_SAVES'] = '1'
        start = time.monotonic()
        last_progress = start - 1
        events = queue.Queue()
        answer, usage, observed_session, reported_model = '', None, None, None
        observed_sessions = []
        accounted = False
        def account(completed):
            nonlocal accounted
            result = (self.usage_meter.codex(usage, requested_session, observed_sessions, completed)
                      if self.agent == 'codex' else self.usage_meter.claude(usage, completed))
            accounted = True
            (artifact_dir / 'usage.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
            return result
        def account_failure(error):
            try:
                account(False)
            except OSError as audit_error:
                error.add_note('Usage audit could not be written: ' + str(audit_error))
        with (artifact_dir / 'stderr.txt').open('wb') as stderr, (artifact_dir / 'events.jsonl').open('w', encoding='utf-8') as log:
            owned = OwnedProcess()
            try:
                self.process = owned.start(command, cwd=self.workspace, env=environment, stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=stderr,
                                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except Exception as error:
                self.active_unknown = True
                account_failure(error)
                raise
            process = self.process
            def collect():
                try:
                    total = 0
                    while True:
                        line = process.stdout.readline(4_000_001)
                        if not line:
                            break
                        total += len(line)
                        if len(line) > 4_000_000 or total > 32_000_000:
                            events.put(('error','CLI event output exceeded its bounded limit.'))
                            break
                        events.put(line)
                finally:
                    process.stdout.close()
                    events.put(None)
            reader = threading.Thread(target=collect, daemon=True)
            reader.start()
            def send_input():
                try:
                    process.stdin.write(prompt.encode('utf-8'))
                    process.stdin.close()
                except (OSError, ValueError):
                    pass
                finally:
                    try:
                        process.stdin.close()
                    except (OSError, ValueError):
                        pass
            threading.Thread(target=send_input, daemon=True).start()
            ended = False
            try:
                while not ended:
                    if cancelled() or time.monotonic() - start >= self.timeout:
                        self.active_unknown = True
                        owned.close()  # Exactly this CLI tree, never existing Fusion or named global processes.
                        raise AgentBlocked('Agent cancelled/timed out; in-flight CAD state is unknown and has been retained.')
                    try:
                        raw = events.get(timeout=.1)
                    except queue.Empty:
                        if process.poll() is not None and not owned.wait_for_children():
                            raise AgentBlocked('The CLI exited while owned child processes were still running; in-flight CAD has been retained.')
                        continue
                    if raw is None:
                        ended = True
                        continue
                    if isinstance(raw, tuple):
                        raise AgentBlocked(raw[1])
                    line = raw.decode('utf-8', errors='replace')
                    log.write(line); log.flush()
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get('type') == 'thread.started':
                        observed_session = event.get('thread_id')
                        observed_sessions.append(observed_session)
                    if event.get('session_id'):
                        observed_session = event['session_id']
                        observed_sessions.append(observed_session)
                    if isinstance(event.get('model'), str):
                        reported_model = event['model']
                    if event.get('type') == 'turn.completed':
                        usage = event.get('usage')
                    if event.get('type') == 'item.completed' and event.get('item', {}).get('type') == 'agent_message':
                        answer = event['item'].get('text', '')
                    if event.get('type') == 'result':
                        usage = event.get('usage')
                        if 'total_cost_usd' in event and isinstance(usage, dict):
                            usage = dict(usage, reported_cost_usd=event['total_cost_usd'])
                        if event.get('is_error'):
                            raise AgentBlocked('Agent returned an error: ' + str(event.get('result', ''))[:1000])
                        answer = event.get('result', answer)
                    now = time.monotonic()
                    if now - last_progress >= .25:
                        progress(event.get('type', 'event'))
                        last_progress = now
                process.wait(timeout=5)
                if process.returncode:
                    raise AgentBlocked(f'Agent exited with code {process.returncode}; see {artifact_dir / "stderr.txt"}.')
                if not owned.wait_for_children():
                    raise AgentBlocked('The CLI left running child processes; in-flight CAD has been retained.')
                if output.is_file():
                    answer = output.read_text(encoding='utf-8')
                else:
                    output.write_text(answer, encoding='utf-8')
                self.session = observed_session or self.session
                if not answer.strip() or not isinstance(self.session, str) or not self.session.strip():
                    raise AgentBlocked('The CLI did not return an answer and a verifiable session identity.')
                return dict(answer=answer, **account(True), session=self.session,
                            elapsed_seconds=time.monotonic()-start, cli_version=self.version, reported_model=reported_model)
            except Exception as error:
                self.active_unknown = True
                if not accounted:
                    account_failure(error)
                raise
            finally:
                owned.close()
                if process.poll() is None:
                    process.terminate()
                    self.active_unknown = True
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.active_unknown = True
                reader.join(timeout=1)
                self.process = None
