# M7.7a — live PCM measurement (first instrumented audio path)

Operator acceptance of M7.6: NumPad 4 works outside the terminal,
repeat toggles off, held modifiers work, the Mixer reflects cue state,
Super+C ends the session, temporary registrations return to zero,
and relaunch works. The operator also reports decimal stops music.
Whether the microphone remains audible after decimal is NOT yet
established. The screenshot shows zero registrations followed by a
new active scope with 23 registrations.

## Use
Stop the current managed session, update and run:
```sh
python3 -m unittest discover -s tests -p 'test_cuewire_meters.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_workspace.py' -v
python3 tools/cuewire_session.py --run --workspace --hotkeys
```
In the existing command dock enter:
```text
meters on
```
Esc collapses the dock. Mixer displays live red physical RAW input,
blue independent music-send (currently N/A), and green actual
CueWire virtual-source PCM. Digits/decimal and global hotkeys
retain their existing actions. Enter meters off or switch away
from Mixer to close both capture processes.

## Measurement contract
- Explicit activation only, connected managed scope only.
- Exact Audio/Source names resolved to unique object.serial values
  through pw-dump, checked against actual incoming graph links at
  startup and every 2 seconds. Refuse default fallback and moves.
- pw-record streams mono f32 at 48kHz to anonymous local pipes.
  No WAV, PCM files, network, persistent history, monitoring playback,
  audio route setters or changes to system default devices.
- Nonblocking pipe reads, 4800-sample windows (100ms). Display RMS
  and sample peak in dBFS, count samples with abs(x)>=1, mark no
  fresh PCM after 750ms. Not a true-peak or LUFS meter, not a
  measurement of latency or independent synchronized channels.
- Graph validation is a bounded foreground query; it can delay
  rendering (up to 800ms per dump). No real-time scheduling claim.
- Capture itself adds consumers to the graph, so it may keep sources
  active; this is an explicit observation, not a passive graph-only
  inspection. No audible self-monitoring is added.
- Both capture children belong to the existing managed cgroup.
  Normal close kills/waits only owned children; Super+C kills the
  entire scope. Verify cleanup on actual hardware.

## Why the blue music meter and gains are not yet implemented
The current Rust v0.1 supervisor launches pw-loopback and two pw-play
processes; there is no independent sample access to the music-send
branch, nor to a processed voice branch. Mixed PCM cannot be
decomposed by subtracting RMS magnitudes: cross terms and different
buffer timing make that invalid. The physical source is not M6-007
output. Never display a fictitious number for these channels.

Next: expose separate voice, music-send, music-local and master
stages, measure real PCM at their outputs and make gain changes
acknowledged by the engine. Then connect causal M6 DSP and meter its
output separately from RAW. A stable measured signal after decimal,
with speech and no cue, establishes the pending voice continuity
test at the virtual-source capture point, not at a remote game.

## Physical test matrix
1. Quiet room, no cue: measure microphone noise floor and output.
2. Speak with no cue: both red and green should respond.
3. Start cue 4, remain silent: green should respond to cue. Raw
   mic may also pick up the loudspeakers acoustically.
4. Speak while cue plays: output reflects the actual combined PCM.
5. Press decimal then speak: cue state none; green speech response
   confirms the virtual source remains live.
6. Stop meters, verify capture nodes disappear. Repeat with Super+C.

The 10 new synthetic tests are committed, not yet executed on the
operator's Arch. Physical PipeWire negotiation and capture link
verification are pending. No independent live gains are claimed.
