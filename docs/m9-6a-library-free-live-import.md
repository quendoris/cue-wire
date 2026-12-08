# M9.6a — prepared track identity, free gestures and explicit live preparation

M9.5d workstation report: 196/197 Python tests passed; the old
Diagnostics test expected the deliberately removed NUMPAD panel.
The replacement checks NOW PLAYING, gain panel, separation from
Diagnostics, and exact preservation of the command dock.

## Library
Track IDs are now u16 with explicit 0..511 bounds, independent of the
ten physical NumPad digits. The group-map socket encoding uses decimal
comma-separated IDs (for example KP_4=0,10,511), max 100 groups, max
512 unique track IDs, max 32768 bytes of map. Legacy direct play/toggle
commands keep their old digit grammar; the new group router plays any
prepared track. No implicit digit-to-slot playback in PCM. Random
selection uses two-byte rejection sampling (bounded 32 attempts), so
a group larger than 256 members is not biased or stuck. The existing
WAV and source-stamp checks are retained.

--library-dir explicitly prepares at most 512 directory entries
(nonrecursive). No silent truncation. Startup still measures each
track sequentially using the existing SHA-256 and LUFS/true-peak path;
startup may take longer. The existing per-file deadlines are retained.

For a previously unprepared WAV, an explicit assignment Enter requests
live analysis. The ASCII control protocol carries the UTF-8 path in
bounded hex, not shell syntax. Only normalized PCM supports this.
One scoped Rust worker at a time; nice -n 10 for SHA and FFmpeg, with
existing deadlines. Only completed analyses are inserted into the
normalization library and config on the owner thread. No FFmpeg or
join of a running worker in the audio loop. No persistent cache.
The old group map stays intact while preparing; new tracks do not play.
If the exact selected tracks, pending gesture, free mode, stop key and
editor remain unchanged, the originally confirmed assignment resumes
after the last analysis. Otherwise no automatic assignment. Explicit
Load of a profile with missing tracks may require Load again after
preparation. Cancelling selection or leaving the editor clears queued
future analyses, but an already requested running analysis can finish
and become available during the session. No automatic playback.
Actual CPU/disk contention and end-to-end deadlines need live testing.

## Free
Physical F1..F12 delivered by the terminal are supported during
selection in free mode, alongside already registered managed keys.
For modified chords (and F13..F24), use Chord and confirm the exact
allowlisted keysym text. Bare ordinary typing keys are intentionally
not captured or registered; no global event-reader or catch-all.
Ctrl+C, Ctrl+D and Super+C stay protected. Existing compositor
conflicts (including ambiguous keycode binds) are conservatively refused.
Confirmed extra chords are installed in the existing session's
token-owned Lua handle table and verified by the same registration
checks. On group removal, only the exact extra owned handles are
removed after the group-map acknowledgement; if a foreign duplicate
or an uncertain mutation is detected the session closes and the
guardian performs its existing guarded cleanup. Stop reassignment
still uses the existing managed keymap + restart workflow.

## Lifecycle
No additional daemon, no configuration file edits or auto-start.
The existing outer foreground guardian also checks for remaining
marked scope children after normal return and kills that scope if
needed before releasing owned hotkeys and cleaning the socket. This
covers interrupted analysis processes in addition to the existing
audio children. Scope-kill verification remains a workstation test.

## Acceptance
    cd /data/cue-wire
    git pull --ff-only
    cargo test --locked --offline
    python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v
    cargo build --release --locked --offline

Launch the same normalized acoustic workspace with
--library-dir /data/sounds. Verify M9.6a; Russian path/search; filter;
single and random group; an ID above 9; free F8 (or another conflict-free
F-key), unbind and verify its removal; browse another directory and
assign an unprepared WAV without restart; monitor mic continuity;
cancel a pending assignment; Ctrl+C and separate Super+C while an
analysis is active. Inspect wpctl, owned cgroup and temporary binds.
No claim of live or full-suite acceptance before these checks.
Rust toolchain and full checkout were unavailable in assistant
environment; regressions added but not executed there.
