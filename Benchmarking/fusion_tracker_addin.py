"""Per-run native add-in. Event subscriptions belong to this persistent runtime.

The coordinator copies this source under a unique add-in name in run artifacts.
It never runs on startup and never creates UI or edits/closes any document.
"""
import json
import hashlib
from pathlib import Path
import sys
import types
import threading
import time

import adsk.core

_subscriptions = []
_event_id = None
_status = None
_stopping = threading.Event()
_worker = None


def valid(entity):
    try:
        return entity is not None and bool(entity.isValid)
    except Exception:
        return False


def remember_saved(record, document):
    record['saved_identity_uncertain'] = True
    data_file = document.dataFile
    record['saved_file'] = data_file if data_file and data_file.id else None
    record['saved_lineage'] = data_file.id if data_file and data_file.id else None
    record['saved_identity_uncertain'] = False


def run(_context=None):
    global _event_id, _status, _worker
    options = json.loads(Path(__file__).with_name('tracker.json').read_text(encoding='utf-8'))
    if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != options['source_sha256']:
        raise RuntimeError('Native tracker source changed before loading.')
    state = sys.modules.setdefault('_agentic_fusion_benchmark_state', types.ModuleType('_agentic_fusion_benchmark_state'))
    if not hasattr(state, 'documents'):
        state.documents = {}
    if not hasattr(state, 'trackers'):
        state.trackers = {}
    if options['run_id'] in state.trackers:
        raise RuntimeError('Tracker runtime already exists; refusing replacement.')
    _status = dict(running=False, pulses=0, delivered={}, errors=[], save_guard=False, source_sha256=options['source_sha256'])
    state.trackers[options['run_id']] = _status
    app = adsk.core.Application.get()

    class SavedIdentity(adsk.core.DocumentEventHandler):
        def __init__(self, name):
            super().__init__()
            self.name = name

        def notify(self, args):
            _status['delivered'][self.name] = _status['delivered'].get(self.name, 0) + 1
            record = state.documents.get(options['run_id'])
            if record is None:
                return
            try:
                document = args.document
                matches = valid(document) and valid(record['document']) and document == record['document']
                if valid(document) and not matches:
                    matches = document in record.get('drawing_documents', [])
                    if not matches and 'documents_before_drawing' in record and document not in record['documents_before_drawing']:
                        matches = any(reference.referencedDocument == record['document'] for reference in document.documentReferences)
                audit = dict(event=self.name, matched=bool(matches), document_valid=valid(document), owned_valid=valid(record['document']))
                record['ownership_events'] = (record.get('ownership_events', []) + [audit])[-16:]
                if matches:
                    authorization=record.get('authorized_save',{})
                    authorized=(authorization.get('document')==document and
                                authorization.get('folder_id')==record.get('save_folder_id') and
                                authorization.get('expires',0)>=time.monotonic())
                    creation=record.get('drawing_creation_authorized',{})
                    if document!=record['document'] and creation.get('expires',0)>=time.monotonic() and creation.get('folder_id')==record.get('save_folder_id'):
                        data=document.dataFile
                        authorized=bool(data and data.parentFolder.id==creation['folder_id'])
                    if self.name=='documentSaving' and (record.get('no_native_save') or record.get('folder_policy')) and not authorized:
                        args.isOperationCancelled = True
                        args.cancelReason = ('Only the controller may save benchmark documents into For Benchmarking.' if record.get('folder_policy') else
                                             'Benchmark documents must remain open and unsaved in Fusion.')
                        audit['save_cancelled'] = bool(args.isOperationCancelled)
                        record['blocked_native_saves'] = record.get('blocked_native_saves', 0) + 1
                        if not args.isOperationCancelled:
                            raise RuntimeError('Fusion did not accept native benchmark save cancellation.')
                    elif self.name=='documentSaved':
                        if document==record['document']:
                            remember_saved(record, document)
                            audit['lineage'] = record['saved_lineage']
                        if record.get('folder_policy'):
                            data=document.dataFile
                            if data and data.parentFolder.id!=record.get('save_folder_id'):
                                record['native_policy_violation']='A benchmark native file was saved outside For Benchmarking.'
                        elif record.get('no_native_save') and not authorized:
                            record['native_policy_violation'] = 'A benchmark document was saved despite the no-save policy.'
                    elif self.name=='documentClosing' and (record.get('no_native_save') or record.get('folder_policy')):
                        record['native_policy_violation'] = 'A benchmark document was closed contrary to the leave-open policy.'
            except Exception as error:
                record['ownership_event_errors'] = (record.get('ownership_event_errors', []) + [str(error)])[-8:]

    class Pulse(adsk.core.CustomEventHandler):
        def notify(self, args):
            _status['pulses'] += 1

    try:
        if not hasattr(adsk.core.DocumentEventArgs, 'isOperationCancelled'):
            raise RuntimeError('Native benchmark save cancellation API is unavailable.')
        for name in ('documentSaving', 'documentSaved', 'documentClosing'):
            event = getattr(app, name)
            handler = SavedIdentity(name)
            if not event.add(handler):
                raise RuntimeError('Persistent native tracker could not attach ' + name)
            _subscriptions.append((event, handler))
        _status['save_guard'] = True
        _event_id = options['event_id']
        event = app.registerCustomEvent(_event_id)
        handler = Pulse()
        if not event or not event.add(handler):
            raise RuntimeError('Persistent tracker heartbeat could not attach.')
        _subscriptions.append((event, handler))
        _status['running'] = True
        # fireCustomEvent is the documented thread-to-main-thread bridge. Keep
        # the registration and firing in this add-in's runtime context.
        def pulse():
            if not _stopping.wait(.2):
                try:
                    _status['pulse_queue_result'] = app.fireCustomEvent(_event_id, '')
                except Exception as error:
                    _status['errors'].append(str(error))
        _worker = threading.Thread(target=pulse, name='AFBenchmarkTrackerHeartbeat', daemon=True)
        _worker.start()
    except Exception as error:
        _status['errors'].append(str(error))
        stop(None)
        raise


def stop(_context=None):
    global _event_id
    _stopping.set()
    if _worker and _worker is not threading.current_thread():
        _worker.join(timeout=1)
        if _worker.is_alive():
            _status['detach_failed'] = True
            raise RuntimeError('Native tracker heartbeat thread did not stop.')
    remaining = []
    for event, handler in _subscriptions:
        try:
            if not event.remove(handler):
                remaining.append((event, handler))
        except Exception:
            remaining.append((event, handler))
    _subscriptions[:] = remaining
    if _event_id and not remaining:
        adsk.core.Application.get().unregisterCustomEvent(_event_id)
        _event_id = None
    if _status is not None:
        _status['running'] = False
        _status['detach_failed'] = bool(remaining)
        if remaining:
            _status['errors'].append('Native tracker subscriptions could not fully detach.')
