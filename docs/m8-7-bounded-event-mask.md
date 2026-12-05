# M8.7c — bounded keyboard acoustic candidate masks

Operator reported the previous M8.7b suite green after
32b1da7b7ca823a2a35ab737bbbf33bdd2dbf0e9. Preserve the accepted hybrid
listening candidate and all earlier kernels.

## Contract
EventMaskStream consumes one causal transient evidence row (or explicit
None) per 48 samples. Caller supplies anonymous events on an externally
aligned sample clock and a monotonically advancing exclusive event
watermark. No hardware clock calibration or live watermark source is
implemented. Events older than a previously sealed watermark are
rejected; missing completeness at decision time gives a zero mask.
Only keyboard classes can generate candidates. Mouse events are
validated but not used for correction.

For event anchor c, inspect evidence watermarks t satisfying
c-576 < t <= c+576. Any missing or unknown required row vetoes
that candidate; a missing row for any overlapping candidate vetoes
the complete output block. If all rows are known, choose the largest
positive RMS, ties earliest. Define p=t-48 (start of selected 1 ms
frame, NOT an estimated physical impulse onset). Candidate support
[lo,hi) is the intersection of [c-576,c+6000) and [p-144,p+1680).
At integer sample x its weight is clip(min((x-lo)/144,
(hi-1-x)/384),0,1). Overlaps combine by maximum. Parameters are
experimental: 12 ms search radius, 3 ms rise, 35 ms tail from p,
8 ms fall. These are not the old adaptive tail model.

For output [a,b), event completeness requires W >= b+576.
Audio evidence must reach b+1152, sufficient for every required
search row of every possibly overlapping event. Thus regular
lookahead is 24 ms, first 1 ms block after 25 ms of evidence.
This is sample-grid scheduling, not measured physical latency.
At EOF the last pending blocks (at most 24 ms) are all unknown
and zero; any sub-millisecond PCM remainder must be dry at caller.
Unknown decisions are never revised. Masks are read-only arrays,
not permission to modify speech. Separate protective policy and
PCM join are still required. No audio output is modified here.

State is bounded: at most 162 evidence rows including newly
received row, 4096 pending keyboard anchors, watermark lead
at most 48000 samples relative to output cursor. Output is
caller-owned. No capture, device reads, input identity, logging,
background process, playback or routing.

## Verification
Local NumPy 2.3.5 / SciPy 1.17.0, seven new tests passed in
0.204 s. Local dependencies were transcriptions of the relevant
fusion clock arithmetic and transient detector, not a full checkout.
Arch imports the existing actual modules. Tested exact mask formula,
overlap maximum, missing-data veto, mouse bypass, schedule/EOF,
immutable prefix, late events, invalid input, bounded memory and
synthetic impulse through the causal detector with 137/512 chunks.
Aligned synthetic anchor 9600, positive watermark 9648: 1822
nonzero mask samples, first 9457, last 11278, peak 1.0; observed
162 cached rows. No physical speech or keyboard efficacy measured.

## Verify on Arch

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[567]_*.py' -v

Expected 56 tests (49 previous + 7 new), assuming unchanged suite.
Next: protective policy and causal C005 replacement, bounded PCM
join and same-source listening against raw and accepted hybrid.
Independent physical calibration and Super+C teardown remain gates
before live activation.
