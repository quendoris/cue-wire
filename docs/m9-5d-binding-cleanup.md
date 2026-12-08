# M9.5d — binding browser cleanup and Cyrillic

M9.5c operator confirmed real physical NumPad assignment, Enter, and
immediate playback on the workstation. M9.5d is a new unverified
checkpoint; that acceptance does not certify these changes.

## Interaction

- Opening Bindings remains empty until the operator chooses a directory
  or explicitly loads a saved profile. No recursive scan or audio playback
  from browsing. The editor keeps the same mouse selection and capture gate.
- All / Assigned / Unassigned cycles the display filter (also f).
  Assigned includes staged bindings; the asterisk still marks an inactive
  draft. A group is one object, not a set of separately filterable rows.
  Search can match any member. Filter/search changes clear selection and
  release capture rather than leaving invisible selected tracks.
- Physical registered NumPad, one or two keys, Enter confirms and applies.
  Esc cancels selection; Delete or contextual Unbind removes selected
  whole groups. No persistent on-screen keypad, Clear or Apply buttons.
  Free retains its existing limits. Stop label opens its editor, but
  changing a live registration still requires the existing managed-keymap
  workflow/restart. Super+C remains protected.
- Confirmed active bindings save automatically if the existing profile
  is already loaded or absent. Otherwise Replace saved is a distinct
  explicit action; an unsafe file is not offered for replacement.
  Load explicitly restores the saved map after checking the prepared
  paths and registered gestures. No automatic profile replacement.
- UTF-8 input uses an incremental decoder. Cyrillic filenames, directory
  names and command text are rendered directly. Control characters,
  combining marks and wide characters are replaced in the display only;
  actual path strings are retained. This is not general grapheme/wcwidth
  support. No change to the ASCII-only global hotkey protocol.

## Runtime

PCM group routing starts exclusive, with an empty map. A registered
unassigned digit does not fall through to the old cue-slot toggle.
Applying an empty group map does not re-enable legacy playback. The
temporary managed registrations remain for capture. Mixer no longer
displays or directly dispatches the old ten digit slots in managed mode.
Explicit low-level play/toggle commands and the non-PCM legacy path
remain for diagnostics/compatibility. The prepared ten-WAV capacity is
unchanged; full dynamic free registration and live preparation are
separate future work.

No changes to DSP, normalization, audio routing or process ownership.

## Acceptance on Arch

    cd /data/cue-wire
    git pull --ff-only
    cargo test --locked --offline
    python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v
    cargo build --release --locked --offline

Start the previously accepted acoustic workspace with
--library-dir /data/sounds. Check M9.5d title, blank map before Load,
unassigned NumPad silent (voice remains routed), assign one track and
a random group, filter, Russian text and existing Russian directory,
explicit saved-profile replacement or load, and Ctrl+C/Super+C cleanup.

Tests were added to the branch but not executed on a full checkout in
the assistant environment. No claim of live M9.5d acceptance.
