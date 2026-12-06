# M9.1a — real native PCM into the existing E engine (dry shadow)

## M9.0f checkpoint and decision
Operator supplied successful sensitivity selftest and physical report:
2811 buffers of 1024 frames, 2878464 PCM frames, 5622 sink blocks,
33 anonymous events, 410 ignored repeats, no graph breaks or event
fault. Four predeclared thresholds 64/4,32/4,16/4,32/6 gave
press 2/14,2/14,2/14,1/14 and release 9/14,9/14,9/14,7/14
within +/-12 ms of the frozen offsets, counting weak events in
denominators. Shifted controls: zero strong and zero within
tolerance in 2 release and 14 press windows for all four rules.
Small controls are not proof of false-positive immunity. Reducing
the absolute floor did not help this run. Physical clock calibration
not accepted. Operator explicitly elects to stop tuning for one
keyboard and proceed toward a working low-latency application.
Retain existing E and the experimental calibration code, but no
automatic use of those offsets or fabricated event completeness.
50 ms is a target, not achieved physical end-to-end delay; current
graph quantum is 1024/48000 s and prior paced E trials used 80 ms
provisional playout budget.

## Real PCM integration
New native capture executable is derived from accepted M9.0c.
Same explicit source, mono PCM16 LE, 48 kHz, finite 5..60 seconds.
Instead of discard sink, send <=512 frames in each binary packet:
4-byte ASCII CWP1, uint32 LE count, uint64 LE absolute start, raw
PCM bytes. Each packet <=1040 bytes, one nonblocking write to
anonymous pipe, verify PIPE_BUF and FIFO type. Full pipe, short
write, timing discontinuity, invalid PCM chunk or count mismatch
is an error; no waiting, silent dropping, replay or fabricated PCM.
Native aggregate JSON goes to stderr, PCM only through pipe.
Supervisor requests and verifies <=8192-byte kernel pipe capacity.
Reader consumes <=4096 bytes per read; incomplete packet bounded
by 1039 bytes. No raw audio files or output audio device. Actual
native capture owns PipeWire only; foreground Python owns E.
No keyboard device is opened. Do not call advance at all; the
event watermark remains unsealed. Therefore correction is not
authorized and E must preserve every input PCM sample exactly.
Bound the independent comparison buffer to 8192 PCM samples;
require exact byte equality, contiguous coordinates, complete
EOF and zero nonzero weights/active tiles/spectral computations.
Compatibility initialization probes excluded from those counters.
Unsafe input amplitude (abs>=32113) stops diagnostic; live bypass
for that case not yet implemented. Report aggregate counts and
service times, not PCM, timestamps or a device latency estimate.

Lifecycle: subprocess is in supervisor's existing process group,
no new session, no shell. Native requires the expected supervisor
PID, sets Linux PR_SET_PDEATHSIG=SIGKILL and rechecks parent PID
before connecting to PipeWire. Parent closes/reaps child on normal
or exception paths; kill on outstanding child at teardown. Native
finite timer and alarm retained. Parent checks its time budget
between reads; does not preempt a hung Python DSP call. Super+C
behavior and actual native parent-death cleanup still require
hardware testing. No persistent routes, services, permissions
or default-device changes; temporary capture link only.

## Verification
Five standalone Python unittest methods passed locally (1.796 s):
packet fragmentation from one-byte reads to 4096 bytes, invalid
headers/duplicates/truncated EOF, lagged output, exact dry equality,
amplitude and capacity rejection, and real Linux pipe integration
with a fake capture subprocess and identity engine, including child
failure. These are not tests of actual PipeWire or real E. Local
files match Git blobs 5f98f6845e2dad811b6a1b0dc136914cfbc7ecea
and 0a3cc68cc4c9b2efdf9a3903b99cae9c935f9db4. Native translation
unit not compiled locally because development headers absent.
Full DSP integration pending Arch.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m91_shadow.py' -v
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m91_pw_capture.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-capture
    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m91_shadow.py --capture .audit/m9-native/pw-capture --serial "$serial" --seconds 30

Resolve serial from fresh registry if necessary. Normal speech and
typing allowed, no private text capture because evdev not opened.
Only aggregate JSON (native on stderr, supervisor on stdout) is
printed. Next: independent live output ownership and virtual
source in dry mode, measured transport latency and teardown;
only later consider optional approximate keyboard correction with
explicit limits, no requirement to optimize against one keyboard.
live_ready=false.
