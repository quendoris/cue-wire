"""Nonmusical impulse fixtures, fragmented packets, and worker resynchronization."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from voice_m91_terminal import run_foreground
from voice_m91_shadow import HEADER,PacketDecoder
from voice_m92_active_return import AcousticReturn


class Identity:
    def __init__(self):
        self.cursor=self.nonzero_weights=self.active_tiles=0

    def push(self,x):
        assert np.max(np.abs(x.astype(np.int32)))<=32112
        pos=self.cursor
        self.cursor+=len(x)
        return [(pos,x.copy())]

    def finish(self):
        return []


class AcousticPressure(unittest.TestCase):
    def test_analysis_is_bounded_and_original_peaks_survive(self):
        data=np.array([-32768,-32113,-32112,0,32112,32113,32767],dtype='<i2').tobytes()
        packets=[]
        s=AcousticReturn(Identity(),-1)
        with patch.object(s,"send",side_effect=lambda p:packets.append(p) or True):
            s.push(0,data)
        self.assertEqual(packets,[HEADER.pack(b'CWP1',7,0)+data])
        self.assertEqual(s.finish()['peak_bypass_samples'],4)

    def test_minimum_reset_header_and_strict_validation(self):
        p=HEADER.pack(b'CWR1',0,4000)
        with self.assertRaises(RuntimeError):PacketDecoder().feed(p)
        d=PacketDecoder(acoustic=True)
        self.assertEqual(d.feed(p[:7]),[])
        self.assertEqual(d.feed(p[7:]),[(4000,None)])
        for bad in (p,HEADER.pack(b'CWR1',1,4200),HEADER.pack(b'CWP1',1,4200)):
            d=PacketDecoder(acoustic=True)
            d.feed(p)
            with self.assertRaises(RuntimeError):d.feed(bad)

    def test_blocked_return_retries_same_packet(self):
        s=AcousticReturn(Identity(),-1)
        with patch("voice_m92_active_return.os.write",side_effect=[BlockingIOError(),3]) as send, \
             patch("voice_m92_active_return.select.select"):
            self.assertTrue(s.send(b'abc'))
            self.assertEqual(send.call_args_list[0],send.call_args_list[1])
            self.assertEqual(s.pressure,1)

    def test_duplex_echo_and_absolute_coordinates(self):
        with tempfile.TemporaryDirectory() as d:
            child=Path(d)/'fake-native'
            child.write_text("""#!/usr/bin/env python3
import os,struct
for magic,n,a in [(b'CWP1',512,0),(b'CWR1',0,12000),(b'CWP1',256,12000),(b'CWP1',512,12256)]:
    data=struct.pack('<4sIQ',magic,n,a)+bytes(2*n)
    os.write(1,data)
    result=b''
    while len(result)<len(data):
        b=os.read(0,len(data)-len(result))
        assert b
        result+=b
    assert result==data
""")
            child.chmod(0o700)
            r=run_foreground(child,'59',lambda:False,engine_factory=Identity,acoustic=True)
            self.assertEqual(r['acoustic_resyncs'],1)
            self.assertEqual(r['returned_to_pipe_frames'],1280)
            self.assertFalse(r['complete_session_verified'])

    def test_real_acoustic_engine_handles_full_scale_impulses(self):
        from voice_m92_acoustic_preview import AcousticE
        s=AcousticReturn(AcousticE(),-1)
        with patch.object(s,'send',return_value=True):
            for a in range(0,24576,256):
                x=np.zeros(256,dtype='<i2')
                if a%4096==0:x[:2]=[-32768,32767]
                s.push(a,x.tobytes())
            self.assertEqual(s.finish()['peak_bypass_samples'],12)


if __name__=="__main__":unittest.main()
