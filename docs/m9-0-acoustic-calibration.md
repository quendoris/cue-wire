# M9.0d — finite graph-labelled acoustic event calibration

## M9.0c acceptance
Operator supplied successful screenshot after 448c92a6dde7113bf0ac614e660da06fa1fad117.
1396 capture buffers, 1429504 mono PCM frames, 2792 input and sink
blocks, all counts agree. Zero short blocks, rejected buffers,
flagged chunks, rail samples, out-of-contract samples, graph breaks
or residual overflows. Peak magnitude 14276. One clock epoch, 1395
adjacent pairs. Graph and queue cycle times coincide. Epoch residual
range 61472000..52536368000 (ns*48000); maxima for lag 1..4:
651344000,1301920000,1950384000,2598320000, or approximately
13.57,27.12,40.63,54.13 us. Maximum accumulated residual approximately
1.095 ms or 52.536 nominal PCM samples. These are observations in one
finite session, not a guarantee of drift or physical sample timing.
No audio or individual timestamps committed.

## Calibration design
Separate foreground client, same explicit physical PipeWire source.
Select ONE keyboard evdev path manually, read-only/nonblocking,
request CLOCK_MONOTONIC for that file descriptor; no exclusive grab,
permission changes, persistent settings, background process or
automatic event-device discovery. EV_KEY value 0/1 maps to anonymous
release/press; ignore repeats. Never retain or print key codes, text,
device identifiers or event timestamp series. Kernel read buffer
is ephemeral. SYN_DROPPED, read error, nonmonotonic event sequence,
future timestamp, capacity limit or inconsistent graph timing stops
the experiment. Drain events at each capture callback and once at
normal end. Delivery lag is measured only, not a certified watermark.

Graph time labels the beginning of a received buffer by convention.
For each sample add its nominal intra-buffer displacement, rounded
down to integer ns. This is a graph-labelled feature coordinate, NOT
a physical ADC time. Only compare when graph rate 1/48000, tick step
matches PCM length, graph now equals buffer time, and graph size
matches chunk size. Retain one previous PCM value and the largest
absolute first difference in each 32-frame tile, earliest in ties.
Store at most 131072 feature records and 512 anonymous events in RAM
during finite run (5..60 seconds). No PCM waveform file or trace export.
The aggregate JSON is printed after disconnect. No DSP or playback.

Controlled test: silence except isolated keyboard clicks. Reject
events with neighbors closer than 300 ms or without full ±120 ms
feature search coverage. Strongest feature must be >=64 PCM LSB
difference and >=4 times the lower median feature magnitude in that
window. These are provisional heuristic settings, not calibrated
detection thresholds. Separate release and press; alternating
eligible-event ordinal split before scoring. Lower median training
offset = event time minus feature time. Holdout residual = event
minus selected feature minus fitted training offset. Report ranges
and number within ±12 ms, alongside weak/crowded/edge counts.
Selection uses the same fixed event-centered search on holdout;
not independently annotated ground truth and not proof of acoustic
correspondence or worst-case delay. No fit is applied to live DSP.
If weak, crowded, or holdout residuals large, improve calibration
rather than widen correction support. Aim for at least 5 accepted
train and 5 holdout per class as an initial exploratory target.

## Verification
Actual standalone calibration header compiled locally with
cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_CAL_SELFTEST.
Passed assertions for signed PCM first difference, exact local
label, nonmonotonic feature rejection, separate class offsets
(-10/+20 ms), held-out residual +3 ms, event ordering, crowded
events and edge rejection. Exact Git blob
b108317bcafc5d4f1415dda4bf2083d6de47acda matches local source.
PipeWire/evdev integration not compiled here (PipeWire headers
absent), no hardware experiment performed locally. Existing Python
suite and E unchanged; no new Python tests.

    cd /data/cue-wire
    git pull --ff-only
    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_CAL_SELFTEST tools/voice_m90_calibrate.h -o .audit/m9-native/cal-selftest
    .audit/m9-native/cal-selftest
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m90_pw_calibration.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-calibration

Resolve exact microphone serial from fresh pw-dump as before.
List keyboard paths with ls -l /dev/input/by-id/*-event-kbd
/dev/input/by-path/*-event-kbd (missing glob harmless). Explicitly
choose the physical keyboard; do not use sudo or modify permissions.
Run .audit/m9-native/pw-calibration "$serial" 45 "$keyboard".
Wait 2 seconds, then slowly press and release a normal key 15–20
times; hold ~0.5 s and pause ~0.5 s after release. Avoid auto-repeat
if possible (ignored by calibration), speech and other noise.
Do not type private information in this session. Leave final 2 s
quiet. Send aggregate JSON only, not a device dump or event trace.
If permission/clock request fails, stop and diagnose existing
access; no changes to access control. Super+C process-tree behavior
not yet verified, normal Ctrl+C/timer inherited. live_ready=false.


## First physical attempt — transport accepted, calibration pending

Operator supplied aggregate screenshot: ok=true, timed_out=true,
2108 buffers, 2158592 PCM frames, 4216 sink blocks; no rejected
buffers, graph breaks, range violations, or event fault. 67456
feature records, 53 anonymous transitions, 75 repeats ignored.
Event read lag 113397..21411380 ns, not a delivery guarantee.
Press: 26 crowded, zero isolated. Release: 25 crowded, one edge,
one isolated but weak. No train or holdout matches in either class;
no offset estimated. Transport works in this session, acoustic
calibration is not accepted. No raw event data or audio committed.
Repeat unchanged executable for 60 seconds with roughly 1 second
between press and release and between release and next press.
Use 20 isolated press/release pairs, initial/final quiet time,
no speech or other typing; auto-repeat is ignored. Do not relax
the isolation or feature thresholds based on this attempt.
