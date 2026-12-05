# M8.4a — explicit per-track loudness normalization

M8.3b physical listening accepted by operator: music now plays cleanly,
and four independent gain controls work. Voice continuity, measured
latency and XRUN/drift stress testing remain open. The accepted transport
and M6-007 offline reference are unchanged.

## Launch and inspect

~~~sh
cargo test --locked --offline
cargo test --locked --offline --bin cuewire loudness_live::tests -- --ignored
python3 -m unittest discover -s tests -p 'test_cuewire_session.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_console.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_diagnostics.py' -v
cargo build --release --locked --offline
python3 tools/cuewire_session.py --run --workspace --hotkeys --pcm --normalize
~~~

Normalization is strictly opt-in. Preserve the exact previous latency
parameter if used for M8.3b acceptance. With --normalize, the configured
slots are analyzed before any Rust audio transport starts, inside the
managed emergency scope after temporary hotkeys are installed. Super+C
can cancel this preflight. No analysis while playing and no auto restart.
The ordinary --pcm launch is unchanged.

From another terminal during a session:

~~~sh
target/release/cuewire ctl normalization
target/release/cuewire ctl normalization 4
target/release/cuewire ctl gains
~~~

The first query reports the active cue plan or library count, the second
reports a particular slot with measured I, estimated TP, applied gain,
boost/peak constraints and SHA-256. The command is also allowlisted for
the existing console. Diagnostics does not claim normalization is off
in an unknown live session.

## Measurement and gain policy

The strict WAV inspector, channel mapping and resampling options from
wav_stream are reused. FFmpeg ebur128 receives the same configured
48 kHz stereo float decode (mono duplicated as in playback). Read only
its final integrated loudness and true-peak summary; no per-frame log.
The estimator prints one decimal place. Add 0.1 dB to its reported
peak for conservative reporting margin, not a proof of estimator
accuracy or the true peak of the downstream signal.

M8.1 policy: target -20 LUFS, boost at most +6 dB, planned peak
headroom -3 dBTP. One constant gain for the entire track, upstream of
local/send gain branching. Preserve dynamics except existing cue fades
and safety limiting. Stereo loudness is not necessarily mono send
loudness, especially for out-of-phase channels. No live AGC.

The exact opened regular source file is hashed with SHA-256; pre/post
analysis identity is checked using device, inode, length, mtime/ctime
and nanoseconds. The actual decoder's opened descriptor is checked
against that stamp on every cue launch, without a costly live rehash.
No persistent cache, private audio or reports written; all session
plans remain in memory. This detects ordinary changes or replacement,
not an immutable snapshot or proof against concurrent file writes
during playback. Do not edit source files during a session.
No fixed external tool binary/version hash is enforced yet.

Per-file hash timeout 60s and analysis timeout 120s (each with bounded
kill grace). Silence, missing/invalid measurements, ambiguous -70 LUFS
gate, unsupported WAVs, clips shorter than 400ms, and analyzer errors
refuse normalized startup rather than assigning fabricated gain. Use
plain --pcm explicitly if needed; no automatic fallback. The current
whole-library preparation may be inconvenient with many long tracks;
a future verified private cache can improve startup.

## Verification

Three pure parser tests, one ignored FFmpeg integration test and one
CLI/parser test added. Rust was not compiled in assistant environment.
Independent actual FFmpeg 7.1-family tests on 2s synthetic 1kHz tones:
44.1 kHz mono, 48 kHz stereo, 96 kHz stereo, amplitudes 0.5 and 0.125.
All three configurations reported -6.0 and -18.1 LUFS; silence produced
the empty gate and nonfinite peak. Independent FFmpeg gain checks
with -14.0/-1.9 dB produced -20.0 LUFS on stereo tones. This is not
a full Rust transport test or a BS.1770 conformance certification.

Hardware acceptance: compare two tracks of markedly different source
loudness with identical Mixer gains; inspect applied plans and confirm
no new stutter, no automatic intra-track gain changes, no changes to
original files, and Super+C cleanup including interrupted analysis.
Peak-limited or boost-limited tracks may remain quieter than target.
Voice processing and separate live DSP telemetry are subsequent work.
