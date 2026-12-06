"""Controller-owned Fusion observations. Executed only against the local MCP.

No copied solids, guessed ownership by document name, or model-authored PASS flags.
Native handles and event-witnessed saved identity bind setup/cleanup to this run.
"""
import json
import inspect
from drawing_probe import observe_drawing

# All points are strictly away from nominal faces/edges; measured containment
# distinguishes the requested L layout from a same-volume wall at the wrong end.
REFERENCE_POINTS_MM = [(10,5,2),(55,25,2),(35,15,2),(2,5,10),(2,25,27),
                       (10,15,10),(58,15,10),(20,15,1),(20,15,3),
                       (45,15,1),(45,15,3),(2,15,31)]


def script(action, run_id, marker, archive=None):
    arguments = repr(json.dumps(dict(action=action, run_id=run_id, marker=marker, archive=archive)))
    return '''import json
DRAWING_OBSERVER
def run(_context=None):
    import adsk.core, adsk.fusion, math, os, sys, types
    args = json.loads(ARGUMENTS)
    app = adsk.core.Application.get()
    if args['action']=='identity':
        print(args['marker']+json.dumps({'process_id':os.getpid(),'version':app.version}))
        return
    state = sys.modules.setdefault('_agentic_fusion_benchmark_state', types.ModuleType('_agentic_fusion_benchmark_state'))
    if not hasattr(state, 'documents'):
        state.documents = {}
    owned = state.documents
    def valid(entity):
        try:
            return entity is not None and bool(entity.isValid)
        except Exception:
            return False
    def remember_saved(record, document):
        if not valid(document):
            return
        record['saved_identity_uncertain'] = True
        data_file = document.dataFile
        if data_file and data_file.id:
            record['saved_file'] = data_file
            record['saved_lineage'] = data_file.id
        else:
            record['saved_file'] = None
            record['saved_lineage'] = None
        record['saved_identity_uncertain'] = False
    if args['action'] == 'create':
        if args['run_id'] in owned:
            raise RuntimeError('This run already owns a document; refusing a second setup.')
        tracker = getattr(state, 'trackers', {}).get(args['run_id'], {})
        if not tracker.get('running') or not tracker.get('save_guard') or tracker.get('pulses', 0) < 1 or tracker.get('errors'):
            raise RuntimeError('Persistent native ownership tracker has no witnessed heartbeat; no document was created.')
        previous = app.activeDocument
        document = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
        owned[args['run_id']] = {'document':document, 'previous':previous, 'generation':0, 'no_native_save':True}
    record = owned.get(args['run_id'])
    if not record:
        raise RuntimeError('Owned benchmark document reference is unavailable; no document was guessed.')
    if not valid(record['document']):
        if record.get('no_native_save') or record.get('folder_policy'):
            raise RuntimeError('The benchmark document was closed or replaced contrary to the leave-open policy; no document was guessed or reopened.')
        # Saved/closing callbacks witnessed the identity while the original
        # native handle still existed. Never adopt from a name or agent answer.
        if record.get('saved_identity_uncertain'):
            raise RuntimeError('Owned saved identity could not be witnessed before the native handle expired; no document was guessed.')
        lineage = record.get('saved_lineage')
        try:
            # A pending local save can receive its final cloud ID after close.
            saved_file = record.get('saved_file')
            if saved_file and saved_file.id:
                lineage = saved_file.id
        except Exception:
            pass  # The last independently witnessed ID remains the only fallback.
        candidates = []
        for candidate in app.documents:
            if not valid(candidate):
                continue
            data_file = candidate.dataFile
            if lineage and data_file and data_file.id == lineage:
                candidates.append(candidate)
        if len(candidates) != 1:
            raise RuntimeError('Owned benchmark document reference is unavailable; expected one open document with a controller-witnessed saved identity, found '+str(len(candidates))+'. No document was guessed.')
        record['document'] = candidates[0]
        record['generation'] = record.get('generation', 0)+1
    document = record['document']
    remember_saved(record, document)
    if args['action'] == 'drawing_baseline':
        record['documents_before_drawing'] = list(app.documents)
        record['drawing_documents'] = []
    if app.activeDocument != document and not args['action'].startswith('drawing_'):
        if args['action'] in ('snapshot','baseline'):
            raise RuntimeError('Owned benchmark document is not active; read-only observation did not switch documents.')
        if args['action'] not in ('cleanup','mesh_export'):
            document.activate()
    design = adsk.fusion.Design.cast(document.products.itemByProductType('DesignProductType'))
    if not design:
        raise RuntimeError('Owned document has no Fusion Design product.')
    def cylinder_faces(body):
        found = []
        for face in body.faces:
            if face.geometry.surfaceType == adsk.core.SurfaceTypes.CylinderSurfaceType:
                shape = face.geometry
                axis = shape.axis
                if abs(abs(axis.z)-1) < 1e-6:
                    found.append({'x_mm':round(shape.origin.x*10,6), 'y_mm':round(shape.origin.y*10,6),
                                  'diameter_mm':round(shape.radius*20,6)})
        return found
    features, unhealthy, feature_handles = [], [], []
    for component in design.allComponents:
        for feature in component.features:
            try:
                item={'name':feature.name,'type':feature.objectType,'health':int(feature.healthState)}
                features.append(item)
                feature_handles.append(feature)
                if item['health'] != 0 and not feature.isSuppressed:
                    unhealthy.append(item)
            except Exception as error:
                unhealthy.append({'name':'unreadable feature','error':str(error)})
    if args['action'] in ('baseline','select_hole'):
        record['baseline_features'] = feature_handles
        record['baseline_generation'] = record.get('generation', 0)
        tokens = []
        for feature in feature_handles:
            try:
                tokens.append(feature.entityToken)
            except Exception:
                tokens.append(None)
        record['baseline_feature_tokens'] = tokens
    def baseline_features_retained():
        old = record.get('baseline_features', [])
        if all(valid(feature) and feature in feature_handles for feature in old):
            return True
        if record.get('baseline_generation', 0) == record.get('generation', 0):
            return False
        tokens = record.get('baseline_feature_tokens', [])
        if len(tokens) != len(old) or any(not token for token in tokens):
            return None
        try:
            for token in tokens:
                matches = list(design.findEntityByToken(token))
                if len(matches) != 1 or not valid(matches[0]) or matches[0] not in feature_handles:
                    return False
            return True
        except Exception:
            return None
    if args['action'] == 'select_hole':
        selected = None
        for component in design.allComponents:
            for feature in component.features:
                try:
                    holes=[]
                    for face in feature.faces:
                        if (face.geometry.surfaceType == adsk.core.SurfaceTypes.CylinderSurfaceType
                            and abs(face.geometry.radius*20-4.5) < .001 and abs(abs(face.geometry.axis.z)-1)<1e-6):
                            holes.append([round(face.geometry.origin.x*10,6),round(face.geometry.origin.y*10,6)])
                    if holes:
                        app.userInterface.activeSelections.clear()
                        if not app.userInterface.activeSelections.add(feature):
                            continue
                        operation=None
                        if 'HoleFeature' in feature.objectType:
                            operation='cut'
                        elif getattr(feature,'operation',None)==adsk.fusion.FeatureOperations.CutFeatureOperation:
                            operation='cut'
                        selected = {'name':feature.name,'type':feature.objectType,'component':component.name,
                                    'hole_diameter_mm':4.5,'hole_positions_mm':sorted([list(p) for p in set(tuple(p) for p in holes)]),
                                    'operation':operation}
                        break
                except Exception:
                    continue
            if selected:
                break
        if not selected:
            raise RuntimeError('No actual mounting-hole feature could be selected.')
    bodies, sketches = [], []
    for component in design.allComponents:
        for body in component.bRepBodies:
            if not body.isSolid:
                continue
            box = body.boundingBox
            samples=[]
            for point in REFERENCE_POINTS:
                try:
                    containment=body.pointContainment(adsk.core.Point3D.create(*[v/10 for v in point]))
                    inside=(True if containment==adsk.fusion.PointContainment.PointInsidePointContainment else
                            False if containment==adsk.fusion.PointContainment.PointOutsidePointContainment else None)
                except Exception:
                    inside=None
                samples.append({'point_mm':point,'inside':inside})
            bodies.append({'name':body.name,'component':component.name,'volume_mm3':round(body.volume*1000,6),
                           'minimum_mm':[round(v*10,6) for v in (box.minPoint.x,box.minPoint.y,box.minPoint.z)],
                           'maximum_mm':[round(v*10,6) for v in (box.maxPoint.x,box.maxPoint.y,box.maxPoint.z)],
                           'cylinders':cylinder_faces(body),'reference_points':samples})
        for sketch in component.sketches:
            sketches.append({'name':sketch.name,'constrained':bool(sketch.isFullyConstrained)})
    parameters=[]
    for parameter in design.userParameters:
        parameters.append({'name':parameter.name,'expression':parameter.expression,
                           'unit':parameter.unit,'value':round(parameter.value,8)})
    model_parameters = [{'name':p.name,'expression':p.expression} for p in design.allParameters
                        if p.objectType == adsk.fusion.ModelParameter.classType()]
    data_file = document.dataFile
    document_info={'name':document.name,'modified':bool(document.isModified),
                   'is_saved':bool(data_file), 'open':valid(document),
                   'lineage':data_file.id if data_file else None,
                   'version':data_file.versionNumber if data_file else None}
    if record.get('folder_policy'):
        document_info['folder_id']=data_file.parentFolder.id if data_file else None
        document_info['benchmark_folder_id']=record['save_folder_id']
    result={'document':document_info,'body_count':len(bodies),'bodies':bodies,
            'component_count':design.allComponents.count,'units':design.unitsManager.defaultLengthUnits,
            'root_component':design.rootComponent.name,
            'parameters':parameters,'model_parameters':model_parameters,'features':features,'unhealthy':unhealthy,'sketches':sketches,
            'baseline_references_retained':baseline_features_retained(),
            'ownership_reloads':record.get('generation', 0),
            'ownership_event_errors':record.get('ownership_event_errors', []),
            'ownership_events':record.get('ownership_events', [])}
    result['native_policy_violation']=record.get('native_policy_violation')
    result['blocked_native_saves']=record.get('blocked_native_saves', 0)
    if args['action']=='mesh_export':
        import hashlib
        if len(bodies)!=1:
            raise RuntimeError('Slicing export requires exactly one controller-owned solid body.')
        mesh_path=os.path.splitext(args['archive'])[0]+'.stl'
        if os.path.exists(mesh_path):
            raise RuntimeError('Refusing to reuse or overwrite an earlier mesh export.')
        solid=next(body for component in design.allComponents for body in component.bRepBodies if body.isSolid)
        options=design.exportManager.createSTLExportOptions(solid,mesh_path)
        options.sendToPrintUtility=False
        options.isBinaryFormat=True
        options.unitType=adsk.fusion.DistanceUnits.MillimeterDistanceUnits
        options.meshRefinement=adsk.fusion.MeshRefinementSettings.MeshRefinementHigh
        if not design.exportManager.execute(options) or not os.path.isfile(mesh_path) or os.path.getsize(mesh_path)<=84:
            raise RuntimeError('Current owned-model STL export failed.')
        with open(mesh_path,'rb') as stream:mesh_digest=hashlib.sha256(stream.read()).hexdigest()
        result['mesh_export']={'path':mesh_path,'sha256':mesh_digest,'units':'mm','document':document_info}
    if args['action']=='drawing_capability':
        try:
            import adsk.drawing as drawing_api
            method=drawing_api.DrawingManager.createDrawingInput
            requires_file='DataFile' in str(getattr(method,'__annotations__',{})) or 'DataFile' in (method.__doc__ or '')
            saved_allowed=bool(record.get('folder_policy') and document.dataFile and document.dataFile.parentFolder.id==record.get('save_folder_id'))
            result['drawing_capability']={'unsaved_supported':False if requires_file else None,
                'native_creation_available':hasattr(drawing_api.DrawingManager,'createDrawing'),
                'saved_benchmark_supported':saved_allowed,
                'source_requires_datafile':requires_file,
                'source_signature':str(getattr(method,'__annotations__',{})),
                'reason':'Native drawing creation needs a saved benchmark source in For Benchmarking.' if requires_file else 'Native drawing capability requires independent verification.'}
        except Exception as error:
            result['drawing_capability']={'unsaved_supported':False,'reason':'Unsaved native drawing API is unavailable: '+str(error)}
    if args['action']=='select_hole':
        result['selected_feature']=selected
    if args['action'].startswith('drawing_'):
        try:
            result['drawing'] = observe_drawing(app,record)
        except ImportError as error:
            result['drawing'] = {'exists':None, 'unknown_fields':['Native drawing API unavailable: '+str(error)]}
        except Exception as error:
            result['drawing'] = {'exists':None, 'unknown_fields':['Native drawing readback failed: '+str(error)]}
        if args['action']=='drawing_export' and result['drawing'].get('exists'):
            try:
                drawing_document=record['drawing_documents'][0]
                pdf=os.path.join(os.path.dirname(args['archive']),'drawing.pdf')
                manager=drawing_document.drawing.exportManager
                options=manager.createPDFExportOptions(pdf)
                options.openPDF=False
                exported=manager.execute(options)
                with open(pdf,'rb') as stream:
                    valid=stream.read(5)==b'%PDF-'
                result['drawing']['pdf_verified']=bool(exported and valid and os.path.getsize(pdf)>5)
                result['drawing']['pdf_path']=pdf
            except Exception as error:
                result['drawing']['pdf_verified']=None
                result['drawing']['unknown_fields'].append('Independent PDF export: '+str(error))
    if args['action']=='cleanup':
        # Handoff intentionally leaves every owned native document open. Export
        # failures must never cause a save, close, activation or guessed adoption.
        archive=args['archive']
        archive_error=None
        try:
            if not archive:raise RuntimeError('No local archive path was designated.')
            os.makedirs(os.path.dirname(archive),exist_ok=True)
            options=design.exportManager.createFusionArchiveExportOptions(archive)
            exported=design.exportManager.execute(options)
            if not exported or not os.path.isfile(archive) or os.path.getsize(archive)==0:
                raise RuntimeError('Editable local archive export was not verified.')
        except Exception as error:
            archive_error=str(error)
        drawing_cleanup=[]
        for drawing_document in record.get('drawing_documents',[]):
            if not valid(drawing_document):
                raise RuntimeError('A benchmark drawing was closed before leave-open handoff.')
            drawing_file=drawing_document.dataFile
            drawing_cleanup.append({'name':drawing_document.name,'status':'left_open','saved_in_fusion':bool(drawing_file)})
        result['cleanup']={'status':'left_open','model_left_open':valid(document),'saved_in_fusion':bool(document.dataFile),
            'archive':archive if not archive_error else None,'archive_error':archive_error,'drawings':drawing_cleanup,'previous_restored':False}
        if record.get('folder_policy'):
            documents=[document]+record.get('drawing_documents',[])
            if any(doc.dataFile and doc.dataFile.parentFolder.id!=record['save_folder_id'] for doc in documents):
                result['cleanup']['policy_violation']='A native benchmark document is outside For Benchmarking.'
            result['cleanup']['benchmark_folder_id']=record['save_folder_id']
        elif result['cleanup']['saved_in_fusion'] or any(d['saved_in_fusion'] for d in drawing_cleanup):
            result['cleanup']['policy_violation']='A native benchmark document was saved contrary to the no-save policy.'
        # Finished synchronous work is handed to the user, not quarantined as
        # an in-flight operation. Its live documents remain in Fusion untouched.
        del owned[args['run_id']]
    print(args['marker']+json.dumps(result))
'''.replace('DRAWING_OBSERVER', inspect.getsource(observe_drawing)).replace('REFERENCE_POINTS',repr(REFERENCE_POINTS_MM)).replace('ARGUMENTS', arguments)
