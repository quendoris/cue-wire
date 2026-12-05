# M8.6c — sample-clock evidence fusion and event completeness

Operator confirmed 31 tests passed on Arch in 17.728 seconds after
ff6a0fb180373f70b0ab8673037a6a5465828a9e. Accepted modules unchanged.

## Contract

Fusion consumes preexisting anonymous event records (kind and integer
monotonic nanoseconds only) and acoustic evidence from M8.6a/b on the
240-sample grid. It does not read any device, capture data or modify PCM.
An event timestamp is converted by exact integer nearest-sample rounding
(ties to even), relative to a supplied origin at nominal 48000 Hz.
Physical clock drift, class-specific offsets and latency calibration
are not yet modeled. Never interpret this as measured acoustic alignment.

Each event has a nominal half-open window [anchor-576,anchor+6000)
(12 ms anticipation, 125 ms tail), inherited as experimental geometry
from M007 keyboard gating; applied here for both classes only as
a replay summary, not an authorized correction mask.

The caller must explicitly seal an exclusive anchor watermark W:
all events with anchor < W have arrived. Empty sealed batches are
valid. For frame [a,b) completeness requires W >= b+576. Otherwise
event status is unknown, not none. A late event below a previous
watermark is rejected. If a frame was resolved unknown before data
arrived, its result is never revised; subsequently supplied valid
events can affect later frames. Real capture would need a trustworthy
watermark source; this is a caller contract, not a proof of completeness.
No end-of-stream inference of future events or padding.

When complete, event status summarizes overlapping windows:
none, keyboard, mouse, mixed. It is a frame-level summary, never
a per-sample correction mask. Acoustic rows must match the frame end
exactly; missing rows remain None (including periodicity startup).
Any positive hold yields protect; all other cases yield unknown.
There is deliberately no speech-absent label or suppression permission.
Clock or evidence failure must not be treated as permission to modify PCM.

Pending event storage capped at 4096 records; maximum watermark
lead relative to resolved cursor is 48000 samples. Expired events
are removed. Invalid batch/row validation precedes state mutation.
No individual button/key IDs or extra fields are accepted.

## Local verification

Six tests passed in 0.724 s, including actual M8.6a/b module
integration (local Git blob hashes matched the remote accepted
sources), integer timestamp rounding even with large clock origins,
exclusive boundaries, sealed empty vs missing events, late-event
rejection, immutable decisions, mixed-class overlaps and expiry,
capacity, malformed records and closure.

## Arch

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56]_*.py' -v

Expected 37 tests (31 prior + 6 new); operator result pending.
Next: bounded join of the PCM blocks and finalized protective evidence,
per-sample event masks, explicit calibration and missing-data bypass,
then independent physical replay and timing/teardown validation.
No live activation, daemon, autostart, system settings changes,
recording or automatic playback.
