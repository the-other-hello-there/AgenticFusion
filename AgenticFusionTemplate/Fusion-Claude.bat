@echo off
rem =====================================================================
rem  Agentic Fusion launcher (single file: batch header + PowerShell)
rem  - Double-click: uses the folder this file is in as the project folder
rem  - Or drag a project folder onto this file to use that folder instead
rem  - Fusion-Codex.bat calls this file with --codex to launch Codex
rem  - Fixes PATH if the selected agent can't be found
rem  - Offers the selected CLI's official installer only with user permission
rem  - Checks for template and agent CLI updates; applies them only with permission
rem  - Initializes missing project files and ensures the Fusion MCP settings
rem  - Use --setup-only to initialize without opening Fusion or an agent
rem  Edit the settings in the PowerShell section below if needed.
rem =====================================================================
setlocal
set "SELF=%~f0"
set "PROJDIR=%~dp0"
set "SETUP_ONLY="
set "AGENT=claude"
:parse_args
if "%~1"=="" goto args_done
if /I "%~1"=="--setup-only" set "SETUP_ONLY=1"
if /I "%~1"=="--codex" set "AGENT=codex"
if /I not "%~1"=="--setup-only" if /I not "%~1"=="--codex" set "PROJDIR=%~1"
shift
goto parse_args
:args_done
set "PS_ARGS=-NoExit"
if defined SETUP_ONLY set "PS_ARGS="
powershell.exe -NoProfile -ExecutionPolicy Bypass %PS_ARGS% -Command "$f=[System.IO.File]::ReadAllText($env:SELF); $i=$f.LastIndexOf('#PS_BEGIN'); Invoke-Expression $f.Substring($i)"
goto :eof

#PS_BEGIN
# ----------------------------- Settings ------------------------------
$FusionPath     = ""          # optional: full path to Fusion .exe or .lnk
$ProcessName    = "Fusion360" # process name used to detect a running Fusion
$McpName        = "fusion"    # name the MCP server is registered under
$McpPort        = 27182       # Fusion MCP server port
$TimeoutSeconds = 120         # how long to wait for the MCP server
$ProjectDir     = $env:PROJDIR
$TemplateDir    = Split-Path -Parent $env:SELF
# ---------------------------------------------------------------------

function Test-McpPort {
    param([int]$Port)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        if ($iar.AsyncWaitHandle.WaitOne(500) -and $client.Connected) {
            $client.EndConnect($iar)
            return $true
        }
        return $false
    }
    catch { return $false }
    finally { $client.Close() }
}

function Find-FusionLauncher {
    $roots = @(
        "$env:APPDATA\Microsoft\Windows\Start Menu\Programs",
        "$env:ProgramData\Microsoft\Windows\Start Menu\Programs"
    )
    foreach ($root in $roots) {
        if (Test-Path -LiteralPath $root) {
            $lnk = Get-ChildItem -LiteralPath $root -Recurse -Filter "*Fusion*.lnk" -ErrorAction SilentlyContinue |
                   Where-Object { $_.Name -notmatch "Uninstall|Update|Manager|Help|Documentation" } |
                   Select-Object -First 1
            if ($lnk) { return $lnk.FullName }
        }
    }
    return $null
}

# Adds a folder to the persistent user PATH (no duplicates) AND to this
# session's PATH. Programs started from Explorer don't see PATH changes
# until restart, so fixing the current session is what makes it work now.
function Add-ToPath {
    param([string]$Dir)
    $want = $Dir.TrimEnd('\')

    $userPath = [Environment]::GetEnvironmentVariable('PATH', 'User')
    $entries = @()
    if ($userPath) { $entries = @($userPath.Split(';') | Where-Object { $_ }) }
    $inUser = $entries | Where-Object { $_.TrimEnd('\') -ieq $want }
    if (-not $inUser) {
        [Environment]::SetEnvironmentVariable('PATH', (($entries + $Dir) -join ';'), 'User')
        Write-Host "Added $Dir to your user PATH." -ForegroundColor Yellow
    }

    $procEntries = @($env:PATH.Split(';') | Where-Object { $_ })
    $inProc = $procEntries | Where-Object { $_.TrimEnd('\') -ieq $want }
    if (-not $inProc) { $env:PATH = "$env:PATH;$Dir" }
}

function Get-AgentInstallInfo {
    param([ValidateSet('claude','codex')][string]$Agent)
    $directories = @()
    if ($Agent -eq 'claude') {
        if ($env:USERPROFILE) { $directories += Join-Path $env:USERPROFILE '.local\bin' }
        $label = 'Claude Code'
        $installerUrl = 'https://claude.ai/install.ps1'
        $helpUrl = 'https://code.claude.com/docs/en/setup'
    } else {
        if ($env:CODEX_INSTALL_DIR) { $directories += [Environment]::ExpandEnvironmentVariables($env:CODEX_INSTALL_DIR) }
        if ($env:LOCALAPPDATA) { $directories += Join-Path $env:LOCALAPPDATA 'Programs\OpenAI\Codex\bin' }
        $label = 'Codex CLI'
        $installerUrl = 'https://chatgpt.com/codex/install.ps1'
        $helpUrl = 'https://learn.chatgpt.com/docs/enterprise/windows-deployment'
    }
    if ($env:APPDATA) { $directories += Join-Path $env:APPDATA 'npm' }
    return [pscustomobject]@{ Agent = $Agent; Label = $label; InstallerUrl = $installerUrl;
        HelpUrl = $helpUrl; Directories = @($directories | Select-Object -Unique) }
}

function Find-AgentCommand {
    param($Info)
    # Resolve native/npm application shims, rather than a blocked npm .ps1 or a shell alias.
    $command = Get-Command -Name $Info.Agent -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { return $command.Source }
    foreach ($dir in $Info.Directories) {
        foreach ($extension in @('.exe','.cmd')) {
            $candidate = Join-Path $dir ($Info.Agent + $extension)
            if (Test-Path -LiteralPath $candidate -PathType Leaf) {
                Add-ToPath -Dir $dir
                return [IO.Path]::GetFullPath($candidate)
            }
        }
    }
    return $null
}

function Refresh-SessionPath {
    # An installer changes its own environment and may persist PATH; refresh this launcher too.
    $entries = @()
    if ($env:PATH) { $entries = @($env:PATH.Split(';') | Where-Object { $_ }) }
    foreach ($scope in @('Machine','User')) {
        $persisted = [Environment]::GetEnvironmentVariable('PATH', $scope)
        if (-not $persisted) { continue }
        foreach ($dir in @($persisted.Split(';') | Where-Object { $_ })) {
            if (-not ($entries | Where-Object { $_.TrimEnd('\') -ieq $dir.TrimEnd('\') })) { $entries += $dir }
        }
    }
    $env:PATH = $entries -join ';'
}

function Receive-AgentInstaller {
    param([string]$Uri, [string]$Destination)
    Invoke-WebRequest -UseBasicParsing -Uri $Uri -OutFile $Destination -TimeoutSec 120 -ErrorAction Stop
}

function Invoke-DownloadedInstaller {
    param([string]$InstallerFile)
    # A child process contains the installer's exit statements and environment changes.
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $InstallerFile | Out-Host
    return $LASTEXITCODE
}

function Install-AgentCli {
    param($Info)
    $temporary = Join-Path ([IO.Path]::GetTempPath()) ('AgenticFusion-' + $Info.Agent + '-install-' + [guid]::NewGuid().ToString('N') + '.ps1')
    $originalTls = [Net.ServicePointManager]::SecurityProtocol
    try {
        [Net.ServicePointManager]::SecurityProtocol = $originalTls -bor [Net.SecurityProtocolType]::Tls12
        Receive-AgentInstaller -Uri $Info.InstallerUrl -Destination $temporary
        if (-not (Test-Path -LiteralPath $temporary -PathType Leaf) -or (Get-Item -LiteralPath $temporary).Length -eq 0) {
            throw 'The installer download was empty or missing.'
        }
        $installerExit = Invoke-DownloadedInstaller -InstallerFile $temporary
        if ($installerExit -ne 0) { throw "$($Info.Label) installer exited with code $installerExit." }
    } finally {
        [Net.ServicePointManager]::SecurityProtocol = $originalTls
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
    }
}

function Confirm-AgentInstallation {
    param([ValidateSet('claude','codex')][string]$Agent)
    if ($env:SETUP_ONLY -eq '1') { return $null }
    $info = Get-AgentInstallInfo -Agent $Agent
    $command = Find-AgentCommand -Info $info
    if ($command) { return $command }
    Write-Host "$($info.Label) ('$Agent') was not found on PATH or in its usual install folders." -ForegroundColor Yellow
    Write-Host "Official installer: $($info.InstallerUrl)"
    try { $answer = Read-Host "Download and run this installer for your Windows user? [y/N]" }
    catch { Write-Warning 'Installation permission was not provided. Startup stopped.'; return $null }
    if ($answer -notmatch '^\s*(?i:y|yes)\s*$') {
        Write-Host "$($info.Label) was not installed. Run this launcher again when ready."
        return $null
    }
    try {
        Write-Host "Installing $($info.Label)..." -ForegroundColor Cyan
        Install-AgentCli -Info $info
        Refresh-SessionPath
        $command = Find-AgentCommand -Info $info
        if (-not $command) { throw 'The installer finished, but the selected CLI could not be found.' }
        $version = & $command --version | Out-String
        if ($LASTEXITCODE -ne 0 -or -not $version.Trim()) { throw 'The installed CLI did not pass its --version check.' }
        Write-Host "$($info.Label) is ready: $($version.Trim())" -ForegroundColor Green
        return $command
    } catch {
        Write-Warning "$($info.Label) installation did not complete: $($_.Exception.Message)"
        Write-Host "Install or repair it using $($info.HelpUrl), then run this launcher again."
        return $null
    }
}

function Confirm-StartupUpdate {
    param([string]$Question)
    try { $answer = Read-Host "$Question [y/N]" } catch { return $false }
    return ($answer -match '^\s*(?i:y|yes)\s*$')
}

# Startup check for template updates: read-only preview first, applied only with permission.
function Invoke-TemplateUpdateCheck {
    $updater = Join-Path $ProjectDir '.updater\update_template.py'
    if (-not (Test-Path -LiteralPath $updater -PathType Leaf)) { return }
    if (-not (Get-Command -Name py -CommandType Application -ErrorAction SilentlyContinue)) {
        Write-Warning 'Template update check skipped: Python 3.11+ with the py launcher is required.'
        return
    }
    Write-Host 'Checking for template updates...'
    $projectArg = Join-Path $ProjectDir '.'
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & py -3 $updater --project-dir $projectArg --project-branch --check 2>$null | Out-String
        $exitCode = $LASTEXITCODE
    } finally { $ErrorActionPreference = $previousPreference }
    $report = $null
    $start = $output.IndexOf('{'); $end = $output.LastIndexOf('}')
    if ($start -ge 0 -and $end -gt $start) { try { $report = $output.Substring($start, $end - $start + 1) | ConvertFrom-Json } catch { } }
    if (-not $report) {
        Write-Warning "Template update check did not complete (exit $exitCode); continuing with the installed template. Run updater.bat to check manually."
        return
    }
    switch ($report.status) {
        'up_to_date' { Write-Host "Template is up to date on $($report.branch)." -ForegroundColor Green }
        'conflicts' { Write-Warning "A template update for $($report.branch) is held by $(@($report.conflicts).Count) locally edited file(s). Run updater.bat to review; nothing was changed." }
        'check' {
            Write-Host "Template update available on $($report.branch): $(@($report.changes).Count) file(s)." -ForegroundColor Yellow
            if (-not (Confirm-StartupUpdate 'Apply the template update now (local edits are preserved, backups kept)?')) {
                Write-Host 'Template update skipped; run updater.bat later.'
                return
            }
            $ErrorActionPreference = 'Continue'
            try { & py -3 $updater --project-dir $projectArg --branch $report.branch | Out-Host; $applyExit = $LASTEXITCODE }
            finally { $ErrorActionPreference = $previousPreference }
            if ($applyExit -eq 0) { Write-Host 'Template updated. Launcher changes take effect the next time it starts.' -ForegroundColor Green }
            else { Write-Warning "Template update did not complete (exit $applyExit); see the messages above." }
        }
        default { Write-Warning "Template update check returned status '$($report.status)'; run updater.bat to review." }
    }
}

function Get-VersionNumber {
    param([string]$Text)
    $match = [regex]::Match([string]$Text, '\d+\.\d+\.\d+')
    if ($match.Success) { return [version]$match.Value }
    return $null
}

# Startup check for the selected agent CLI against its published npm release; applied only with permission.
function Invoke-AgentUpdateCheck {
    param([string]$Command)
    $info = Get-AgentInstallInfo -Agent $env:AGENT
    $package = if ($env:AGENT -eq 'claude') { '@anthropic-ai/claude-code' } else { '@openai/codex' }
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $installed = Get-VersionNumber (& $Command --version 2>$null | Out-String) }
    finally { $ErrorActionPreference = $previousPreference }
    try {
        $latestText = (Invoke-RestMethod -UseBasicParsing -Uri "https://registry.npmjs.org/$package/latest" -TimeoutSec 10 -ErrorAction Stop).version
        $latest = Get-VersionNumber $latestText
    } catch { $latest = $null }
    if (-not $installed -or -not $latest) {
        Write-Warning "$($info.Label) update check did not complete; continuing with the installed version."
        return $Command
    }
    if ($installed -ge $latest) {
        Write-Host "$($info.Label) is up to date ($installed)." -ForegroundColor Green
        return $Command
    }
    Write-Host "$($info.Label) update available: $installed -> $latest." -ForegroundColor Yellow
    if (-not (Confirm-StartupUpdate "Update $($info.Label) now?")) {
        Write-Host "$($info.Label) update skipped."
        return $Command
    }
    $ErrorActionPreference = 'Continue'
    try {
        if ($env:AGENT -eq 'claude') { & $Command update | Out-Host }
        elseif ($env:APPDATA -and $Command.StartsWith((Join-Path $env:APPDATA 'npm'), [StringComparison]::OrdinalIgnoreCase)) {
            & npm install -g "$package@latest" | Out-Host
        }
        else { Install-AgentCli -Info $info }
        Refresh-SessionPath
        $updated = Find-AgentCommand -Info $info
        if ($updated) { $Command = $updated }
        $now = Get-VersionNumber (& $Command --version 2>$null | Out-String)
        if ($now -and $now -ge $latest) { Write-Host "$($info.Label) updated to $now." -ForegroundColor Green }
        else { Write-Warning "$($info.Label) still reports $now; continuing with the installed version." }
    } catch { Write-Warning "$($info.Label) update did not complete: $($_.Exception.Message)" }
    finally { $ErrorActionPreference = $previousPreference }
    return $Command
}

function Write-ProjectJson {
    param([string]$File, [object]$Data)
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($File, (($Data | ConvertTo-Json -Depth 20) + "`n"), $utf8)
}

function Initialize-ProjectFiles {
    $portable = @(
        'Fusion-Claude.bat', 'Fusion-Codex.bat', 'updater.bat', 'Agentic-Fusion.md', 'DfAM.md', 'FDM-Slicing.md', 'Printers.json', 'Independent-Review.md', 'Review-Policy.json', 'CLAUDE.md', 'AGENTS.md', '.gitignore',
        '.updater\Template-Manifest.json', '.updater\update_template.py', '.updater\.gitignore', '.updater\README.md',
        '.mcp.json', 'settings.json', '.codex\config.toml',
        '.codex\hooks.json', '.agents\hooks\hooks.json', '.agents\scripts\task-complete.ps1',
        '.agents\scripts\application-session.ps1',
        '.agents\scripts\review_guard.py',
        '.agents\scripts\secondary_verification.py', '.agents\scripts\secondary-verification.ps1',
        '.agents\scripts\project-resources.ps1',
        '.agents\skills\graphify\SKILL.md',
        '.agents\skills\graphify\references\maintenance.md',
        '.agents\skills\graphify\scripts\graph_context.py',
        '.agents\skills\fusion-model\references\incremental-work.md',
        '.agents\skills\fusion-model\references\modular-design.md',
        '.agents\skills\fusion-print\references\test-coupons.md',
        '.agents\skills\fusion-print\references\mesh-quality.md',
        '.agents\skills\orca-slice\references\profiles.md',
        '.agents\skills\orca-slice\references\test-jobs.md',
        '.agents\skills\orca-slice\scripts\profiles.py',
        '.agents\scripts\watch_fusion.py',
        '.agents\scripts\evidence_gate.py',
        '.agents\skills\project-resources\SKILL.md',
        '.agents\skills\project-resources\references\workspace.md',
        '.agents\.claude-plugin\plugin.json',
        '.agents\skills\application-session\SKILL.md',
        '.agents\skills\application-session\references\lifecycle.md',
        '.agents\skills\application-session\references\secondary-verification-notices.md',
        '.agents\skills\fusion-model\SKILL.md',
        '.agents\skills\fusion-model\references\design-and-assembly.md',
        '.agents\skills\fusion-model\references\mcp.md',
        '.agents\skills\fusion-model\references\timeline.md',
        '.agents\skills\fusion-model\references\helpers.md',
        '.agents\skills\fusion-model\references\verification.md',
        '.agents\skills\fusion-model\references\reference-comparison.md',
        '.agents\skills\fusion-model\scripts\fusion_helpers.py',
        '.agents\skills\fusion-model\references\components.md',
        '.agents\skills\fusion-model\references\sketches-and-features.md',
        '.agents\skills\fusion-model\references\fillets.md',
        '.agents\skills\fusion-print\SKILL.md',
        '.agents\skills\fusion-print\references\sizes-and-fits.md',
        '.agents\skills\fusion-print\references\overhangs-and-bed.md',
        '.agents\skills\fusion-print\references\voids-and-cables.md',
        '.agents\skills\fusion-print\references\mechanisms-and-fasteners.md',
        '.agents\skills\fusion-print\references\orientation.md',
        '.agents\skills\fusion-print\references\scan.md',
        '.agents\skills\fusion-print\references\improvement.md',
        '.agents\skills\fusion-print\references\print-in-place.md',
        '.agents\skills\fusion-repair\SKILL.md',
        '.agents\skills\fusion-repair\references\corrective-work.md',
        '.agents\skills\fusion-repair\references\mcp-and-save.md',
        '.agents\skills\fusion-repair\references\document-state.md',
        '.agents\skills\fusion-repair\references\geometry.md',
        '.agents\skills\orca-slice\SKILL.md',
        '.agents\skills\orca-slice\references\startup.md',
        '.agents\skills\orca-slice\references\workflow.md',
        '.agents\skills\orca-slice\references\settings.md',
        '.agents\skills\orca-slice\references\plate-planning.md',
        '.agents\skills\orca-slice\references\layer-height.md',
        '.agents\skills\orca-slice\references\support-materials.md',
        '.agents\skills\orca-slice\scripts\start_orca.py',
        '.agents\skills\orca-slice\scripts\slicer.py',
        '.agents\skills\orca-slice\scripts\slicer_dialogs.py',
        '.agents\skills\orca-slice\scripts\slicer_windows.ps1',
        '.agents\skills\printer-library\SKILL.md',
        '.agents\skills\printer-library\references\format.md',
        '.agents\skills\printer-library\assets\printer.example.json',
        '.agents\skills\printer-library\scripts\printer_library.py',
        '.agents\skills\fdm-calibrate\SKILL.md',
        '.agents\skills\fdm-calibrate\references\practice.md',
        '.agents\skills\slice-compare\SKILL.md'
    )
    foreach ($name in $portable) {
        $source = Join-Path $TemplateDir $name
        $target = Join-Path $ProjectDir $name
        if (-not (Test-Path -LiteralPath $target)) {
            if (-not (Test-Path -LiteralPath $source)) { throw "Missing template file: $source" }
            $targetDir = Split-Path -Parent $target
            if (-not (Test-Path -LiteralPath $targetDir)) { New-Item -ItemType Directory -Path $targetDir -Force | Out-Null }
            Copy-Item -LiteralPath $source -Destination $target
            Write-Host "Created $name" -ForegroundColor Yellow
        }
    }
    $projectFile = Join-Path $ProjectDir 'Project.md'
    if (-not (Test-Path -LiteralPath $projectFile)) {
        $starter = @'
# Project: TBD

## Current state

- **Design purpose:** TBD
- **Active Fusion document:** TBD
- **Interfaces and constraints:** TBD
- **Key parameters and expressions:** TBD
- **Accepted decisions and verified geometry:** TBD
- **Open items:** TBD
- **Restart checkpoint:** No restart prepared; record saved document/job identifiers and ordered pending tasks before any usage-limit handoff or application restart.

This file holds the current design intent and decisions for this design only. Keep this section concise and see `Agentic-Fusion.md` for context size and placement rules.

## Details index

- Add links to deeper sections here only when this project needs them.
'@
        $utf8 = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($projectFile, ($starter + "`n"), $utf8)
        Write-Host 'Created Project.md' -ForegroundColor Yellow
    }
}

function Sync-ProjectResources {
    $helper = Join-Path $ProjectDir '.agents\scripts\project-resources.ps1'
    # A terminal backslash in a quoted native argument can consume its closing quote.
    $resourceDir = Join-Path $ProjectDir '.'
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $helper -Action Sync -ProjectDir $resourceDir | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Project resource registration failed; existing resources were preserved.' }
}

function Ensure-ProjectMcp {
    $file = Join-Path $ProjectDir '.mcp.json'
    try { $json = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json }
    catch { throw "Invalid .mcp.json; fix it before launching: $file" }
    if (-not $json.mcpServers) {
        $json | Add-Member -MemberType NoteProperty -Name 'mcpServers' -Value ([pscustomobject]@{}) -Force
    }
    $url = "http://127.0.0.1:$McpPort/mcp"
    $entry = $json.mcpServers.PSObject.Properties[$McpName]
    if (-not $entry -or $entry.Value.type -ne 'http' -or $entry.Value.url -ne $url) {
        $json.mcpServers | Add-Member -MemberType NoteProperty -Name $McpName -Value ([pscustomobject]@{type='http'; url=$url}) -Force
        Write-ProjectJson -File $file -Data $json
        Write-Host "Configured project Fusion MCP server: $url" -ForegroundColor Yellow
    }
}

function Ensure-CodexMcp {
    $file = Join-Path $ProjectDir '.codex\config.toml'
    $content = [System.IO.File]::ReadAllText($file)
    $url = "http://127.0.0.1:$McpPort/mcp"
    $line = 'url = "' + $url + '"'
    $pattern = '(?ms)(^\[mcp_servers\.fusion\][ \t]*\r?\n)(.*?)(?=^\[|\z)'
    $match = [regex]::Match($content, $pattern)
    if ($match.Success) {
        $section = $match.Groups[2].Value
        if ($section -match '(?m)^[ \t]*url[ \t]*=') {
            $updated = [regex]::new('(?m)^[ \t]*url[ \t]*=[^\r\n]*').Replace($section, $line, 1)
        }
        else { $updated = $line + "`n" + $section }
        $content = $content.Substring(0, $match.Groups[2].Index) + $updated + $content.Substring($match.Groups[2].Index + $match.Groups[2].Length)
    }
    else { $content = $content.TrimEnd() + "`n`n[mcp_servers.fusion]`n$line`n" }
    if ($content -ne [System.IO.File]::ReadAllText($file)) {
        [System.IO.File]::WriteAllText($file, $content, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "Configured Codex Fusion MCP server: $url" -ForegroundColor Yellow
    }
}

function Get-GlobalClaudeStatusLine {
    # Read only Claude's settings, never its account/credential files. Project settings still win.
    $profileDir = [Environment]::GetFolderPath('UserProfile')
    $globalSettingsFile = Join-Path $profileDir '.claude\settings.json'
    if (Test-Path -LiteralPath $globalSettingsFile -PathType Leaf) {
        try { return (Get-Content -LiteralPath $globalSettingsFile -Raw | ConvertFrom-Json).statusLine }
        catch { return $null }
    }
    return $null
}

function Ensure-ProjectSettings {
    $file = Join-Path $ProjectDir 'settings.json'
    try { $json = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json }
    catch { throw "Invalid settings.json; fix it before launching: $file" }
    $changed = $false
    $enabled = @($json.enabledMcpjsonServers | Where-Object { $_ })
    if ($enabled -notcontains $McpName) {
        $enabled += $McpName
        $json | Add-Member -MemberType NoteProperty -Name 'enabledMcpjsonServers' -Value $enabled -Force
        $changed = $true
    }
    if (-not $json.PSObject.Properties['autoMemoryEnabled'] -or $json.autoMemoryEnabled -ne $false) {
        $json | Add-Member -MemberType NoteProperty -Name 'autoMemoryEnabled' -Value $false -Force
        $changed = $true
    }
    if (-not $json.PSObject.Properties['statusLine'] -and -not (Get-GlobalClaudeStatusLine)) {
        $json | Add-Member -MemberType NoteProperty -Name 'statusLine' -Value ([pscustomobject]@{
            type = 'command';
            command = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File .agents\scripts\secondary-verification.ps1 -Mode statusline -Agent claude';
            refreshInterval = 15
        })
        $changed = $true
    }
    if ($changed) {
        Write-ProjectJson -File $file -Data $json
        Write-Host 'Enabled the Fusion server and disabled Claude auto-memory.' -ForegroundColor Yellow
    }
    return $file
}

function Test-ContextBudget {
    $projectFile = Join-Path $ProjectDir 'Project.md'
    $projectChars = [System.IO.File]::ReadAllText($projectFile).Length
    if ($projectChars -gt 40000) {
        Write-Warning "Project.md has about $projectChars characters; the shared guide targets 40,000. Preserve unique facts while cleaning it."
    }

    if ($env:AGENT -ne 'claude') { return $true }
    $claudeFile = Join-Path $ProjectDir 'CLAUDE.md'
    $claudeText = [System.IO.File]::ReadAllText($claudeFile)
    $importChars = $claudeText.Length
    $legacyImports = @()
    foreach ($name in @('Agentic-Fusion.md', 'Project.md')) {
        if ($claudeText -match "(?m)^\s*@$([regex]::Escape($name))\s*$") {
            $legacyImports += $name
            $importChars += [System.IO.File]::ReadAllText((Join-Path $ProjectDir $name)).Length
        }
    }
    if ($legacyImports.Count -gt 0) {
        Write-Warning "This copy's CLAUDE.md still imports $($legacyImports -join ' and ') in full. Update it to use the short shared guide and selective Project.md reading."
    }
    if ($importChars -gt 150000) {
        if ($env:SETUP_ONLY -eq '1') {
            Write-Warning "A Claude launch would be stopped: these instruction files total about $importChars characters, above the observed 150,000-character limit. The existing files were not changed."
        }
        else {
            Write-Host "Claude launch stopped: these instruction files total about $importChars characters, above the observed 150,000-character limit. The existing files were not changed." -ForegroundColor Red
        }
        return $false
    }
    return $true
}

function Start-AgenticFusion {
    $ErrorActionPreference = "Stop"

    if (-not (Test-Path -LiteralPath $ProjectDir)) {
        Write-Host "Project folder not found: $ProjectDir" -ForegroundColor Red
        return
    }
    $ProjectDir = (Resolve-Path -LiteralPath $ProjectDir).Path
    if ($env:SETUP_ONLY -ne '1') { Invoke-TemplateUpdateCheck }
    Initialize-ProjectFiles
    Ensure-ProjectMcp
    Ensure-CodexMcp
    $settingsFile = Ensure-ProjectSettings
    Sync-ProjectResources
    $contextFits = Test-ContextBudget
    if ($env:SETUP_ONLY -eq '1') {
        Write-Host "Project initialized: $ProjectDir" -ForegroundColor Green
        return
    }
    if (-not $contextFits) { return }

    if ($env:AGENT -eq 'claude') {
        # Claude account and runtime data stay in its normal user config, outside the portable folder.
        Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
    }
    $agentCommand = Confirm-AgentInstallation -Agent $env:AGENT
    if (-not $agentCommand) {
        if ($env:AGENTIC_REVIEW_TASK) { throw 'Guarded task could not start its primary runtime.' }
        return
    }
    $agentCommand = Invoke-AgentUpdateCheck -Command $agentCommand
    Set-Location -LiteralPath $ProjectDir

    # Start Fusion if it isn't running.
    if (Get-Process -Name $ProcessName -ErrorAction SilentlyContinue) {
        Write-Host "Fusion is already running." -ForegroundColor Green
    }
    else {
        $launcher = if ($FusionPath) { $FusionPath } else { Find-FusionLauncher }
        if (-not $launcher) {
            Write-Host "Couldn't find a Fusion launcher. Set `$FusionPath at the top of this file." -ForegroundColor Red
            if ($env:AGENTIC_REVIEW_TASK) { throw 'Guarded Fusion task could not start Fusion.' }
            return
        }
        Write-Host "Starting Fusion: $launcher"
        Start-Process -FilePath $launcher
    }

    # Wait for the Fusion MCP server.
    if (Test-McpPort -Port $McpPort) {
        Write-Host "Fusion MCP server is up on port $McpPort." -ForegroundColor Green
    }
    else {
        Write-Host "Waiting for Fusion MCP server on 127.0.0.1:$McpPort (up to $TimeoutSeconds s)..."
        $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
        $ready = $false
        while ((Get-Date) -lt $deadline) {
            if (Test-McpPort -Port $McpPort) { $ready = $true; break }
            Start-Sleep -Seconds 2
        }
        if ($ready) {
            Write-Host "Fusion MCP server is up." -ForegroundColor Green
        }
        else {
            Write-Warning "MCP server not detected. Open a design in Fusion and tick Preferences > General > API > 'Fusion MCP Server'. Starting $($env:AGENT) anyway."
        }
    }

    # Register actual Fusion sessions only after setup-only has returned. No AI process is watched.
    $sessionHelper = Join-Path $ProjectDir '.agents\scripts\application-session.ps1'
    $restartLauncher = if ($FusionPath) { $FusionPath } elseif ($launcher) { $launcher } else { Find-FusionLauncher }
    foreach ($fusionSession in @(Get-Process -Name $ProcessName -ErrorAction SilentlyContinue)) {
        try {
            $trackArgs = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$sessionHelper,
                '-Action','Register','-ProjectDir',(Join-Path $ProjectDir '.'),'-ProcessId',$fusionSession.Id,'-Kind','Fusion','-StartMonitor')
            if ($restartLauncher) { $trackArgs += @('-LaunchPath', $restartLauncher) }
            $registration = & powershell.exe @trackArgs | Out-String
            if ($LASTEXITCODE -ne 0) { throw 'Session registration failed.' }
            Write-Host "Fusion session $($fusionSession.Id) tracked for the 12-hour maintenance deadline."
        } catch { Write-Warning "Application tracking needs attention: $($_.Exception.Message) Use application-session before substantial work." }
    }

    if ($env:AGENTIC_REVIEW_TASK) {
        if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
            throw 'Guarded tasks require Python 3.11+. No unguarded agent was started.'
        }
        $reviewPolicy = if ($env:AGENTIC_REVIEW_POLICY) { $env:AGENTIC_REVIEW_POLICY } else { Join-Path $ProjectDir 'Review-Policy.json' }
        $reviewArgs = @('-3', (Join-Path $ProjectDir '.agents\scripts\review_guard.py'), 'run',
                       '--agent', $env:AGENT, '--workspace', $ProjectDir,
                       '--requirements', $env:AGENTIC_REVIEW_TASK, '--policy', $reviewPolicy)
        if ($env:AGENTIC_REVIEW_STATE) { $reviewArgs += @('--state-dir', $env:AGENTIC_REVIEW_STATE) }
        if ($env:AGENTIC_REVIEW_SCOPE) { $reviewArgs += @('--task-scope', $env:AGENTIC_REVIEW_SCOPE) }
        if ($env:AGENTIC_REVIEW_BUDGET_PERCENT) { $reviewArgs += @('--budget-percent', $env:AGENTIC_REVIEW_BUDGET_PERCENT) }
        Write-Host 'Starting the secondary agent verification supervisor. Candidate output is withheld until review clears.' -ForegroundColor Cyan
        & py @reviewArgs
        exit $LASTEXITCODE
    }
    elseif ($env:AGENT -eq 'codex') {
        Write-Host "Starting Codex in $ProjectDir" -ForegroundColor Cyan
        & $agentCommand
    }
    else {
        Write-Host "Starting Claude Code in $ProjectDir" -ForegroundColor Cyan
        & $agentCommand --settings $settingsFile --plugin-dir (Join-Path $ProjectDir '.agents')
    }
}

try { Start-AgenticFusion }
catch {
    Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
    if ($env:AGENTIC_REVIEW_TASK -and $env:SETUP_ONLY -ne '1') { exit 2 }
}
