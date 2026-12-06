"""Installed slicer compatibility check using disposable local mesh fixtures.

No Fusion, paid model, GUI opening, printer connection or print execution.
Each detected accessible installation is an explicit compatibility test case;
this does not select a slicer for a user's benchmark job.
"""
import argparse
import json
from pathlib import Path
import struct
import uuid

from benchmark_slicing import SliceBenchmark,accessible_slicers
from toolpath_inspection import sha256

ROOT=Path(__file__).resolve().parents[1]


def cube(path):
    points=[(0,0,0),(10,0,0),(10,10,0),(0,10,0),(0,0,1.2),(10,0,1.2),(10,10,1.2),(0,10,1.2)]
    triangles=[(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),
               (1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]
    with path.open('wb') as stream:
        stream.write(b'Offline native slicer compatibility fixture'.ljust(80,b' '));stream.write(struct.pack('<I',12))
        for triangle in triangles:
            vertices=[points[index] for index in triangle]
            stream.write(struct.pack('<12fH',0,0,0,*[coordinate for point in vertices for coordinate in point],0))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--slicer-id');args=parser.parse_args()
    output=ROOT/'.completion-guard/native-slicing'/uuid.uuid4().hex;output.mkdir(parents=True)
    cases=[]
    for app in accessible_slicers()['applications']:
        if args.slicer_id and app['id']!=args.slicer_id:continue
        root=output/app['id'];root.mkdir();mesh=root/'fixture.stl';cube(mesh)
        case={'slicer':app,'scope':__doc__,'artifacts':str(root),'passed':False}
        try:
            service=SliceBenchmark({'slicer_id':app['id'],'executable':app['executable'],'profile_mode':'configured'},root/'slicing')
            service.prepare({'path':str(mesh),'sha256':sha256(mesh),'units':'mm'},
                {'bodies':[{'minimum_mm':[0,0,0],'maximum_mm':[10,10,1.2],'volume_mm3':120}]})
            result=service.slice()
            case['checks']=result['inspection']['checks'];case['passed']=all(value is True for value in case['checks'].values())
            case['native_processes']=service.invocations
        except Exception as error:
            case['error']=str(error)
        cases.append(case)
        (output/'results.json').write_text(json.dumps(cases,indent=2)+'\n')
        print(json.dumps({'slicer':app['name'],'passed':case['passed'],'error':case.get('error'),'artifacts':str(root)}),flush=True)
    result={'scope':__doc__,'cases':cases,'execution':str(output)}
    (ROOT/'.completion-guard/native-slicing.json').write_text(json.dumps(result,indent=2)+'\n')
    return 0 if cases and all(case['passed'] for case in cases) else 1


if __name__=='__main__':raise SystemExit(main())
