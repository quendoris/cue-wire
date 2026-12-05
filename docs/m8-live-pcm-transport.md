# M8.3a — experimental live PCM transport

M8.2b accepted by operator (all green, including requested decoder checks).
This is the first live integration of the M8 mixer and single WAV decoder.
The established RAW launch remains the default and fallback. No changes to
Hyprland files, default devices, M6 reference, or Diagnostics waveform.

## Run

Stop any previous CueWire session. In the repository:

~~~sh
git pull --ff-only
cargo test --locked --offline
python3 -m unittest discover -s tests -p 'test_cuewire_pcm_controls.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_workspace.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_session.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_console.py' -v
cargo build --release --locked --offline
python3 tools/cuewire_session.py --run --workspace --hotkeys --pcm
~~~

The experimental flag requires the managed workspace/hotkey scope.
Rust uses run-pcm rather than run. Initial gains are 100/45/35/80%
(voice/local/send/master), linear amplitude. These are not OS volumes.
Mixer UP/DOWN selects; LEFT/RIGHT changes a target by five percentage
points. Target is shown only after an acknowledged and validated report.
The preexisting status response remains unchanged for hotkeys/diagnostics.
An additional query exposes requested and instantaneous effective gains:

~~~sh
target/release/cuewire ctl gains
target/release/cuewire ctl gain local 0
target/release/cuewire ctl gain local 4500
~~~

Setters take basis points 0..10000. Effective gains ramp in 240 samples.
The report also contains the logical PCM clock and music queue underruns;
the latter are NOT a comprehensive PipeWire XRUN count.

## Transport and limits

One pw-record raw mono f32 input drives the existing M8 stream at 48 kHz.
One WAV decoder supplies both music branches. Two pw-play raw outputs
carry the Rust-computed mono mix and stereo local music. The existing
bridge publishes the virtual source. No direct RAW voice route or old
dual cue players are created in PCM mode. Voice DSP is still bypassed,
and track gain is unity; LUFS analysis and M6-007 are not enabled.

The exact mic, mix and monitor target serials are resolved before opening
streams. A read-only Python graph verifier checks node identities and
incoming/outgoing links before forwarding real PCM, then approximately
every two seconds. Mix may have only the owned send stream as input.
The checks are snapshots of node-level links, not atomic port/channel
or actual signal verification. A changed graph or verifier failure stops
the transport; detection is not instantaneous. Stream properties request
no fallback/reconnect/move and unity stream volume.

Each capture/send/local OS pipe is required to have 4096-byte capacity
on Linux; a failed resize refuses startup. Nonblocking I/O, one pending
block of up to 240 frames, partial byte handling, bounded polling work.
No next block until both outputs accept the preceding block. If capture
or either output makes no progress for 750ms the experiment stops.
No unbounded application queue, no intentional sample skipping in this
adapter. A stalled stream may nevertheless incur lower-level XRUNs or
drops before detection. FFmpeg/internal PipeWire buffers are separate.
An idle/unconsumed virtual source may not keep a usable clock; test
with a real consumer if necessary. Independently clocked devices may
drift. Native libpipewire with explicit timing and drift management is
the next option if this transport does not meet quality targets.

All processes remain in the existing managed scope. Owned processes
have Drop cleanup; graph probe children have Linux parent-death kill.
Abnormal engine exit closes experimental UI and requests marked scope
cleanup even if Rust destructors did not run. Super+C remains the outer
emergency path. No new resident services or persistent PCM records.
Failure messages are bounded on display; no automatic restart.

## Acceptance on hardware

1. Start in PCM mode and inspect Mixer. Four reported gain values, no
   N/A; logical clock grows. If startup fails, retain the exact error.
2. Open Diagnostics via meters on; speak, then play cue 4, then stop.
   Verify actual virtual output changes and voice survives cue stop.
3. Use a cue at moderate level. Local=0 must mute the local music
   without suppressing the virtual music. Send=0 must remove direct
   music from the virtual output without muting local playback;
   acoustic leakage from speakers can still enter the physical mic.
   Voice=0 and master=0 must affect their intended routes only.
   Restore targets before the next trial. Master=0 must leave local
   playback unaffected. Do not infer remote game audio from the UI.
4. Watch clock and queue underruns during a sustained run; inspect
   pw-top for actual XRUNs and measure latency separately. Use
   headphones for clean branch-isolation tests.
5. Exercise normal exit and Super+C; verify zero temporary bindings
   and no owned nodes/processes; relaunch. Do not accept failures as
   valid real-time behavior.

If anything fails, end the experiment and use the exact old launch
without --pcm. There is no automatic switch to RAW.

New synthetic tests: three transport tests in src/pcm_live.rs, one
Rust CLI/protocol test, four Python graph/control tests. They have
been committed but not executed in the assistant environment
(no Rust compiler or live PipeWire instance). Real latency, stability,
signal routing, gain isolation and cleanup must be verified on Arch.


## M8.3b — bounded transport timing experiment

Operator reports all four gains, NumPad and emergency cleanup working
(8/10 hardware checks). Local music is audibly intermittent/distorted;
voice continuity and audio stability are NOT accepted. A gain report
showed clock=1246208 and underruns=0. The latter counts cue queue
starvation only, not transport or graph deadline misses.

M8.3b changes only the transport: pw-record/pw-play are exec-launched
through coreutils stdbuf -i0 -o0, and pipe capacity is requested at
16384 bytes with an explicitly accepted 8192..16384-byte range. Actual
capacity is verified by F_GETPIPE_SZ. Failure outside the range refuses
startup. The capacity is not end-to-end latency. pw-cat 1.6.9 uses
fread/fwrite in its raw processing path; removing additional stdio
buffering may reduce burstiness but does not make blocking reads
deadline-safe or solve independent device clock drift.

No gain/DSP/default changes, new resident process, or silent fallback.
Repeat the same 25ms run first; then compare a separate 50ms run if
needed. Use pw-top -b -n 5 while the cue is playing, inspect ERR changes
and driver QUANT/RATE, not just the cue underrun field. A zero ERR
counter does not prove PCM fidelity. If stutter remains, prioritize a
native callback transport with bounded rings and explicit clock/drift
handling instead of indefinite pipe enlargement.

The Rust command construction regression now covers stdbuf for both
capture and playback. Physical continuity, latency and cleanup still
need retesting. This patch has not been compiled on Arch yet.
