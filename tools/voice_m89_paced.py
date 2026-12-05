"""M8.9a: finite paced PCM replay and fixed playout deadline accounting."""
import time

RATE=48000
NS=10**9
BUDGETS_MS=(60,80,100,120)


def sample_due_ns(sample):
    if type(sample) is not int or sample<0:
        raise ValueError('invalid sample coordinate')
    return (sample*NS+RATE-1)//RATE


def wait_until(target_ns, clock=time.monotonic_ns, sleep=time.sleep):
    while True:
        remaining=target_ns-clock()
        if remaining<=0:return
        sleep(remaining/NS)


def percentile(values,p):
    if not values:return None
    return sorted(values)[(len(values)*p+99)//100-1]


class DeadlineLedger:
    """Measure availability at block start coordinate; no playback.

    Values are aggregate availability delays, not physical roundtrip time.
    EOF is counted separately, never silently excluded from totals.
    """
    def __init__(self,origin_ns):
        self.origin=origin_ns
        self.cursor=0
        self.regular=[]
        self.eof=[]
        self.missed={b:{'regular_blocks':0,'regular_samples':0,
                        'eof_blocks':0,'eof_samples':0} for b in BUDGETS_MS}

    def observe(self,start,count,now_ns,*,eof=False):
        if (type(start) is not int or start!=self.cursor or type(count) is not int
                or not 1<=count<=512 or now_ns<self.origin+sample_due_ns(start+count)):
            raise ValueError('invalid output availability')
        delay_units=(now_ns-self.origin)*RATE-start*NS
        delay_ns=(delay_units+RATE-1)//RATE
        (self.eof if eof else self.regular).append(delay_ns)
        prefix='eof' if eof else 'regular'
        for b,d in self.missed.items():
            if delay_units>b*1000000*RATE:
                d[prefix+'_blocks']+=1
                d[prefix+'_samples']+=count
        self.cursor+=count

    def report(self):
        def stats(v):
            return {'blocks':len(v),'min_ns':min(v) if v else None,
                    'p50_ns':percentile(v,50),'p95_ns':percentile(v,95),
                    'p99_ns':percentile(v,99),'max_ns':max(v) if v else None}
        return {'output_samples':self.cursor,'regular':stats(self.regular),
                'eof':stats(self.eof),'deadline_misses':self.missed}


def paced(raw,stream,aligned_events,*,chunk=512,clock=time.monotonic_ns,sleep=time.sleep,observer=None):
    """One foreground caller. No artificial dropped blocks or audio I/O.

    aligned_events: sorted (sample anchor, anonymous event) pairs.
    At input end n seal only anchors < n, not n+PRE. This is simulated
    perfect acquisition of pre-recorded, already calibrated event times.
    """
    import numpy as np
    if type(chunk) is not int or not 1<=chunk<=512:
        raise ValueError('invalid chunk')
    if raw.ndim!=1 or raw.dtype!=np.dtype('<i2') or not len(raw):
        raise ValueError('invalid PCM')
    anchors=[a for a,_ in aligned_events]
    if any(type(a) is not int or a<0 for a in anchors) or anchors!=sorted(anchors):
        raise ValueError('invalid aligned event sequence')
    out=np.empty_like(raw)
    origin=clock()
    ledger=DeadlineLedger(origin)
    late=[];service=[];idx=0;first=None
    def collect(pairs,eof=False):
        nonlocal first
        for a,x in pairs:
            if (a!=ledger.cursor or x.ndim!=1 or x.dtype!=raw.dtype
                    or a+len(x)>len(raw)):
                raise RuntimeError('PCM output gap or format mismatch')
            out[a:a+len(x)]=x
            now=clock()
            ledger.observe(a,len(x),now,eof=eof)
            if first is None:first=now-origin
            if observer is not None:observer(a,len(x),now-origin)
    for i in range(0,len(raw),chunk):
        end=min(i+chunk,len(raw))
        due=origin+sample_due_ns(end)
        wait_until(due,clock,sleep)
        start=clock();late.append(max(0,start-due))
        begin=idx
        while idx<len(anchors) and anchors[idx]<end:idx+=1
        stream.advance(end,[e for _,e in aligned_events[begin:idx]])
        collect(stream.push(raw[i:end]))
        service.append(clock()-start)
    start=clock()
    collect(stream.finish(),eof=True)
    finish_ns=clock()-start
    if ledger.cursor!=len(raw):raise RuntimeError('incomplete PCM output')
    return out,{'chunk_samples':chunk,'input_samples':len(raw),
        'input_calls':len(service),'wall_ns':clock()-origin,
        'first_output_wall_ns':first,
        'input_start_lateness_p99_ns':percentile(late,99),
        'input_start_lateness_max_ns':max(late),
        'service_p50_ns':percentile(service,50),'service_p95_ns':percentile(service,95),
        'service_p99_ns':percentile(service,99),'service_max_ns':max(service),
        'finish_ns':finish_ns,'events_after_watermark':len(anchors)-idx,
        'availability':ledger.report()}
