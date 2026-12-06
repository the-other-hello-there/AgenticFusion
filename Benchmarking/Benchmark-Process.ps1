# Native Python discovery and the Windows process boundary shared by the UI and its checks.
function Resolve-BenchmarkPython {
    param([object[]]$Candidates, [int]$ProbeTimeoutMilliseconds = 15000)
    if (-not $PSBoundParameters.ContainsKey('Candidates')) {
        $Candidates = @(Get-Command py.exe,python.exe -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty Source -Unique)
    }
    $failures = New-Object Collections.Generic.List[string]
    foreach ($candidate in $Candidates) {
        $child=$null
        try {
            $prefix = @('-B')
            if ([IO.Path]::GetFileName($candidate) -ieq 'py.exe') { $prefix = @('-3','-B') }
            $probeInfo=New-BenchmarkProcessInfo -Python ([pscustomobject]@{Executable=$candidate;Prefix=$prefix}) -Arguments @('-c','import json,sys;print(json.dumps([sys.executable,list(sys.version_info[:3])]))') -WorkingDirectory $PSScriptRoot
            $child=New-Object Diagnostics.Process;$child.StartInfo=$probeInfo
            [void]$child.Start()
            $stdout=$child.StandardOutput.ReadToEndAsync();$stderr=$child.StandardError.ReadToEndAsync()
            if(-not $child.WaitForExit($ProbeTimeoutMilliseconds)) {
                $child.Kill();[void]$child.WaitForExit(2000)
                throw 'Interpreter probe timed out.'
            }
            if ($child.ExitCode -ne 0) { throw 'Interpreter probe failed.' }
            $identity = $stdout.GetAwaiter().GetResult() | ConvertFrom-Json
            if ($identity.Count -ne 2 -or -not [IO.File]::Exists([string]$identity[0])) { throw 'Interpreter path was not verified.' }
            $version = [version]($identity[1] -join '.')
            if ($version -lt [version]'3.11') { throw "Python $version is older than 3.11." }
            # Resolve py.exe once. Never forward launcher-only switches to python.exe.
            return [pscustomobject]@{ Executable=[string]$identity[0]; Prefix=@('-B'); Version=$version.ToString() }
        } catch { $failures.Add("${candidate}: $($_.Exception.Message)") }
        finally {if($child){$child.Dispose()}}
    }
    throw ('Python 3.11+ is required. ' + ($failures -join ' '))
}

function Native-Argument([string]$value) {
    if ($value.Length -gt 0 -and $value -notmatch '[\s"]') { return $value }
    return '"'+[regex]::Replace([regex]::Replace($value,'(\\*)"','$1$1\"'),'(\\+)$','$1$1')+'"'
}

function New-BenchmarkProcessInfo {
    param($Python, [string[]]$Arguments, [string]$WorkingDirectory)
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $Python.Executable
    $info.Arguments = (@($Python.Prefix)+@($Arguments) | ForEach-Object { Native-Argument $_ }) -join ' '
    $info.WorkingDirectory = $WorkingDirectory
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    return $info
}
