"""M8.9e: bounded indexed PCM playout and finite deadline simulation."""
import numpy as np
from voice_m89_paced import sample_due_ns

CAPACITY=8192
BLOCK=512
TILE=256


class PlayoutQueue:
    """Single-owner queue; caller supplies already acquired PCM and deadlines.

    Both input streams are contiguous on the same absolute sample clock.
    A deadline consumes one whole tile, wet if complete, otherwise dry.
    No fabricated samples, stale replay, resampling or hidden clipping.
    Not thread-safe; no device or clock access.
    """
    def __init__(self,capacity=CAPACITY):
        if type(capacity) is not int or capacity<BLOCK or capacity>CAPACITY:
            raise ValueError('invalid playout capacity')
        self.capacity=capacity
        self.raw=np.empty(capacity,dtype='<i2')
        self.wet=np.empty(capacity,dtype='<i2')
        self.cursor=self.raw_end=self.wet_end=self.peak=0
        self.wet_blocks=self.dry_blocks=self.wet_samples=self.dry_samples=0
        self.late_wet_samples=self.discarded_ready_samples=0
        self.closed=False
        self.fault=None

    def _open(self):
        if self.closed or self.fault is not None:raise RuntimeError('playout unavailable')

    def _fail(self,reason):
        self.fault=reason
        raise RuntimeError(reason)

    @staticmethod
    def _pcm(x):
        x=np.asarray(x)
        if x.ndim!=1 or x.dtype!=np.dtype('<i2') or not 1<=len(x)<=BLOCK:
            raise ValueError('invalid PCM block')
        return x

    def _put(self,ring,a,x):
        i=a%self.capacity;k=min(len(x),self.capacity-i)
        ring[i:i+k]=x[:k];ring[:len(x)-k]=x[k:]

    def _get(self,ring,a,n):
        i=a%self.capacity;k=min(n,self.capacity-i)
        return np.concatenate((ring[i:i+k],ring[:n-k]))

    def push_raw(self,start,pcm):
        self._open();x=self._pcm(pcm)
        if type(start) is not int or start!=self.raw_end:self._fail('raw coordinate gap')
        end=start+len(x)
        if end-self.cursor>self.capacity:self._fail('raw queue capacity exceeded')
        self._put(self.raw,start,x);self.raw_end=end
        self.peak=max(self.peak,end-self.cursor)

    def push_wet(self,start,pcm):
        self._open();x=self._pcm(pcm)
        if type(start) is not int or start!=self.wet_end:self._fail('wet coordinate gap')
        end=start+len(x)
        if end>self.raw_end:self._fail('wet ahead of acquired raw')
        stale=min(len(x),max(0,self.cursor-start))
        self.late_wet_samples+=stale
        if stale<len(x):self._put(self.wet,start+stale,x[stale:])
        self.wet_end=end

    def render(self,count):
        self._open()
        if type(count) is not int or not 1<=count<=BLOCK:raise ValueError('invalid playout size')
        a=self.cursor;b=a+count
        if b>self.raw_end:self._fail('raw unavailable at playout')
        if b<=self.wet_end:
            x=self._get(self.wet,a,count);mode='wet'
            self.wet_blocks+=1;self.wet_samples+=count
        else:
            x=self._get(self.raw,a,count);mode='dry'
            self.dry_blocks+=1;self.dry_samples+=count
            self.discarded_ready_samples+=max(0,self.wet_end-a)
        self.cursor=b
        return a,x,mode

    def finish(self):
        self._open()
        if self.cursor!=self.raw_end:self._fail('unplayed raw at finish')
        self.closed=True
        return {'output_samples':self.cursor,'wet_blocks':self.wet_blocks,
                'dry_blocks':self.dry_blocks,'wet_samples':self.wet_samples,
                'dry_samples':self.dry_samples,'late_wet_samples':self.late_wet_samples,
                'discarded_ready_samples':self.discarded_ready_samples,
                'raw_queue_peak_samples':self.peak,'capacity_samples':self.capacity,
                'ring_payload_bytes':self.raw.nbytes+self.wet.nbytes}


def simulate(raw,wet,trace,*,budget_ms=80,chunk=512,stall_every=0,stall_ms=0):
    """Offline virtual consumer: nominal capture, observed wet arrival, fixed deadlines.

    Trace rows (start, count, elapsed_ns) are in output order. Optional
    FIFO stalls are synthetic; actual device/consumer timing is not measured.
    Only aggregate counters are returned; each output tile is checked exactly.
    """
    if (raw.ndim!=1 or raw.dtype!=np.dtype('<i2') or not len(raw) or
            wet.shape!=raw.shape or wet.dtype!=raw.dtype or type(chunk) is not int or
            not 1<=chunk<=BLOCK or type(budget_ms) is not int or not 20<=budget_ms<=120 or
            type(stall_every) is not int or stall_every<0 or type(stall_ms) is not int or stall_ms<0):
        raise ValueError('invalid simulation input')
    n=len(raw);q=PlayoutQueue();arrivals=[];end=0;previous=0;effective=0
    for i,(a,m,t) in enumerate(trace):
        if (type(a) is not int or type(m) is not int or type(t) is not int or
                a!=end or not 1<=m<=BLOCK or a+m>n or t<previous or
                t<sample_due_ns(min(n,((a+m+chunk-1)//chunk)*chunk))):
            raise ValueError('invalid wet availability trace')
        end=a+m;previous=t
        effective=max(effective,t+(stall_ms*1000000 if stall_every and i%stall_every==0 else 0))
        arrivals.append((a,m,effective))
    if end!=n:raise ValueError('incomplete wet trace')
    i=j=a=0;diff=0
    while i<n or j<len(arrivals) or a<n:
        raw_due=sample_due_ns(min(i+chunk,n)) if i<n else None
        wet_due=arrivals[j][2] if j<len(arrivals) else None
        play_due=sample_due_ns(a)+budget_ms*1000000 if a<n else None
        # At equal times capture, then wet publication, then playout.
        _,kind=min((t,k) for k,t in enumerate((raw_due,wet_due,play_due)) if t is not None)
        if kind==0:
            b=min(i+chunk,n);q.push_raw(i,raw[i:b]);i=b
        elif kind==1:
            start,m,_=arrivals[j];q.push_wet(start,wet[start:start+m]);j+=1
        else:
            b=min(a+TILE,n);start,x,mode=q.render(b-a)
            expected=wet[a:b] if mode=='wet' else raw[a:b]
            if start!=a or not np.array_equal(x,expected):raise RuntimeError('incorrect playout PCM')
            diff+=int(np.count_nonzero(x!=wet[a:b]));a=b
    result=q.finish()
    result.update({'budget_ms':budget_ms,'capture_chunk_samples':chunk,'playout_tile_samples':TILE,
        'changed_vs_wet_samples':diff,'stall_every_wet_blocks':stall_every,'stall_ms':stall_ms})
    if result['dry_samples']!=result['late_wet_samples']+result['discarded_ready_samples']:
        raise RuntimeError('wet discard accounting mismatch')
    return result
