# M9.2a — foreground E terminal entry and centered wave projection

Operator prioritizes the stable approximately 64 ms internal baseline
(1024 frames, zero extra reserve) over the aspirational 50 ms target.
The 512-frame deadline-recovery experiment is preserved. No more
keyboard-specific tuning or forced global quantum. Ctrl+C is the
immediate acceptance goal; no automatic compositor bindings or
background services. Steam/game selects the system-visible source
explicitly; no game-specific integration.

## Run mode

The existing Rust CLI exposes run-e --python ABSOLUTE_PATH --mic
ALSA_NODE --bridge PATH (launch from repository root). It execs the
explicit Python interpreter with tools/voice_m91_terminal.py and
remaining arguments. There is no retained Rust parent. Legacy run,
run-pcm, run-pcm-normalized and ctl are unchanged. This new mode is
microphone-only: no legacy cue playback, Unix control socket, keypad,
active noise correction or live visualisation yet.

Python obtains a process-owned abstract Unix socket lock scoped to
the UID; no filesystem socket. Read-only pw-dump preflight (4 s
timeout) selects exactly one Node, not Client, by explicit
alsa_input.* name and Audio/Source class, rejects virtual and existing
E node names, uses current object.serial. No default fallback. Lock
protects concurrent instances of this new launcher; it does not
coordinate arbitrary clients/older experimental launchers.

Native deadline bridge now accepts explicit duration 0 (indefinite),
retaining all finite 10..120 s experiment behaviour. Foreground mode
requests node.latency=1024/48000 for both streams, not a global force
or guaranteed graph size. Use -DBRIDGE_RESERVE=0. Existing deadline
policy, exact dry validation, capture and output coordinates remain.
Native stops on fault or observed consumer pause after activation;
not a reconnecting daemon. Physical input opens on manual launch,
prearm PCM discarded until consumer requests. Temporary source
cuewire-m91-e-source, no playback, device defaults or configuration
edits. Actual audio is available to applications connected to source.
Do not start other CueWire modes in parallel.

Ctrl+C/SIGTERM set a stop flag; select polling <=100 ms plus current
DSP/IO work. On observed stop, Python kills outstanding native child,
waits/reaps and closes pipes; native retains parent-death SIGKILL.
No restart. Interrupted session may have a terminal unpublished
tail, and does not claim complete EOF verification. Exit 130 on
intentional interruption. Report native_reaped only after successful
cleanup; print supervisor/native PIDs for independent /proc check.
This does not promise a bound if Python itself is hung in native DSP
code or uninterruptible kernel IO. Super+C global/hard-kill validation
remains separate; user requests ordinary Ctrl+C first.

## Standing-wave display research

User proposed y(x,t)=s(t-x/v)+s(t+x/v), equivalent for a single
cosine to 2A cos(kx) cos(wt). Implement the centered even projection
on actual even-length PCM16 windows in voice_m92_wave.py; exact
integer addition in int32, center at (N-1)/2, return center-out
doubled even part. Divide by two for the even part or by 65536 for
normalized display. No invented signal or phase; odd component
discarded. For multiple modes combined zeros can move, and
repeated window folding is not proof of fixed nodes in broadband
audio. Real spectrum applies with centered coordinates/appropriate
phase convention, not necessarily unshifted FFT of a window with
half-sample center. DCT-style representation and phase-triggered
view are promising display-only extensions. At 60 fps, 440 Hz
aliases to 20 Hz; show envelope or explicit phase-downconverted/
slowed display rather than claiming real-time carrier visibility.
No frame rendering added to audio callbacks, no PCM logging.
If a future display is attached it must be read-only and droppable,
never block PCM or change audio buffer/latency. Half-window delay
belongs to that view, not an added audio delay.

## Verification and first real run

Locally three terminal tests passed in 4.690 s, using actual Linux
subprocesses and pipes with an identity engine and a fake native
source. Explicit Node selection, ambiguous/missing/virtual node
rejection, normal exact 512-frame exchange, stop before launch,
SIGINT to supervisor alone and to isolated test process group;
fake native ignores SIGINT/SIGTERM, both tests verify its PID is
absent after reaping. Three projection tests passed in 0.011 s,
including full PCM16 extrema, random exact symmetric projection
and odd cancellation. Exact local source and test Git blobs:
ee27909526e3fb2da2f7a5b6fb1e3913734ced7a
8c2fb7c7496cc7c898117eb1b897be830fdd8971
4f470dfbc1a9db02abd6c299fc49df2a95e5a532
ffb6afa001e1e5921ea0796f96ae24b2f965724a.
Dependencies reproduced locally from earlier tests, not entire
checkout. No Rust toolchain or PipeWire headers available locally;
Rust build, native build, real E and PipeWire lifecycle pending Arch.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m91_terminal.py' -v
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m92_wave.py' -v
    cargo test --locked --offline
    cargo build --release --locked --offline
    cc -std=gnu11 -O2 -Wall -Wextra -DBRIDGE_RESERVE=0 tools/voice_m91_pw_deadline_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-deadline-live

    wpctl status -n
    ./target/release/cuewire run-e --python "$HOME/.venvs/cuewire-voice-lab/bin/python" --mic alsa_input.pci-0000_00_1f.3.analog-stereo --bridge .audit/m9-native/pw-deadline-live

Record printed supervisor/native PIDs. Check source is visible and
default unchanged. Select CueWire E explicitly in game or connect
known local pw-record consumer with current Node serial and requested
latency 1024. While consumer active press Ctrl+C in original terminal.
Expected exit 130, no owned PIDs, no cuewire-m91-e-source or
cuewire-m91-e-capture nodes, original default unchanged. Check again
after a few seconds if server graph cleanup asynchronous. No auto
restart. Repeat Ctrl+C before consumer connects and then relaunch.
If source pauses and native ends by policy, inspect the report rather
than automatically restart. Active suppression is NOT enabled;
do not infer processed voice or complete end-to-end delay. No
recording, settings modifications or raw event data.
