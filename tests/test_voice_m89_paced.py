import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import numpy as np
from voice_m89_paced import DeadlineLedger, sample_due_ns, wait_until, paced
from voice_m88_compact import CompactStream
from voice_m87_cascade_abc import replay
from voice_m86_fusion import KINDS
from test_voice_m87_cascade import fixture,event,ORIGIN


class Clock:
    def __init__(self):
        self.now=10**18
    def read(self):
        return self.now
    def sleep(self,seconds):
        self.now+=round(seconds*10**9)


class Dry:
    def __init__(self,clock):
        self.clock=clock
        self.cursor=0
        self.watermarks=[]
        self.batches=[]
    def advance(self,w,events):
        self.watermarks.append(w)
        self.batches.append(events)
    def push(self,raw):
        a=self.cursor;self.cursor+=len(raw)
        self.clock.now+=2000000
        return [(a,raw.copy())]
    def finish(self):return []


class PacedTests(unittest.TestCase):
    def test_integer_due_and_wait(self):
        self.assertEqual(sample_due_ns(512),10666667)
        self.assertEqual(sample_due_ns(1024),21333334)
        self.assertEqual(sample_due_ns(48000),10**9)
        c=Clock();target=c.now+sample_due_ns(512)
        wait_until(target,c.read,c.sleep)
        self.assertEqual(c.now,target)
        wait_until(target-1,c.read,c.sleep)
        self.assertEqual(c.now,target)
        with self.assertRaises(ValueError):sample_due_ns(-1)

    def test_exact_deadline_and_eof_separation(self):
        l=DeadlineLedger(100)
        l.observe(0,48,60000100)
        l.observe(48,48,61000101)
        l.observe(96,48,122000101,eof=True)
        r=l.report()
        self.assertEqual(r['deadline_misses'][60],
            {'regular_blocks':1,'regular_samples':48,'eof_blocks':1,'eof_samples':48})
        self.assertEqual(r['deadline_misses'][120]['eof_blocks'],1)
        self.assertEqual(r['regular']['max_ns'],60000001)
        self.assertEqual(r['output_samples'],144)
        with self.assertRaises(ValueError):l.observe(145,48,200000100)

    def test_paced_backlog_and_event_boundary(self):
        c=Clock();d=Dry(c);raw=np.arange(144,dtype='<i2')
        events=[(48,event(48)),(100,event(100)),(144,event(144))]
        out,r=paced(raw,d,events,chunk=48,clock=c.read,sleep=c.sleep)
        np.testing.assert_array_equal(out,raw)
        self.assertEqual(d.watermarks,[48,96,144])
        self.assertEqual(d.batches,[[],[events[0][1]],[events[1][1]]])
        self.assertEqual(r['events_after_watermark'],1)
        self.assertEqual(r['input_start_lateness_max_ns'],2000000)
        self.assertEqual(r['first_output_wall_ns'],3000000)
        self.assertEqual(r['wall_ns'],7000000)
        self.assertEqual(r['availability']['regular']['max_ns'],5000000)
        self.assertEqual(r['availability']['deadline_misses'][60]['regular_blocks'],0)

    def test_exact_compact_pcm_without_future_event_seal(self):
        raw=fixture();events=[event(9600),event(15000)]
        expected,_=replay(raw,events,{k:0 for k in KINDS},ORIGIN,
                          profile='strong',stream_type=CompactStream)
        c=Clock();s=CompactStream(ORIGIN,profile='strong')
        got,r=paced(raw,s,[(9600,events[0]),(15000,events[1])],
                    clock=c.read,sleep=c.sleep)
        np.testing.assert_array_equal(got,expected)
        self.assertTrue(np.any(got!=raw))
        self.assertEqual(r['first_output_wall_ns'],sample_due_ns(2048))
        self.assertEqual(r['availability']['output_samples'],len(raw))
        self.assertEqual(r['events_after_watermark'],0)

if __name__=='__main__':unittest.main()
