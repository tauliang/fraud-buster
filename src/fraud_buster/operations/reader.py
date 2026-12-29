"""Killable benchmark reader process; callable bytes come from trusted operators."""
from time import monotonic
import cloudpickle


def run_reader(payload,ready,start,cancel,build_finished,results,reads):
    try:lookup=cloudpickle.loads(payload)
    except Exception:ready.put(False);return
    ready.put(True)
    start.wait()
    durations=[];overlaps=[]
    try:
        for _ in range(reads):
            if cancel.is_set():return
            during=not build_finished.is_set();before=monotonic()
            lookup()
            if cancel.is_set():return
            durations.append(monotonic()-before);overlaps.append(during and not build_finished.is_set())
        results.put(('complete',durations,overlaps))
    except Exception:results.put(('failed',[],[]))
