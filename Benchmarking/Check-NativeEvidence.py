"""Verify the preserved approved native execution against the exact current code."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--binding-sha256',required=True)
    parser.add_argument('--recovery',type=Path)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];directory=args.run.resolve()
    binding_path=directory/'source-binding.json'
    assert hashlib.sha256(binding_path.read_bytes()).hexdigest()==args.binding_sha256
    binding=json.loads(binding_path.read_text(encoding='utf-8'))
    for rel,digest in binding['implementation_sha256'].items():
        assert hashlib.sha256((root/rel).read_bytes()).hexdigest()==digest,rel
    for rel,digest in binding['evidence_sha256'].items():
        assert hashlib.sha256((directory/rel).read_bytes()).hexdigest()==digest,rel
    actual=json.loads((directory/'verification.json').read_text(encoding='utf-8'))
    assert actual['save_reopen_verified'] and actual['preexisting_documents_unchanged']
    observation=actual['observation'];document=observation['document']
    assert document['version']==2 and document['lineage'].startswith('urn:') and not document['modified']
    assert observation['ownership_reloads']==1 and not observation['ownership_event_errors']
    for name in ('documentSaved','documentClosing'):
        assert any(e['event']==name and e['matched'] and e.get('lineage')==document['lineage'] for e in observation['ownership_events'])
    assert actual['cleanup']['closed_owned_document'] and actual['cleanup']['previous_restored']
    assert not actual['tracker_cleanup']['running'] and not actual['tracker_cleanup']['status']['detach_failed']
    assert actual['tracker_cleanup']['status']['delivered']['documentSaved']==2
    assert actual['tracker_cleanup']['status']['delivered']['documentClosing']==2
    archive=Path(actual['cleanup']['archive'])
    assert archive.is_file() and archive.stat().st_size>0
    decompressed=subprocess.run(['tar.exe','-xOf',str(archive)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
        timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert decompressed.returncode==0,decompressed.stderr.decode(errors='replace')
    result=dict(scope=__doc__,actual_execution=str(directory),binding_sha256=args.binding_sha256,
        current_implementation_matches=True,native_save_reopen_verified=True,archive_decompressed=True,
        existing_documents_preserved=True,paid_model_run=False)
    if args.recovery:
        recovery=json.loads((args.recovery/'resolution.json').read_text(encoding='utf-8'))
        assert recovery['resolved']
        assert hashlib.sha256((root/'Benchmarking/Resolve-BenchmarkRecovery.py').read_bytes()).hexdigest()==recovery['source_sha256']
        original=(args.recovery/'original-checkpoint.json').read_bytes()
        assert hashlib.sha256(original).hexdigest()==recovery['original_sha256']
        path=Path(recovery['original_path'])
        assert not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=recovery['original_sha256']
        assert all(d['complete'] and not d['modified'] and d['version'] for d in recovery['native_documents'])
        assert recovery['native_state']['record_exists'] and not recovery['native_state']['original_valid']
        assert not recovery['native_state']['saved_identity_uncertain'] and not recovery['native_state']['retained_drawings']
        result['prior_idle_recovery_resolved_without_document_changes']=True
    (root/'.completion-guard/native-save-evidence.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
