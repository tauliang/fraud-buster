from queue import Queue
from threading import Event
import cloudpickle
from fiscal_sentry.operations.reader import run_reader


def run(lookup,cancel=None,payload=None):
    ready=Queue();results=Queue();start=Event();start.set();cancel=cancel or Event()
    run_reader(payload if payload is not None else cloudpickle.dumps(lookup),ready,start,cancel,Event(),results,2)
    return ready,results


def test_reader_reports_completed_overlapping_reads():
    ready,results=run(lambda:None)
    assert ready.get() is True
    state,durations,overlaps=results.get()
    assert state=='complete' and len(durations)==2 and all(d>=0 for d in durations) and overlaps==[True,True]


def test_reader_errors_are_redacted_and_cancel_stops_scheduling(monkeypatch):
    def broken():raise RuntimeError('private token')
    ready,results=run(broken)
    assert results.get()==('failed',[],[])
    cancel=Event();cancel.set()
    _,results=run(lambda:None,cancel)
    assert results.empty()
    def cancelled():cancel.set()
    cancel.clear()
    with monkeypatch.context() as patch:
        patch.setattr(cloudpickle,'loads',lambda payload:cancelled)
        _,results=run(None,cancel,payload=b'trusted callback fixture')
    assert results.empty()
    ready,results=run(None,payload=b'invalid trusted operator serialization')
    assert ready.get() is False and results.empty()
