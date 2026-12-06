"""Native drawing readback, injected into Fusion alongside the model observer.

Only new documents that directly reference this run's actual model are adopted.
Missing preview APIs remain unknown; model answers never supply native facts.
"""


def observe_drawing(app, record):
    import adsk.drawing as drawing_api

    result = dict(exists=False, references_model=None, references_current_version=None, saved=None, units=None,
                  projection=None, views=None, dimension_count=None, unknown_fields=[])
    model = record['document']
    baseline = record.get('documents_before_drawing', [])
    tracked = record.get('drawing_documents', [])
    candidates = []
    for document in app.documents:
        if document == model or document in baseline:
            continue
        drawing_document = drawing_api.DrawingDocument.cast(document)
        if not drawing_document:
            continue
        # Keep all newly observed drawing references for recovery. Claim ownership only
        # when a native reference points to this exact model; never use a title alone.
        matches = any(reference.referencedDocument == model or (
            model.dataFile and reference.dataFile and reference.dataFile.id == model.dataFile.id)
            for reference in drawing_document.documentReferences)
        if matches:
            candidates.append(drawing_document)
            if drawing_document not in tracked:
                tracked.append(drawing_document)
    record['drawing_documents'] = tracked
    if len(candidates) != 1:
        result['unknown_fields'].append('Expected exactly one new drawing referencing the owned model; found '+str(len(candidates)))
        return result
    document = candidates[0]
    drawing = document.drawing
    data_file = document.dataFile
    result.update(exists=True, references_model=True, name=document.name,
                  lineage=data_file.id if data_file else None,
                  version=data_file.versionNumber if data_file else None,
                  modified=bool(document.isModified),
                  is_saved=bool(data_file), open=bool(document.isValid),
                  saved=bool(data_file and data_file.versionNumber and not document.isModified))
    if record.get('folder_policy'):
        result['folder_id']=data_file.parentFolder.id if data_file else None
        result['benchmark_folder_id']=record['save_folder_id']

    def read(field, operation):
        try:
            result[field] = operation()
        except Exception as error:
            result['unknown_fields'].append(field+': '+str(error))

    def enum_name(enum_type, value):
        return next((name for name in dir(enum_type) if not name.startswith('_') and getattr(enum_type,name) == value), None)

    def current_reference():
        if not model.dataFile:
            references=[reference for reference in document.documentReferences if reference.referencedDocument==model]
            return bool(references and document.isUpToDate and all(not reference.isOutOfDate for reference in references))
        references=[reference for reference in document.documentReferences if reference.referencedDocument==model or
                    (reference.dataFile and reference.dataFile.id==model.dataFile.id)]
        return bool(references and document.isUpToDate and all(reference.version==model.dataFile.versionNumber and
                    not reference.isOutOfDate for reference in references))
    read('references_current_version',current_reference)

    read('units', lambda: enum_name(drawing_api.DrawingUnitTypes, drawing.documentSettings.units))
    read('projection', lambda: enum_name(drawing_api.ProjectionAngleTypes, drawing.documentSettings.projectionAngle))
    sheet = None
    try:
        sheet = drawing.activeSheet
        result['sheet_name'] = sheet.name
    except Exception as error:
        result['unknown_fields'].append('active_sheet: '+str(error))
    if sheet:
        def views():
            output = []
            for view in sheet.views:
                item = dict(type=enum_name(drawing_api.ViewTypes,view.type), orientation=None, scale=None)
                if item['type'] == 'BaseViewType':
                    item['orientation'] = enum_name(drawing_api.ViewOrientationTypes,view.orientation)
                    item['scale'] = view.scaleValue
                output.append(item)
            return output
        read('views', views)
        read('dimension_count', lambda: sheet.drawingDimensions.count)
    result['unknown_fields'] += ['Dimension numerical values/text overrides are not exposed by the documented DrawingDimension interface.',
                                'Projected-view orientation, annotation legibility, associativity and sheet-wide completeness require further independent evidence.']
    return result
