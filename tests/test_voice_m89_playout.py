import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m89_playout import PlayoutQueue,simulate
from voice_m89_paced import sample_due_ns,paced


class PlayoutTests(unittest.TestCase):
    def test_partial_wet_whole_dry_and_late(self):
        q=PlayoutQueue(512);raw=np.arange(512,dtype='<i2');wet=-raw-1
        q.push_raw(0,raw);q.push_wet(0,wet[:100])
        a,x,mode=q.render(256);self.assertEqual((a,mode),(0,'dry'))
        np.testing.assert_array_equal(x,raw[:256])
        q.push_wet(100,wet[100:]);a,x,mode=q.render(256)
        self.assertEqual((a,mode),(256,'wet'));np.testing.assert_array_equal(x,wet[256:])
        r=q.finish();self.assertEqual(r['discarded_ready_samples'],100)
        self.assertEqual(r['late_wet_samples'],156);self.assertEqual(r['dry_samples'],256)

    def test_wrap_and_fragmentation(self):
        q=PlayoutQueue(513);rng=np.random.default_rng(20261205)
        raw=rng.integers(-32768,32768,24017,dtype=np.int16);wet=np.bitwise_not(raw)
        for a in range(0,len(raw),137):
            b=min(a+137,len(raw));q.push_raw(a,raw[a:b]);q.push_wet(a,wet[a:b])
            start,x,mode=q.render(b-a);self.assertEqual((start,mode),(a,'wet'))
            np.testing.assert_array_equal(x,wet[a:b])
        self.assertEqual(q.finish()['output_samples'],len(raw))

    def test_fault_latches_no_fabricated_pcm(self):
        for op in (lambda q:q.render(1),lambda q:q.push_raw(1,np.zeros(1,dtype='<i2')),
                   lambda q:q.push_wet(0,np.zeros(1,dtype='<i2'))):
            q=PlayoutQueue(512)
            with self.assertRaises(RuntimeError):op(q)
            self.assertEqual(q.cursor,0);self.assertIsNotNone(q.fault)
            with self.assertRaises(RuntimeError):q.push_raw(0,np.zeros(1,dtype='<i2'))
        q=PlayoutQueue(512);q.push_raw(0,np.zeros(512,dtype='<i2'))
        with self.assertRaises(RuntimeError):q.push_raw(512,np.zeros(1,dtype='<i2'))
        self.assertEqual(q.raw_end,512)

    def test_tie_is_on_time_and_stress(self):
        raw=np.arange(24017,dtype='<i2');wet=np.bitwise_not(raw)
        trace=[(a,min(256,len(raw)-a),sample_due_ns(a)+80000000) for a in range(0,len(raw),256)]
        r=simulate(raw,wet,trace);self.assertEqual(r['dry_blocks'],0)
        self.assertEqual(r['changed_vs_wet_samples'],0)
        s=simulate(raw,wet,trace,stall_every=37,stall_ms=100)
        self.assertGreater(s['dry_blocks'],0);self.assertGreater(s['wet_blocks'],0)
        self.assertEqual(s['changed_vs_wet_samples'],s['dry_samples'])
        self.assertEqual(s['dry_samples']+s['wet_samples'],len(raw))
        self.assertLessEqual(s['raw_queue_peak_samples'],8192)

    def test_partial_eof_and_invalid_trace(self):
        raw=np.arange(513,dtype='<i2');wet=np.bitwise_not(raw)
        trace=[(0,512,20000000),(512,1,21000000)]
        r=simulate(raw,wet,trace)
        self.assertEqual((r['wet_blocks'],r['wet_samples']),(3,513))
        for bad in (trace[:1],[(1,512,20000000)],[(0,512,1),(512,1,21000000)]):
            with self.assertRaises(ValueError):simulate(raw,wet,bad)

    def test_paced_observer(self):
        class Clock:
            now=0
            def read(self):return self.now
            def sleep(self,seconds):self.now+=round(seconds*1e9)
        class Identity:
            pos=0
            def advance(self,end,events):pass
            def push(self,x):
                a=self.pos;self.pos+=len(x);return [(a,x.copy())]
            def finish(self):return []
        raw=np.arange(513,dtype='<i2');clock=Clock();trace=[]
        wet,stats=paced(raw,Identity(),[],clock=clock.read,sleep=clock.sleep,
                        observer=lambda a,n,t:trace.append((a,n,t)))
        np.testing.assert_array_equal(wet,raw)
        self.assertEqual(trace,[(0,512,sample_due_ns(512)),(512,1,sample_due_ns(513))])
        self.assertEqual(simulate(raw,wet,trace)['dry_blocks'],0)

if __name__=='__main__':unittest.main()
