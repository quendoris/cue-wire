# M9.5a — Bindings becomes the music-object browser

Operator chose the existing Bindings tab instead of a modal or a separate
GUI. Entering the tab for the first time opens an empty in-memory draft.
No directory scan or saved draft read on entry. Tab navigation retains
the current in-memory editor. The command dock stays intact; use ":" to
focus it from the editor. "binds" opens an empty editor if there are no
unsaved edits; "binds -d /absolute/path" or "--directory" explicitly scans
one bounded directory. "--free" allows the existing safe expanded
keysym grammar (not arbitrary physical key capture). No background
keyboard, mouse, audio, or file watcher. Demo mode does no filesystem IO.

Click the directory line to enter a path, click subdirectories or parent,
cycle List/Table/Tiles/Large and Name/Name reverse/Size/Date, filter via
Search. WAV only, maximum 512 entries in one directory, no recursive
scan or direct symlink files. Filename rendering uses existing ASCII-safe
terminal convention. Click multiple tracks to select, Assign, then click
two on-screen NumPad digits. A grouped object gets one pastel color and
sequence label. Free mode Chord accepts two comma-separated validated
chords; Stop key takes one chord. Immediate stop and protected Super+C
cannot overlap a gesture. One or more selected files form a group; partial
replacement of an existing group is refused. Save draft explicitly writes
an ignored user-owned 0600 JSON (.audit/cuewire-binding-groups-v2.json);
Load draft is explicit. Existing drafts must be loaded before overwriting.
Legacy cue profile and keymap are unchanged.

SGR terminal mouse mode is enabled only on Bindings with window focus.
Click and wheel packets parsed from this foreground TTY, no evdev.
Normal terminal teardown and outside-scope guardian both disable mouse
mode. Ctrl+C takes precedence even during an incomplete escape sequence.
The editor is clipped to the workspace; no extra window or new child.
Tab/Backtab switch panels, Esc cancels field or gesture then leaves a
clean editor, q discards the in-memory draft. Unsaved drafts persist across
tab switches. Existing global hotkeys are NOT suspended in this milestone:
do not use physical NumPad keys to record sequences; use clickable keys.

This is an editor-only checkpoint. Draft sequences and random groups are
NOT yet playable or installed as global bindings. The legacy 0..9 slot
engine and ordinary hotkeys continue unchanged. Next step: explicit
capture/edit gate, sequence dispatch and random-group playback integrated
with the existing owner and normalization. No random playback implemented
here. No acoustic or loudness algorithm changed. Python tests added,
not executed in this turn; no full local checkout. Verify on Arch:

    git pull --ff-only
    python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v

Then run the existing session. Inspect Bindings, browse a directory,
select and stage groups, save/load draft, navigate away, Ctrl+C and
verify terminal mouse mode cleanup. Do not treat a saved draft as
an active playback binding.
