# Local library folder and double-tap bindings

Operator accepted the filled-mask Diagnostics visualization. This
change does not alter rendering, mixer DSP, playback gains, audio
routing or system configuration.

In managed workspace Library:
    library /absolute/music/folder
    save folder
    slots auto
    slot 4 12
    save library

Folder scan retains the existing bounded, nonrecursive WAV-only
policy (maximum 512 directory entries, no symlink files). The
explicit save folder command stores a user-owned 0600 JSON under
ignored .audit, and the Library tab loads it on first visit in the
next session. No scan at daemon startup, music copy or auto-play.
slots auto stages unused files into free 0..9 slots in sorted order
without overwriting active, saved or staged assignments. The user
can explicitly replace a slot using slot N INDEX. save library
persists cue assignments for NEXT session, not the live mixer.
The two profiles are independent. Existing WAV decoding and
normalization restrictions remain; no new MP3/FLAC support.

In managed workspace Bindings:
    bind cue:4 KP_4 x2
    bind cue:5 CTRL+KP_5
    bind stop KP_Decimal
    unbind cue:4

Assignments are local and take effect after restarting managed
--hotkeys session; do not manually reload the compositor. x2 is
a double-only gesture on one chord, not simultaneous single and
double actions on the same chord. Conflicting chord assignments
are refused, including keypad ignore-mods overlap. Protected
Super+C and immediate stop remain unchanged. Static Lua compiler
and static verification refuse double taps. Existing v1 string
profile remains readable; no migration write.

Hyprland registers the original chord/NumLock alias only, with
non-repeating existing transient dispatch flags. The dispatcher
passes tap N to existing authenticated session control socket.
The foreground Rust supervisor owns one pending slot and Instant,
accepts second same-slot receipt within inclusive 40..400 ms,
ignores earlier duplicate receipts, replaces expired/different
pending tap, clears on play/toggle/stop/quit. No keyboard reader,
additional timer thread, resident helper, persistent tap history
or auto playback. Timing is server-observed command arrival,
not hardware key-down timestamps; dispatcher scheduling can affect
recognition. Ordinary direct playback commands remain immediate.
No live remapping or arbitrary sequence grammar in this revision.

New Python tests cover local folder ownership, deterministic scan
and non-overwriting free slots, gesture validation, alias codegen
and mocked dispatch. Rust tests cover protocol parsing and exact
40/400 ms state boundaries, expiry, different slot and reset.
Tests added but not executed by assistant; no Rust toolchain
available locally and no full checkout. Run on Arch before use.
Actual Hyprland delivery and process cleanup require operator
confirmation. Existing active F research path is still separate
from the music mixer. No claims of integrated F noise correction.

    cd /data/cue-wire
    git pull --ff-only
    cargo test --locked --offline
    python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v
    cargo build --release --locked --offline
    python3 tools/cuewire_session.py --run --workspace --hotkeys --pcm --normalize

Save folder, slots and binding explicitly, exit Ctrl+C and restart.
Test one press (no action), two presses (toggle once), slow pair
(no action), decimal stop and Ctrl+C cleanup. No global config
changes or auto restarts.
