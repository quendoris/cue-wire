import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m91_terminal import physical_serial, run_foreground


class Identity:
    def __init__(self,*args,**kwargs):
        self.pos=0
        self.nonzero_weights=self.active_tiles=0
        self.spectrum=SimpleNamespace(analysis_count=0,synthesis_count=0)
    def push(self,x):
        a=self.pos;self.pos+=len(x)
        return [(a,x.copy())]
    def finish(self):return []


def fake(path, forever=False):
    path.write_text('#!/usr/bin/env python3\nimport os,struct,sys,signal,time\n'
        'assert sys.argv[2]=="0" and int(sys.argv[3])==os.getppid()\n'
        'signal.signal(signal.SIGINT,signal.SIG_IGN)\n'
        'signal.signal(signal.SIGTERM,signal.SIG_IGN)\n'
        'p=struct.pack("<4sIQ",b"CWP1",512,0)+bytes(1024)\n'
        'os.write(1,p)\ngot=b""\n'
        'while len(got)<len(p):\n b=os.read(0,len(p)-len(got))\n assert b\n got+=b\n'
        'assert got==p\n' + ('print("fake ready",file=sys.stderr,flush=True)\nwhile True: time.sleep(1)\n' if forever else ''))
    path.chmod(0o700)


class TerminalTests(unittest.TestCase):
    def test_explicit_node_not_client_and_no_fallback(self):
        p={'node.name':'alsa_input.test','media.class':'Audio/Source','object.serial':59}
        node={'type':'PipeWire:Interface:Node','info':{'props':p}}
        client={'type':'PipeWire:Interface:Client','info':{'props':dict(p,**{'object.serial':60})}}
        self.assertEqual(physical_serial([node,client],'alsa_input.test'),'59')
        for objects,name in [([client],'alsa_input.test'),([node,node],'alsa_input.test'),([node],'alsa_input.other'),([node],'default')]:
            with self.assertRaises(ValueError):physical_serial(objects,name)
        virtual={'type':'PipeWire:Interface:Node','info':{'props':dict(p,**{'node.virtual':True})}}
        with self.assertRaises(ValueError):physical_serial([virtual],'alsa_input.test')
        existing={'type':'PipeWire:Interface:Node','info':{'props':{'node.name':'cuewire-m91-e-source'}}}
        with self.assertRaises(RuntimeError):physical_serial([node,existing],'alsa_input.test')

    def test_normal_exit_and_prestart_stop(self):
        with tempfile.TemporaryDirectory() as d:
            child=Path(d)/'fake';fake(child)
            result=run_foreground(child,'59',lambda:False,engine_factory=Identity)
            self.assertTrue(result['exact_pcm'])
            self.assertEqual(result['input_samples'],512)
            self.assertFalse(Path('/proc',str(result['native_pid'])).exists())
            result=run_foreground(child,'59',lambda:True,engine_factory=Identity)
            self.assertFalse(result['native_started'])

    def test_sigint_group_and_parent_only_reap(self):
        here=Path(__file__).resolve().parent
        code=('import sys,signal,json; sys.path.insert(0,sys.argv[1]); '
              'from test_voice_m91_terminal import Identity,run_foreground; '
              'flag=[False]; signal.signal(signal.SIGINT,lambda *a:flag.__setitem__(0,True)); '
              'r=run_foreground(sys.argv[2],"59",lambda:flag[0],engine_factory=Identity); '
              'print(json.dumps(r),flush=True); sys.exit(130 if r["interrupted"] else 0)')
        for group in (False,True):
            with self.subTest(group=group), tempfile.TemporaryDirectory() as d:
                child=Path(d)/'fake';fake(child,True)
                proc=subprocess.Popen([sys.executable,'-c',code,str(here),str(child)],
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True,bufsize=0)
                pid=None
                try:
                    self.assertTrue(select.select([proc.stdout],[],[],5)[0])
                    line=proc.stdout.readline().decode()
                    pid=int(re.search(r'native_pid=(\d+)',line).group(1))
                    self.assertTrue(select.select([proc.stdout],[],[],5)[0])
                    self.assertEqual(proc.stdout.readline().strip(),b'fake ready')
                    if group:os.killpg(proc.pid,signal.SIGINT)
                    else:proc.send_signal(signal.SIGINT)
                    out,_=proc.communicate(timeout=5)
                    self.assertEqual(proc.returncode,130,out)
                    self.assertTrue(json.loads(out)['interrupted'])
                    self.assertFalse(Path('/proc',str(pid)).exists())
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid,signal.SIGKILL);proc.wait(timeout=2)
                    proc.stdout.close()


if __name__=='__main__':unittest.main()
