# M8.2a — single decoded cue stream and deterministic scheduler

The operator reported M8.1 tests green on Arch. The current RAW live
transport remains unchanged. This stage is a pure Rust boundary for the
future real-time transport, not a second active audio engine.

## Stream contract

One producer supplies finite, interleaved stereo f32 frames at 48 kHz.
One consumer supplies aligned mono voice samples (processed or RAW).
For each voice sample, the scheduler consumes at most one music frame
and calls the M8.1 engine once. The same music frame and track gain feed
both local stereo and virtual mono send. No separate decoder clocks.

| Quantity | Frames | At 48 kHz |
|---|---:|---:|
| Maximum queued music | 4800 | 100 ms |
| Initial/recovery prefill | 960 | 20 ms |
| Transition ramp | 240 | 5 ms |
| Maximum render call | 960 | 20 ms |

The queue logically holds at most 38,400 bytes of stereo f32 payload,
excluding allocator metadata/capacity rounding, stack buffers and
external transport queues. It is not a measured end-to-end latency.

Producer backpressure is explicit: an over-capacity push fails in full,
never overwrites old frames. Invalid samples and invalid voice blocks
are rejected before mutation. A monotone ticket identifies a cue
generation within a Stream; stop/replacement rejects late pushes and EOF
from the old generation. Tickets are not cross-process authentication.

The consumer clock advances once for every valid voice frame even during
music silence, prefill, EOF or starvation. Counters saturate at u64::MAX.
The actual transport must still provide a clock, detect missing voice
frames and report sink underruns/overruns independently.

## Transitions

- Play: wait for prefill (or explicit EOF for a short track), then ramp
  music in over 240 source frames. Voice does not wait.
- Stop/replacement: discard queued old music, invalidate old ticket.
  Fade the last emitted music sample to zero over 240 output frames.
  Preserve its original track gain. New music may prefill while fading
  but starts only after the old tail. Repeated stop does not restart it.
- Underrun: if a playing cue runs out before EOF, count one event,
  perform the same bounded held-sample fade and resume after prefill.
  No wall-clock catch-up or silently skipped source frames.
- EOF known before final sample: fade the last up-to-240 queued source
  frames, last sample zero. Short clips combine attack/release by taking
  the smaller factor. Late EOF after rendering the last frame uses a
  bounded held-sample fade. A starvation detected before EOF is received
  is still a starvation: the scheduler cannot predict decoder success.
- A held-sample transition is an intentional synthetic fade, not
  decoded track content. It avoids abrupt zero steps for a bounded
  period, but does not guarantee inaudible transitions. Listen and
  measure DC/transient energy before production acceptance.
- The voice component remains independent; the shared send limiter can
  still alter the final voice amplitude during overload/recovery.

## Incremental PCM boundary

pcm_stream.rs consumes explicit f32le stereo byte streams only.
It retains at most seven incomplete bytes, parses left/right in order,
and refuses NaN/Inf. A feed is atomic, including its incomplete prefix.
read_budget gives a conservative maximum pipe read; zero requests
backpressure. Maximum input chunk is 7680 bytes (960 stereo frames).
Incomplete frames at successful decoder EOF are errors, not padded.

This is a byte decoder, not a WAV parser or resampler. The next adapter
must pin a real decoder's channel layout/sample format/rate, explicitly
handle mono/stereo sources and 44.1 kHz conversion, validate successful
EOF, kill/wait the owned decoder on stop, and bound all OS pipe queues.
No need to copy or normalize the original music files on disk.

## Verification

10 stream tests and 6 incremental PCM tests cover exact partition
invariance, mono/stereo sharing, capacity and atomic rejection, stale
tickets, prefill, held-sample stop/replacement, underrun/recovery,
short/empty/late EOF, invalid voice, fragmented byte input, endian
order, read budget and partial-frame rejection.

Run on the operator's Arch:
~~~sh
cargo test --locked --offline --lib mixer::stream::tests
cargo test --locked --offline --lib mixer::pcm_stream::tests
cargo test --locked --offline
~~~

Rust compiler unavailable in the assistant container. These new Rust
tests are committed but not executed there. No claim of real-time
performance, true-peak compliance, hardware latency or live gain
support. Next stage: explicit decoder/resampler adapter, then scoped
PipeWire transport and versioned gain/telemetry protocol. Preserve
Super+C ownership/cleanup and the working RAW baseline throughout.
