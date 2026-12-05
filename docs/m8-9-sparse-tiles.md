# M8.9d — exact on-demand spectral tiles

## M8.9c checkpoint

Operator supplied complete physical paced comparison after
a2c71cf3fe81d858ee99eb01bc3dabb57749a3e7. Entire 2127872-sample
recording and three accepted E scenes match, max 0 LSB. Shared/fixed
availability p50 49.832497/48.810313 ms, p95 71.290906/65.392601,
p99 161.109200/87.272059, max 268.436624/144.194753.
Service p50 6.170758/5.257598 ms. Deadline misses at 60/80/100/120 ms
725/343/204/161 vs 694/131/49/31 out of 8306 regular blocks.
No EOF misses. First output 50.473835/46.569455 ms. Same counters,
159816 nonzero weights, 154241 changed vs raw, no overflow or
unsafe analysis. Single sequential paced comparisons are not
controlled benchmarks or device deadlines. Separate regression
console not supplied. No private audio or raw report committed.

## Candidate

159816/2127872 = 7.51% of samples have nonzero finalized weights.
All other samples must retain raw PCM exactly. Do not infer the
same fraction of FFT work can be skipped: neighboring windows
contribute to active tiles.

SparseCompactStream retains the original BaseStream acoustic and
protective front end, CachedMaskStream, mixer and E gains. No
filter or window changes. The 256-sample output tile is evaluated
only after its finalized weights and spectral context are ready.
A tile with all zero weights goes through the original mixer with
zero reference, no spectral analysis/synthesis required. Otherwise
evaluate all overlapping synthesis frames in ascending index order,
including their reflected temporal median dependencies, with the
original float32 overlap-add, normalization and two PCM rounding
stages. Preserve the original unsafe-base residual bypass and PCM
overflow handling. Strict raw amplitude contract unchanged.
Analysis caches share HPSS/Tail frames by window length and frame
index; their window, hop and frequency median geometry is identical
in the frozen E specs. Synthesis caches remain branch-specific.

For a tile [a,b), window N, hop H=128, synthesis indices are
max(0,floor((a-N/2)/H)+1) through floor((b-1+N/2)/H), limited by
finite frame count at EOF. Each synthesis frame reads its centered
temporal neighborhood with the existing reflection rule. For
256-aligned regular tiles, 1408 future samples relative to b
suffice for all three branches. Retain 1536 raw history samples
relative to the next tile start. Pitch rows use the original latest
completed 240-sample evidence rule. No right reflection until EOF.
Existing mask readiness remains the limiting schedule. Keep regular
tile release schedule unchanged, including dry tiles. No new audio
delay reduction claimed. Sparse computation may concentrate work
at the start of active regions: deadline stability must be measured.

Bounds: 4096 raw samples and 64 cached analysis/synthesis entries,
with eviction after each tile; pitch retained in a finite window
relative to output cursor. Front/mixer bounds inherited. No worker
threads, device access or logging of event identities/times.
Old FixedCompactStream and E are unchanged. Internal errors require
discarding instance.

## Local checks

New sparse source Git blob 237b39a2b2ba0b9aa9420c5a0dbf9bb02aa57e9d
matches locally executed source. Isolated spectral experiment used
a transcription of CompactKernel analysis/synthesis/ready-drain
and FixedSTFT formula, with stubbed unrelated scheduler dependencies.
Five lengths 1024,1025,2049,12017,48017; all tiles, randomly selected
tiles and no requested tiles; varying pitch guards and partial EOF.
213900 reference sample values exactly equal (array_equal, not a
claim about all float bit patterns). Peak raw history 3424 samples,
cache 56 entries. In one 48017-sample experiment with 21 active tiles
out of 188, 425 analysis and 437 synthesis calls; continuous fixed
geometry requires 754 and 1131 respectively. All-active sparse case
754/1131, all-dry case zero/zero (excluding initialization probes).
The test used synthetic PCM and synthetic pitch, not physical
acoustic masks or real-time scheduling. No local full DSP test.
Five new regression methods in repository pending Arch.
Expected 115 tests if previous 110-test suite unchanged.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56789]_*.py' -v

Stop on any red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m89_sparse_audit.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-compact-listening-001 \
      --out .audit/voice-aec/M8-sparse-audit-001

    cd .audit/voice-aec/M8-sparse-audit-001
    sha256sum -c SHA256SUMS
    cat report.json

Exact full-recording paced fixed/sparse PCM and accepted E scene
comparison. Report analysis and synthesis counts, dry/active tiles,
cache/history peaks and deadline distributions. Both runs use the
same idealized already calibrated event availability. No playback,
WAV export, settings changes, resident tasks or persistent services.
Only aggregate private JSON and checksum. Actual hardware acquisition,
transport, live bounded queue/fallback and Super+C teardown remain
untested. If sparse peak costs are still high, investigate scheduling
active-tile dependencies ahead of their release and controlled
repeated measurements before selecting a live buffer.
