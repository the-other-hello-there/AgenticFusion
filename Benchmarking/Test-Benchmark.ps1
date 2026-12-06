param([string]$Report = '.completion-guard/benchmark-ui.json')
$ErrorActionPreference = 'Stop'
$runner = Join-Path $PSScriptRoot 'Benchmark.ps1'
$reportPath = [IO.Path]::GetFullPath((Join-Path (Split-Path -Parent $PSScriptRoot) $Report))
. (Join-Path $PSScriptRoot 'Benchmark-Process.ps1')
$launchChecks = @()
foreach ($candidate in @(Get-Command py.exe,python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -Unique)) {
    $python = Resolve-BenchmarkPython -Candidates @($candidate)
    $expected=@('path with spaces','quote"inside','trailing space\','',"unicode-$([char]0x03bb)",'literal$()&|<>%^',"line`nbreak",'slashes\\"quote')
    $info=New-BenchmarkProcessInfo -Python $python -Arguments (@('-c','import json,sys;print(json.dumps(sys.argv[1:]))')+$expected) -WorkingDirectory $PSScriptRoot
    $child=New-Object Diagnostics.Process;$child.StartInfo=$info
    [void]$child.Start();$actual=$child.StandardOutput.ReadToEnd();$errorText=$child.StandardError.ReadToEnd();$child.WaitForExit()
    if($child.ExitCode -ne 0){throw "Real Python child failed: $errorText"}
    $received=$actual|ConvertFrom-Json
    if(($received|ConvertTo-Json -Compress) -cne ($expected|ConvertTo-Json -Compress)){throw "Windows argv mismatch: $actual"}
    if($info.Arguments -match '(^|\s)"?-3'){throw 'Launcher-only selector leaked to the interpreter.'}
    $launchChecks+=@{candidate=$candidate;resolved=$python.Executable;version=$python.Version;argv=$received}
    $child.Dispose()
}
if(-not $launchChecks.Count){throw 'No actual Python discovery path was checked.'}
$invalidRejected=$false
try {Resolve-BenchmarkPython -Candidates @('C:\nonexistent-benchmark-python.exe')|Out-Null}catch{$invalidRejected=$true}
if(-not $invalidRejected){throw 'Missing Python was accepted.'}
$fixtureRoot=Join-Path (Split-Path -Parent $PSScriptRoot) ('.completion-guard/discovery-fixtures/'+[guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($fixtureRoot)|Out-Null
$fixturePath=Join-Path $fixtureRoot 'probe fixture.exe'
$typeName='ProbeFixture'+[guid]::NewGuid().ToString('N')
$probeSource=@"
using System;
public class $typeName {
    public static void Main(string[] args) {
        string mode=Environment.GetEnvironmentVariable("AF_PROBE_FIXTURE_MODE");
        if(mode=="hang") {System.Threading.Thread.Sleep(30000);return;}
        if(mode=="malformed") {Console.WriteLine("invalid-json");return;}
        Console.WriteLine(Environment.GetEnvironmentVariable("AF_PROBE_FIXTURE_IDENTITY"));
    }
}
"@
Add-Type -TypeDefinition $probeSource -OutputAssembly $fixturePath -OutputType ConsoleApplication
$oldMode=$env:AF_PROBE_FIXTURE_MODE;$oldIdentity=$env:AF_PROBE_FIXTURE_IDENTITY
try {
    $env:AF_PROBE_FIXTURE_IDENTITY=ConvertTo-Json -InputObject @($python.Executable,@(3,10,99)) -Compress
    $env:AF_PROBE_FIXTURE_MODE='old'
    $oldRejected=$false
    try {Resolve-BenchmarkPython -Candidates @($fixturePath)|Out-Null}catch{$oldRejected=$_.Exception.Message -match 'older than 3.11'}
    if(-not $oldRejected){throw 'Unsupported Python version was accepted or misdiagnosed.'}
    $recovered=Resolve-BenchmarkPython -Candidates @($fixturePath,$python.Executable)
    if($recovered.Executable -ne $python.Executable){throw 'Discovery did not recover using the valid interpreter.'}
    $env:AF_PROBE_FIXTURE_MODE='malformed'
    $malformedRejected=$false
    try {Resolve-BenchmarkPython -Candidates @($fixturePath)|Out-Null}catch{$malformedRejected=$true}
    if(-not $malformedRejected){throw 'Malformed interpreter identity was accepted.'}
    $env:AF_PROBE_FIXTURE_MODE='hang'
    $timeoutRejected=$false
    $watch=[Diagnostics.Stopwatch]::StartNew()
    try {Resolve-BenchmarkPython -Candidates @($fixturePath) -ProbeTimeoutMilliseconds 200|Out-Null}catch{$timeoutRejected=$_.Exception.Message -match 'timed out'}
    if(-not $timeoutRejected -or $watch.Elapsed.TotalSeconds -gt 5){throw 'Interpreter discovery was not bounded.'}
} finally {$env:AF_PROBE_FIXTURE_MODE=$oldMode;$env:AF_PROBE_FIXTURE_IDENTITY=$oldIdentity}
$result = & powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File $runner -UiSmokeTest 2>&1 | Out-String
if ($LASTEXITCODE -ne 0) { throw $result }
if ($result -notmatch 'Autonomous UI initialized') { throw 'UI initialization was not confirmed.' }
[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($reportPath)) | Out-Null
@{schema=1;passed=$true;output=$result;python_launches=$launchChecks;scope='Actual WinForms Start spawns a fixture child; both Python discovery paths roundtrip Windows argv without display, agents or CAD mutation'} | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $reportPath -Encoding UTF8
Write-Output $result
