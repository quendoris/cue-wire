import sys
from pathlib import Path
import unittest
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m91_shadow import PacketDecoder,DryShadow,HEADER,run


def packet(a,x):
    return HEADER.pack(b'CWP1',len(x),a)+x.astype('<i2').tobytes()


class Identity:
    def __init__(self,*args,**kwargs):
        self.pos=0
        self.nonzero_weights=self.active_tiles=0
        self.spectrum=SimpleNamespace(analysis_count=0,synthesis_count=0)
    def push(self,x):
        a=self.pos;self.pos+=len(x)
        return [(a,x.copy())]
    def finish(self):return []


class ShadowTests(unittest.TestCase):
    def test_fragmentation(self):
        raw=np.arange(1025,dtype='<i2')
        wire=b''.join(packet(a,raw[a:a+512]) for a in range(0,len(raw),512))
        for chunk in (1,17,137,1040,4096):
            d=PacketDecoder();s=DryShadow(Identity())
            for i in range(0,len(wire),chunk):
                for a,p in d.feed(wire[i:i+chunk]):s.push(a,p)
            d.finish();r=s.finish()
            self.assertEqual(d.cursor,1025)
            self.assertEqual(d.blocks,3)
            self.assertEqual(r['output_samples'],1025)
            self.assertTrue(r['exact_pcm'])

    def test_bad_header_and_truncated(self):
        for magic,n,a in ((b'BAD!',1,0),(b'CWP1',513,0),(b'CWP1',0,0),(b'CWP1',1,1)):
            with self.assertRaises(RuntimeError):PacketDecoder().feed(HEADER.pack(magic,n,a))
        d=PacketDecoder();d.feed(packet(0,np.zeros(512,dtype='<i2'))[:-1])
        with self.assertRaises(RuntimeError):d.finish()
        d=PacketDecoder();p=packet(0,np.zeros(1,dtype='<i2'));d.feed(p)
        with self.assertRaises(RuntimeError):d.feed(p)

    def test_dry_lag(self):
        class Lag(Identity):
            pending=None
            def push(self,x):
                old=self.pending;self.pending=super().push(x)
                return old or []
            def finish(self):return self.pending or []
        s=DryShadow(Lag());raw=np.arange(1025,dtype='<i2')
        for a in range(0,len(raw),512):s.push(a,raw[a:a+512].tobytes())
        r=s.finish()
        self.assertEqual(r['first_output_input_samples'],1024)
        self.assertEqual(r['raw_compare_peak_samples'],1024)
        self.assertEqual(r['output_samples'],1025)

    def test_fail_closed(self):
        class Changed(Identity):
            def push(self,x):return [(0,x+1)]
        with self.assertRaises(RuntimeError):DryShadow(Changed()).push(0,b'\0\0')
        with self.assertRaises(RuntimeError):DryShadow(Identity()).push(0,np.array([32113],dtype='<i2').tobytes())
        class Missing(Identity):
            def push(self,x):return []
        s=DryShadow(Missing());s.push(0,b'\0\0')
        with self.assertRaises(RuntimeError):s.finish()
        s=DryShadow(Missing())
        for a in range(0,8192,512):s.push(a,bytes(1024))
        with self.assertRaises(RuntimeError):s.push(8192,b'\0\0')

    def test_actual_pipe_with_fake_capture_and_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            child=Path(tmp)/'fake-capture'
            child.write_text('#!/usr/bin/env python3\nimport os,struct,sys\n'
                'assert int(sys.argv[3])==os.getppid()\n'
                'for a in (0,512):\n os.write(1,struct.pack("<4sIQ",b"CWP1",512,a)+bytes(1024))\n')
            child.chmod(0o700)
            with patch.dict(sys.modules,{'voice_m89_sparse':SimpleNamespace(SparseCompactStream=Identity)}):
                r=run(child,'59',5)
                self.assertEqual(r['input_samples'],1024)
                self.assertEqual(r['output_samples'],1024)
                self.assertLessEqual(r['pipe_capacity_bytes'],8192)
                child.write_text('#!/usr/bin/env python3\nraise SystemExit(1)\n')
                with self.assertRaises(RuntimeError):run(child,'59',5)


if __name__=='__main__':unittest.main()
