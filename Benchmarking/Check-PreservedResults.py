"""Read/hash historical benchmark evidence without changing Fusion or reports."""
import hashlib
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]
results=[]
for directory in (root/'Benchmarking/Results').iterdir():
    if not (directory/'report.json').is_file():continue
    report=json.loads((directory/'report.json').read_text(encoding='utf-8-sig'))
    for name,digest in report.get('artifacts',{}).items():
        path=(directory/name).resolve()
        assert path.is_relative_to(directory.resolve()) and hashlib.sha256(path.read_bytes()).hexdigest()==digest,path
    assert hashlib.sha256((directory/'report.md').read_bytes()).hexdigest()==report['report_markdown_sha256']
    results.append({'run':directory.name,'artifact_count':len(report.get('artifacts',{})),'unchanged':True})
result={'scope':__doc__,'runs':results}
(root/'.completion-guard/preserved-results.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
