"""Model metadata/selection verification; no inference, credentials or GUI."""
import json
import os
from pathlib import Path
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]


def main():
    directory = ROOT / '.completion-guard/model-fixtures' / uuid.uuid4().hex
    directory.mkdir(parents=True)
    valid = directory / 'valid'; valid.mkdir()
    (valid / 'models_cache.json').write_text(json.dumps({'models':[
        {'slug':'available-model','visibility':'list'}, {'slug':'hidden-model','visibility':'hide'},
        {'slug':'available-model','visibility':'list'}, {'slug':'bad\nmodel','visibility':'list'},
        {'slug':'other-model','visibility':'list'}, {'slug':'unlisted-model'}]}))
    corrupt = directory / 'corrupt'; corrupt.mkdir(); (corrupt / 'models_cache.json').write_text('{bad')
    code = '''$ErrorActionPreference='Stop'
. (Join-Path $env:AF_CATALOG_ROOT 'Benchmarking/Model-Catalog.ps1')
$fixture=$env:AF_CATALOG_FIXTURE
$valid=@(Get-BenchmarkModels -Agent codex -CodexHome (Join-Path $fixture 'valid'))
if(($valid -join ',') -cne 'default,available-model,other-model'){throw 'Invalid/hidden/duplicate model entries reached the picker.'}
foreach($kind in @('missing','corrupt')){
    $items=@(Get-BenchmarkModels -Agent codex -CodexHome (Join-Path $fixture $kind))
    if(($items -join ',') -ne 'default'){throw 'Missing/corrupt native metadata lost default.'}
}
$claude=@(Get-BenchmarkModels -Agent claude)
if(($claude -join ',') -ne 'default,opus,sonnet,haiku'){throw 'Claude CLI alias catalog is incorrect.'}
$native=@(Get-BenchmarkModels -Agent codex)
if($native.Count -lt 1 -or $native[0] -ne 'default'){throw 'Native catalog has no default.'}
@{fixture_checks=4;native_codex=$native;claude_cli_aliases=$claude}|ConvertTo-Json -Depth 4
'''
    result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],
        env=dict(os.environ,AF_CATALOG_ROOT=str(ROOT),AF_CATALOG_FIXTURE=str(directory)),
        capture_output=True,text=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    (directory/'stdout.txt').write_text(result.stdout);(directory/'stderr.txt').write_text(result.stderr)
    if result.returncode:
        raise RuntimeError(result.stderr)
    evidence=dict(json.loads(result.stdout),scope=__doc__,fixtures=str(directory))
    (ROOT/'.completion-guard/model-catalog.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps(evidence,indent=2))


if __name__=='__main__':
    main()
