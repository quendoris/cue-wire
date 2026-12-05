# M8.5c — incremental spectral analysis and overlap-add

## Accepted baseline

Operator confirmed all 11 M8.5a/b tests on Arch (9.007 s),
after pulling fdb8045638364fbedeee093e4f5822370dc8ae6c.
Do not edit frozen M6-007 or the accepted a/b numerical references.

## Numerical contract

IncrementalStream('attack'|'tail') keeps the a/b block schedule,
global frame lattice, zero padding at true endpoints, reflected temporal
median, spectral weights and external final tail guard contract.
Each analysis frame (FFT, amplitude, frequency median) is evaluated once,
and each synthesis frame (temporal median, mask, inverse FFT, overlap-add)
once. Frame count for a finite input of N samples is ceil(N/hop)+1.
The temporal median is recomputed for each new center using the cached
amplitudes, not an incremental order-statistics data structure.
Synthesis adds frames in ascending order to float32 accumulators,
preserving frozen SciPy addition and normalization order.
Keep padded=True even for one complete analysis window: the SciPy 1.17
padding path promotes intermediate inputs and affects exact results.
An exploratory padded=False implementation failed exactness and was rejected.

Storage: bounded sample arrays and indexed frame cache (not a preallocated
ring buffer yet). At most 2*radius+1 cached frames, each containing a
complex64 spectrum and two float32 vectors. The input sample buffer is
bounded by window+512. Output and guard cache bounds are tested.
Temporary arrays, Python overhead, and caller-owned outputs are separate.
No duration-dependent signal history is retained.

## Local experiment

NumPy 2.3.5 / SciPy 1.17.0, OPENBLAS_NUM_THREADS=1.
Five test methods passed in 2.576 s; 36 exact fragmentation/length
combinations, plus silence, tone/impulse boundaries, prefix invariance,
frame counters, storage bounds, invalid inputs and EOF.
Local short_reference was a transcription of the accepted M8.5a kernel;
long_reference and TailStream were taken from the previous M8.5b patch.
Arch tests import the actual accepted source files.

Same 48000-sample random fixture per kernel, 512-sample input chunks,
one exploratory timing run including collection and EOF:

| Kernel | Incremental seconds | Analysis/synthesis frames | Peak input samples | Peak cached frames | Peak output accumulator samples | Peak guard rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Attack | 0.1519 | 376 / 376 | 896 | 25 | 2688 | 0 |
| Tail | 0.1607 | 189 / 189 | 2304 | 27 | 6656 | 18 |

Old M8.5b TailStream on the same tail fixture: 2.9328 s.
Exact equality for both incremental kernels vs offline reference, and
for incremental vs old TailStream. Tail speed ratio approximately 18.25x.
No epsilon tolerance. This is numerical array equality, not a universal
bit-pattern or cross-version proof. No latency improvement claimed:
first regular output still needs 2560/5888 samples respectively.
Single-run throughput is not a deadline distribution, hardware guarantee,
or measured end-to-end live latency.

## Verify on Arch

    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover \
      -s tests -p 'test_voice_m85_*_stream.py' -v

Expected 16 tests; Arch result pending.
No private audio, event capture, live routing, or settings changes.
Next: finite HPSS/C006 dependencies, then causal protection model,
synchronization and exact off-event PCM16 mix. Real-time resource
and teardown validation remain required before any live activation.
