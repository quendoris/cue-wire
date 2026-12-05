# M8.1 — deterministic PCM engine contract

M7.7c stationary diagnostics has been observed running on the operator's
real system. Freeze its rendering while building the signal path. The
existing v0.1 live supervisor, hotkeys, scope, and offline M6-007 remain
unchanged. This milestone introduces a side-effect-free engine only.

## Fixed frame contract

48 kHz aligned input frames: one mono voice sample (already processed
by the future voice stage), and left/right samples from ONE decoded cue.
Do not decode a cue twice or independently start the local/send copies.

- Four user gains in basis points (0..10000, linear amplitude).
  Initial experimental settings voice/local/send/master: 100/45/35/80%.
  All four ramp to an updated setting in 240 samples (5ms), and duplicate
  targets do not restart a ramp. These are not OS volume percentages.
- A constant validated per-track multiplier in [0,2] is applied to both
  music channels before branching. Local stereo is preserved.
- Send fold-down is (left+right)/2. Phase cancellation is real; do not
  replace the signed sum with magnitude or RMS addition.
- The voice and music send contributions are independently available
  after their user gains and master gain, before the common limiter.
  The f64 master-pre sum and the limiting multiplier are exposed.
  These values are not reconstructed from the output.
- Send and local have independent sample-peak safety state. Both local
  channels share one attenuation multiplier to preserve stereo balance.
  Ceiling is the exact binary fraction 7/8 (~ -1.16 dBFS). Instantaneous
  attack and release increments of 1/4800 per sample; bounded by the
  current required attenuation. Final f32 samples are explicitly
  bounded. Not a lookahead mastering limiter or a true-peak guarantee.
- All samples must be finite, and input/output lengths must agree.
  Validate the entire block before any output write or state mutation.
  No allocations in process(), no new dependency, no I/O, no wall
  clock dependency. Partition invariance assumes identical inputs and
  identical control/cue boundaries at the same sample indices.
- Cue stop passes zero music frames while retaining the voice path and
  the safety state. The limiter may still recover from prior overload;
  do not reset it abruptly. Transport-level click-free cue transitions
  are a later responsibility.

## Per-track normalization policy

normalization.rs consumes independently measured integrated LUFS and
true peak dBTP from the exact decoded source. It is NOT an ITU/EBU
measurement implementation.

Experimental target -20 LUFS, at most +6 dB boost, planned headroom
-3 dBTP. Applied dB = min(target - integrated, max boost,
headroom - measured true peak). The fixed multiplier preserves
relative dynamics before limiting. Nonfinite or out-of-contract
measurements are refused, not assigned a fictional loudness.
Some tracks cannot reach the target without violating peak headroom.
True-peak margin must be verified on the actual resampled/rendered
output; this plan alone does not guarantee true-peak safety or equal
perceived loudness of the mono send downmix.

## Verification

New Rust module tests (10 engine, 5 normalization) cover isolated
gains, stereo fold-down, cancellation, common track gain, sample
ceiling, independent limiter state, cue-stop continuity, exact
sample ramp, exact chunk partition invariance, transactional
errors and normalization bounds.

Run on Arch:
~~~sh
cargo test --locked --offline --lib mixer::engine::tests
cargo test --locked --offline --lib mixer::normalization::tests
cargo test --locked --offline
~~~

Rust compiler unavailable in assistant environment; these tests have
been written, NOT executed here. Independent Python arithmetic model
passed 100000 randomized static frame checks, 12321 integer loudness
policy grid checks and 240 ramp steps, seed 20261205. This does not
establish that the Rust implementation compiles or passes.

## Next integration gates

1. Single decoded cue stream, explicit 48 kHz frame clock, bounded
   buffering and resampling. Define underrun/overrun/EOF behavior and
   sample-accurate transition envelopes.
2. Exact PipeWire graph ownership and transport. Keep the accepted
   RAW path available until the experimental PCM path passes real
   routing, measured latency, XRUN, and scoped shutdown tests.
3. Expose actual requested/effective gains and measured PCM taps
   through explicit versioned control messages; old status stays
   compatible. Mixer reflects acknowledgments, not local guesses.
4. Validated loudness analyzer, cache bound to file hash and decoder
   settings. Explicit analysis only; no modification of original WAV.
5. Adapt M6-007 to a causal or bounded-lookahead voice stage. The
   accepted offline reference used future samples and must not be
   relabelled real-time. Compare delayed reference and streaming
   result on held-out speech/key clicks, including sustained vowels.
6. Only after these gates add colored Diagnostics overlays from
   sample-aligned contributions and actual output.

No live mixer gains, normalization, separate music telemetry, or M6 DSP
are enabled by M8.1. Do not change the active system defaults or write
new services or global hotkeys. Super+C and full session cleanup remain
mandatory physical acceptance gates for every live change.
