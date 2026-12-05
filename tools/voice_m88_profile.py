"""Offline per-call profiling. No capture or background scheduler."""
import time
from voice_m88_cached import CachedCascadeStream
from voice_m88_ready import ReadyCascadeStream

RATE=48000
NS=10**9


def nearest_rank(values, percent):
    if not values or not 1<=percent<=100:
        raise ValueError('empty values or invalid percentile')
    return sorted(values)[(len(values)*percent+99)//100-1]


def summarize(samples, elapsed, first, finish_ns):
    if len(samples)!=len(elapsed) or not samples or any(n<=0 for n in samples) or any(t<0 for t in elapsed):
        raise ValueError('invalid timing series')
    debt=peak=over=0
    for n,t in zip(samples,elapsed):
        excess=t*RATE-n*NS
        over+=int(excess>0)
        debt=max(0,debt+excess)
        peak=max(peak,debt)
    return {'calls':len(samples),'total_input_samples':sum(samples),
            'service_ns_p50':nearest_rank(elapsed,50),
            'service_ns_p95':nearest_rank(elapsed,95),
            'service_ns_p99':nearest_rank(elapsed,99),
            'service_ns_max':max(elapsed),
            'service_over_chunk_budget_calls':over,
            'simulated_peak_debt_ns_ceil':(peak+RATE-1)//RATE,
            'simulated_final_debt_ns_ceil':(debt+RATE-1)//RATE,
            'first_output_input_sample':first,'finish_ns':finish_ns}


def profiled(factory, sink):
    """Factory compatible with the existing private replay helper.

    Profiling stores only aggregate call durations and sizes in memory;
    no individual event times or samples are recorded by this wrapper.
    """
    class Timed(factory):
        def __init__(self, origin_ns, *, profile='standard'):
            super().__init__(origin_ns,profile=profile)
            self._times=[]; self._sizes=[]; self._pending_ns=0
            self._total=0; self._first=None

        def advance(self, watermark, events):
            start=time.perf_counter_ns()
            super().advance(watermark,events)
            self._pending_ns+=time.perf_counter_ns()-start

        def push(self, raw):
            start=time.perf_counter_ns()
            out=super().push(raw)
            elapsed=time.perf_counter_ns()-start+self._pending_ns
            self._pending_ns=0
            if len(raw):
                self._times.append(elapsed); self._sizes.append(len(raw))
                self._total+=len(raw)
                if out and self._first is None:self._first=self._total
            return out

        def finish(self):
            start=time.perf_counter_ns()
            out=super().finish()
            finish_ns=time.perf_counter_ns()-start+self._pending_ns
            sink.update(summarize(self._sizes,self._times,self._first,finish_ns))
            mask=self.base._mask
            if hasattr(mask,'bounds_calls'):
                sink.update({'event_bounds_calls':mask.bounds_calls,
                             'event_bounds_evaluations':mask.bounds_evaluations,
                             'event_cache_peak':mask.cache_high})
            return out
    return Timed
