# M9.4 — acoustic F in the existing workspace and independent loudness

Operator accepted M9.3 library/gesture workflow and requested full
workspace integration of the previously heard F, louder local playback,
and a future interactive binding editor. The editor design is intentionally
not implemented here: operator wants to describe their own interaction.

## Loudness policy
Previous shared normalized track target -20 LUFS, local startup gain
45% (-6.94 dB). An earlier music measurement was -8.3 LUFS / +1.3 dBTP;
track identity not established for that measurement. This is a provisional
reference, not a measured YouTube playback target. For normalized sessions
local target -8.3 LUFS, startup slider 80% (-1.94 dB), while send target,
send and master gain and voice gain are unchanged. Non-normalized sessions
retain old gain defaults. Both fixed plans use the same actual decoded
track measurement, +0.1 dB peak-report margin, -3 dBTP headroom and +6 dB
boost cap. No compression to force integrated loudness. A peak-limited
reference at +1.3 dBTP can only receive -4.4 dB, hence about -12.7 LUFS
before local slider, not -8.3. Local and send plans are retained separately
across cue buffering/fades/replacement via TrackGain; old shared-gain
constructor semantics preserved. The normalization status reports both
planned gains. No change to system or PipeWire volume, no claim of exact
YouTube equivalence. Start playback at a comfortable monitor volume.

## Acoustic integration
Explicit --acoustic with --pcm, managed workspace and --hotkeys. Requires
explicit tested venv Python and native M9.2d v3 bridge. Existing modes
remain available without this flag. Owned F supervisor and native
process launch in the same marked transient cgroup as the Rust mixer
and TUI; no daemon, autostart or reconnect. Native source and capture
must be unique, owned by clients of the actual native child PID (separate
clients allowed), with exact physical input link, before starting the
mixer. No implicit fallback to another mic. Mixer verifies F serial and
graph as with other inputs. Select final CueWire Microphone in Steam,
NOT intermediate CueWire F (acoustic). Music is mixed after F so the
noise detector does not operate on digital cue samples. F can still
hear speaker leakage acoustically: no new echo cancellation here.
F is intentionally an intermediate virtual source; this reuses the
tested bridge but adds another graph hop and PCM transport. End-to-end
latency is not the earlier standalone F age and must be measured.
F child exit stops startup/runtime; no automatic restart or bypass
on full worker failure. Existing raw deadline fallback inside F unchanged.
On ordinary exit stop mixer then F, native parent-death protection retained.
Super+C still targets the marked scope, transient binds cleaned by
existing guardian. Actual combined lifecycle needs real confirmation.
Diagnostics labels processed input F instead of physical raw; old
M6-007 remains offline. No automatic audio or key logging.

## Verification
Added Rust tests for separate local-only track gain and peak/boost bounds,
Python tests for F graph ownership with separate clients, wrong routes,
unscoped launch rejection, worker exit and explicit options. Local
execution unavailable in this turn (container errors); all tests and
live combined integration are pending Arch. No change to accepted F
algorithm or native C. Use existing v3 binary or rebuild explicitly.

    cd /data/cue-wire
    git pull --ff-only
    cargo test --locked --offline
    python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v
    cargo build --release --locked --offline
    cc -std=gnu11 -O2 -Wall -Wextra -DBRIDGE_RESERVE=0 tools/voice_m91_pw_deadline_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-deadline-live-v3
    python3 tools/cuewire_session.py --run --workspace --hotkeys --pcm --normalize --acoustic --acoustic-python "$HOME/.venvs/cuewire-voice-lab/bin/python" --acoustic-bridge .audit/m9-native/pw-deadline-live-v3

Test voice alone, voice plus cue, local vs game slider independence,
Diagnostics, stop, Ctrl+C and separate Super+C run. Check nodes and
processes gone, prior defaults unchanged. Intermediate F and main
source both expected while running. If F graph check fails, inspect
actual graph, do not weaken identity checks or change OS settings.
