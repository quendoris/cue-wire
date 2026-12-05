# M8.8a — early HPSS scheduling and exact strong-profile audit

## Accepted physical baseline

Operator reported that D (M8.7g, after a1ba354a5cfb11f34612f8d7495bbaae5d8a5da6)
is a worthy result: keyboard not entirely removed, but noise suppression
sounds very good. Proceed to latency optimization rather than additional
gain tuning. D is the acoustic benchmark; the public constructor default
remains standard. No claim of independent recording or quantitative
speech/noise separation. No separate test-console output was supplied.

D physical replay: 2127872 samples (44.330667 s), 25.142233 s compute,
159816 base nonzero weights, 154701 changed vs raw, 151778 residual
changes vs base, zero base/residual overflow bypass and unsafe analysis
samples. Peak residual queue and weight tap 6144, pitch rows 29. Six
events after the final replay watermark. Scene changes vs A:
R2 42652/432050, R4 6455/288050, R5 48649/423657.
Scene changes vs C: 39152, 5979, 43818 respectively.
These counts do not measure attenuation. No private WAVs, event
timestamps, original report or private output hashes committed.

## Dependency optimization

Old BaseStream feeds raw PCM to incremental HPSS only when the weight
frame commits. HPSS actually needs raw samples alone. EarlyBaseTap
feeds each original 240-sample raw frame to HPSS on arrival, while
the original detector/weight branch runs on its unchanged clock.
Original mixer and HPSS math, gains, mask, holds and tail guards are
unchanged. The mixer receives finalized raw/weight pairs as before,
and asserts every emitted spectral block is covered by committed
weights. Same-process dependency overlap, not threads or multiprocessing.
The old CascadeStream remains available; EarlyCascadeStream is explicit
opt-in and replaces its initial base instance during construction.

Let n be a regular 240-aligned raw watermark. Finalized weight horizon
W=max(0,240*(floor((n-1152)/240)-1)); HPSS horizon H=n for early,
H=W for old. Emitted base samples E=max(0,512*floor((H-4352)/512)).
For regular pushes E<=W. Once E>=5888, the existing tail kernel can
emit its first block (E is a multiple of 512). Independent integer
model evaluated 10000 successive frame watermarks: no reference
ahead of committed weights. Old first base block 6480, early 5040.
Old first cascade block 12000 (250 ms), early 10560 (220 ms), difference
1440 samples = 30 ms = 12%. Regular mixer queue modeled peak 5088
vs 3648 sample positions; EOF drain may be larger and uses existing
capacity. This is an arithmetic schedule prediction, not a measured
hardware or software deadline. Caller arrival, transport and computation
excluded. No spectral context reduction yet.

Full-frame raw is submitted once. Partial EOF is fed only after all
preceding weights finalize, then normal spectral finish; short streams
retain existing dry fallback. Late/missing events retain original
decision policy. No new threads, capture, playback, audio routes or
system changes. Internal errors require discarding the instance.

## Verification pending on Arch

Five new regression tests compare both profiles, fragmentation,
first-output schedule, regular queue peak vs EOF, short/partial EOF,
long rolling watermarks and missing/mouse dry bypass. Integer schedule
model was executed locally; Python DSP integration suite and physical
audit have not been executed locally (no complete checkout or private
capture available). Expected 83 tests if the previous 78-test suite
is unchanged. Pattern now includes M8.8.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[5678]_*.py' -v

After green tests:

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m88_early_compare.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-strong-listening-001 \
      --out .audit/voice-aec/M8-early-equivalence-001

    cd .audit/voice-aec/M8-early-equivalence-001
    sha256sum -c SHA256SUMS

Both schedulers replay strong on the same full source; exact PCM16
equality is required across the entire recording, plus equality to
the three prior D scene WAVs. The audit checks source pins and local
D manifest/hash consistency before and after processing, not a separate
trusted signature. No WAV export; only private aggregate report and
checksum. No timing result promised before execution. Stop on any
mismatch, preserve old D and investigate. Next: reduce redundant
spectral output waiting by exact finite dependency analysis, then
assess latency/compute deadlines and fresh physical calibration.
Live event clock/watermark mapping, PipeWire integration and Super+C
teardown remain prerequisites for live use.
