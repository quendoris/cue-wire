import os
import sys
from pathlib import Path
import tempfile
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m92_active_return import AcousticReturn
from voice_m91_terminal import run_foreground
from voice_m91_shadow import HEADER

class Changed:
    def __init__(self):
        self.pos=self.nonzero_weights=self.active_tiles=0
    def push(self,x):
        a=self.pos;self.pos+=len(x)
        self.nonzero_weights+=len(x);self.active_tiles+=1
        return [(a,(x.astype(np.int32)+1).astype('<i2'))]
    def finish(self):return []

class ActiveTests(unittest.TestCase):
    def test_changed_pcm_and_coordinates(self):
        r,w=os.pipe()
        try:
            s=AcousticReturn(Changed(),w);s.push(0,bytes(1024))
            self.assertEqual(os.read(r,1040),HEADER.pack(b'CWP1',512,0)+b'\x01\x00'*512)
            result=s.finish();self.assertEqual(result['changed_vs_raw'],512)
            self.assertNotIn('exact_pcm',result)
            with self.assertRaises(RuntimeError):s._consume([(0,np.zeros(1,dtype='<i2'))])
        finally:os.close(r);os.close(w)

    def test_active_opt_in_duplex(self):
        with tempfile.TemporaryDirectory() as d:
            child=Path(d)/'fake-native'
            child.write_text('#!/usr/bin/env python3\nimport os,struct,sys\n'
                'assert sys.argv[4:]==["--acoustic"]\n'
                'assert int(sys.argv[3])==os.getppid()\n'
                'for a in range(0,51200,512):\n'
                ' h=struct.pack("<4sIQ",b"CWP1",512,a)\n'
                ' os.write(1,h+bytes(1024))\n'
                ' got=b""\n'
                ' while len(got)<1040:\n  b=os.read(0,1040-len(got))\n  assert b\n  got+=b\n'
                ' assert got==h+b"\\x01\\x00"*512\n')
            child.chmod(0o700)
            result=run_foreground(child,'59',lambda:False,engine_factory=Changed,acoustic=True)
            self.assertEqual(result['changed_vs_raw'],51200)
            self.assertEqual(result['returned_to_pipe_frames'],51200)
            self.assertTrue(result['complete_session_verified'])
            self.assertFalse(Path('/proc',str(result['native_pid'])).exists())

if __name__=='__main__':unittest.main()
