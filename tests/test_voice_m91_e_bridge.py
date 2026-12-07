import os
import sys
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m91_e_bridge import ReturnShadow,run
from voice_m91_shadow import HEADER


class Identity:
    def __init__(self,*args,**kwargs):
        self.pos=0
        self.nonzero_weights=self.active_tiles=0
        self.spectrum=SimpleNamespace(analysis_count=0,synthesis_count=0)
    def push(self,x):
        a=self.pos;self.pos+=len(x)
        return [(a,x.copy())]
    def finish(self):return []


class BridgeTests(unittest.TestCase):
    def test_return_exact_and_final_tail(self):
        class Lag(Identity):
            pending=None
            def push(self,x):
                old=self.pending;self.pending=super().push(x)
                return old or []
            def finish(self):return self.pending or []
        r,w=os.pipe()
        try:
            s=ReturnShadow(Lag(),w)
            x=np.arange(512,dtype='<i2').tobytes()
            s.push(0,x);s.push(512,x)
            self.assertEqual(os.read(r,1040),HEADER.pack(b'CWP1',512,0)+x)
            s.finalizing=True
            self.assertTrue(s.finish()['exact_pcm'])
            self.assertEqual((s.published,s.emitted),(512,1024))
            os.set_blocking(r,False)
            with self.assertRaises(BlockingIOError):os.read(r,1)
        finally:os.close(r);os.close(w)

    def test_bad_pcm_never_published(self):
        class Changed(Identity):
            def push(self,x):return [(0,x+1)]
        r,w=os.pipe()
        try:
            s=ReturnShadow(Changed(),w)
            with self.assertRaises(RuntimeError):s.push(0,bytes(1024))
            os.set_blocking(r,False)
            with self.assertRaises(BlockingIOError):os.read(r,1)
        finally:os.close(r);os.close(w)

    def test_nonblocking_full_pipe_and_closed_pipe(self):
        r,w=os.pipe()
        try:
            os.set_blocking(w,False)
            while True:
                try:os.write(w,bytes(4096))
                except BlockingIOError:break
            s=ReturnShadow(Identity(),w)
            with self.assertRaises(BlockingIOError):s.push(0,bytes(1024))
            self.assertEqual(s.published,0)
        finally:os.close(r);os.close(w)
        r,w=os.pipe();os.close(r)
        try:
            s=ReturnShadow(Identity(),w);s.push(0,bytes(1024))
            self.assertTrue(s.return_closed)
            self.assertTrue(s.finish()['exact_pcm'])
            self.assertEqual(s.published,0)
        finally:os.close(w)

    def test_real_duplex_pipe_fake_native(self):
        with tempfile.TemporaryDirectory() as d:
            child=Path(d)/'fake-native'
            child.write_text('#!/usr/bin/env python3\nimport os,struct,sys\n'
                'assert int(sys.argv[3])==os.getppid()\n'
                'for a in range(0,51200,512):\n'
                ' p=struct.pack("<4sIQ",b"CWP1",512,a)+bytes([a//512%256])*1024\n'
                ' os.write(1,p)\n'
                ' got=b""\n'
                ' while len(got)<len(p):\n  b=os.read(0,len(p)-len(got))\n  assert b\n  got+=b\n'
                ' assert got==p\n')
            child.chmod(0o700)
            result=run(child,'59',10,engine_factory=Identity)
            self.assertEqual(result['input_samples'],51200)
            self.assertEqual(result['returned_to_pipe_frames'],51200)
            self.assertTrue(result['exact_pcm'])
            child.write_text('#!/usr/bin/env python3\nraise SystemExit(1)\n')
            with self.assertRaises(RuntimeError):run(child,'59',10,engine_factory=Identity)


if __name__=='__main__':unittest.main()
