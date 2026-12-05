# M8.8b — exact spectral readiness and 256-sample blocks

## M8.8a physical acceptance
Operator supplied screenshot of successful M8.8a equivalence audit on
2026-12-05, after ff7a9dd7339aa7cff3464120dbce1e56a9237ce7.
Full recording 2127872 samples, zero changed samples, max delta 0 LSB;
all three previously accepted D scenes exactly matched.
Old compute 25.044247795944102 s, early 24.178064827923663 s;
weight tap peak 6144 -> 4608, pitch rows 29 -> 23, residual queue
6144 unchanged. 159816 nonzero base weights, 154701 changed vs raw,
151778 residual changes, no overflow bypass or unsafe analysis.
Timing is one offline replay, not deadline evidence. First-output
12000/10560 in the report are model values, not observed timestamps.
Separate regression console not supplied. No private audio or
individual event information committed.

## New scheduler
ReadyKernel inherits the exact analysis/synthesis methods, filters,
reflection, FFT scaling, guard validation and EOF handling. Only
draining is changed. After S synthesis frames, the next unsynthesized
frame starts at S*hop-window/2. Every sample strictly before this
coordinate is finalized, since later frames have no support there.
Emit full 256-sample regular blocks from that prefix, keeping the
original float32 accumulation and normalization operations. At EOF,
finish all synthesis frames before draining the real sample count.
Do not assume Hann endpoint zeros to further reduce the bound.

ReadyCascadeStream inherits the accepted early scheduler and
substitutes ReadyKernel for HPSS/Attack/Tail. Same mask, weights,
profile, guard rules and overflow policy. Normal blocks now have 256
samples, final block may be shorter; inherited short dry shortcut
(<2048 samples) may emit 512. Caller must accept variable blocks
<=512; output samples remain contiguous. No modification to previous
kernels or default cascade, no new OS threads or device access.

## Integer model
For a kernel with N=window, H=hop, r=radius and input watermark n,
complete analysis count A=max(0,floor((n-N/2)/H)+1).
Complete synthesis count S=max(0,A-r). Finalized prefix
F=min(n,max(0,S*H-N/2)). Regular emitted count is
256*floor(F/256). On the shared 256-aligned grid the HPSS dependency
is 4096 samples beyond block end, Tail 5120; original conservative
contexts were 4352 and 5376. Attack is shorter and its matching
references are available before Tail.

Independent Python integer schedule model executed 10000 consecutive
240-aligned raw frame watermarks. At each watermark, base output
did not exceed finalized weight horizon. Predicted first base block
5040 -> 4560, first cascade block 10560 -> 9600 (220 -> 200 ms).
The new first block contains 256 samples, not 512. On the same model
the first 512 samples of ready output become available at 9840
(205 ms). These are dependency bounds with immediate computation,
not real live latency. Physical compute and queue peaks pending.

## Verification
Five new regression methods cover exact floating-point spectral
outputs for all three kernels, exact cascade PCM both profiles and
137/512 chunk sizes, one-sample first-block schedule, short/partial
EOF, and long replay with rolling event watermarks. Only arithmetic
model executed here; the new integration tests and physical audit
are pending on Arch. No claim they passed. Prior accepted D is
unchanged and the new scheduler is opt-in.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[5678]_*.py' -v

Expected 88 tests if previous 83-test suite unchanged. Stop on red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m88_ready_compare.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-strong-listening-001 \
      --out .audit/voice-aec/M8-ready-equivalence-001

    cd .audit/voice-aec/M8-ready-equivalence-001
    sha256sum -c SHA256SUMS

Full-recording exact early/ready comparison plus all three D scenes.
Only private aggregate JSON and checksum exported, not WAV. Next
investigate smaller finalization tiles or localized dependency
shortcuts; substantial further reduction likely requires a new
spectral model and independent listening. Deadline, live clock
mapping, PipeWire integration and Super+C teardown still pending.
