# M8.5b — conditional streaming long-tail spectral reference

## Baseline

M8.5a: operator reported all six tests passed (3.458 s), at commit
`dec7a834588f3d3a43dc28d08faea55b5fab87f0` on
`feature/m7-terminal-interface`. Preserve the frozen M6-007 sources and
working live audio path unchanged. No recording, devices, events, routing,
background service, or private data is introduced.

## Contract and geometry

The long reference uses 2048-point Hann STFT, hop 256, temporal median
27 frames, frequency median 21 bins, and unchanged M6-007 spectral weights.
Its conservative dependency radius is 2048/2 + 13*256 + 2048/2 = 5376
samples (112 ms). This bound applies to the residual with **externally final
frame guards**, not to computation of guards from the original microphone.
The frozen forward/backward IIR pitch estimator is not finite-support.

Frame j has global center j*256. A guard row contains pitch in Hz,
confidence (0/1), and recognized voice (0/1). Guards are supplied once,
in order, for centers in [old_received,new_received) with each push of
0..512 samples. `finish` accepts one additional row at ceil(N/256)*256
(the frozen padded terminal frame). Invalid input/guard validation occurs
before input state mutation. This is a numerical kernel, not an asynchronous
guard scheduler. No interpolation or provisional future guard is assumed.

Regular output blocks are 512 samples, indexed by absolute start; a final
partial block is allowed only at EOF. First output needs 5888 received
samples (122.667 ms); chunk arrival may add up to 511 samples plus compute
and transport time. Global frame alignment is maintained. For a local
artificial right boundary, the final guard is an unvoiced placeholder;
its synthesis window cannot reach the retained output, and the temporal
median depends on amplitudes, not on guard decisions. At true EOF the
supplied terminal guard is used with frozen padding/reflection semantics.

Owned residual buffer is bounded by 11776 float32 samples (46 KiB),
plus up to 46 guard rows of three float64 values (1104 bytes). Temporary
FFT/median arrays and returned outputs are excluded. No duration-dependent
history is retained. This does not establish an end-to-end latency or
real-time CPU guarantee.

## Reproduction evidence

Local environment: NumPy 2.3.5 / SciPy 1.17.0, OPENBLAS_NUM_THREADS=1.
Five test methods passed in 6.595 s using a temporary local transcription
of the two relevant frozen functions for the independent reference check;
this temporary source is NOT included in the patch. Run the same test
against the original frozen module in the Arch checkout before accepting.
Six lengths by two fragmentation sizes, impulses, silence, immutable
emitted prefix, malformed guard input, and guarded frozen spectral math
were checked with exact array equality (no numerical tolerance).
A separate 48000-sample random replay with 512-sample chunks: exact match,
max absolute difference 0.0, 11520 residual samples (45 KiB) and 45 guard
rows observed; one timing run took 2.921 s. Not a benchmark distribution,
not real-time capable on the tested environment at that observed speed.

    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover \
        -s tests -p 'test_voice_m85_*_stream.py' -v

Expected 11 tests (6 existing + 5 new). Actual Arch result pending.

## Next steps

Explore incremental STFT/median/overlap-add with exact reference tests;
finite HPSS kernel, causal/finite-context voice protection (separate model
from frozen IIR), synchronization of anonymous sample-clock metadata and
PCM16 off-event identity. Independent physical evaluation, CPU/deadline
measurements and Super+C teardown are required before live activation.
