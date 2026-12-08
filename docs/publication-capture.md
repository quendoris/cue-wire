# Publication capture — real CueWire canvas, not a desktop screenshot

Origin: quendoris/snippets app-screenshotter, pinned at
ad19a999a83f1c82b15862137817de1258b1428f, source blob
36ee6c1d439f4961dcbc9b2b0333a5d99af7508c. Its Qt widget API cannot
capture a terminal Canvas; this is a new CueWire-specific adapter
following the same in-process capture, PNG and SHA-256 evidence principle.
No PySide6 dependency, no compositor capture, no source code copied.

## Prepare a public demo library

The accepted browser and PCM loader currently require WAV, so do not
pretend FLAC/Ogg/MP3 are directly supported. Existing empty /data/mus:

~~~bash
python3 tools/cuewire_demo_tracks.py /data/mus
~~~

Three original synthetic 12-second signals with distinct fast envelope
patterns; original WAV, FLAC and Ogg Vorbis in sources/, three normalized
*format* 48 kHz stereo PCM16 WAVs in the root. Loudness normalization is
still performed by CueWire itself. FFmpeg must have the named encoders.
For three selected real tracks instead, use an empty directory and
--inputs /absolute/a /absolute/b /absolute/c. Do not publish third-party
audio without permission. Names are generic for screenshots. No playback
or overwrite; on publication interruption partial files may remain.

## Start the real UI

Install Pillow and DejaVu fonts explicitly if missing (Arch:
python-pillow and ttf-dejavu). They are optional screenshot dependencies,
not required for normal CueWire operation.

~~~bash
CUEWIRE_CAPTURE_DIR="$PWD/.audit/publication-screens" \
PYTHONDONTWRITEBYTECODE=1 python3 tools/cuewire_session.py \
  --run --workspace --hotkeys --pcm --normalize \
  --acoustic \
  --acoustic-python "$HOME/.venvs/cuewire-voice-lab/bin/python" \
  --acoustic-bridge .audit/m9-native/pw-deadline-live-v3 \
  --library-dir /data/mus
~~~

This uses the existing profile; explicit folder selection does not clear
saved bindings. Existing bound WAVs can still be prepared at startup.
Do not delete the profile. Inspect screenshots for private paths/device
names before publishing.

Maximize the terminal and tune its font to about 160 columns x 45 rows
(144x40 is also suitable). Check with stty size before launching; this
is a recommendation, not a forced resize. F12 while the CueWire terminal
is focused captures its most recently actually displayed Canvas, in
color mode only, without re-running paint or changing mouse hitboxes.
It re-rasterizes its real cells with local monospace fonts directly at
3840x2160 (not a scaled screen image). Cell aspect 1:2, integer
pixel geometry and centered padding; no fabricated extra cells. The
terminal emulator's own font metrics may differ. No compositor chrome.
A synchronous F12 may briefly pause the UI; no background capture or
new global binding. Super+C remains the owned-scope kill.

Every capture creates a new private directory containing frame.png and
manifest.json with PNG hash, cell hash, dimensions, font hashes and
live/demo label. A kill during writing can leave .pending-*; only
published directories count. Capture includes all visible text, not
automatic redaction; review before copying to public docs.

## Shot sequence

Overview, Devices (check private names), Bindings (/data/mus), Library
(select and prepare tracks as usual), Mixer (playing a track), Diagnostics
(command meters on). In Diagnostics start one of the prepared tracks
with a real NumPad binding and speak if desired. Wait for fresh real
PCM and press F12 a few times at interesting moments. Gold is measured
virtual output; red/blue are real mixer scope branches when available.
The plots use folded magnitude/peak envelopes, not fabricated curves
or a conventional time-domain oscilloscope. The synthetic tracks are
designed to vary over the existing 100 ms view; exact shape depends on
actual audio, gain and timing. No audio capture files are created by
this screenshot helper.

## Capture renderer 0.2 — Braille glyph correction

Operator captures demonstrated successful F12 and live Diagnostics export,
but the original font path drew missing-glyph rectangles for U+2800–U+28FF.
Version 0.2 draws the exact Unicode 2x4 dot masks geometrically in the
original cells, retaining their foreground/background colors. All other
glyphs retain the existing font path. No audio data, meter algorithms,
plot geometry, or terminal rendering changed. Older PNGs remain untouched;
their manifests contain only a Canvas hash, not the original cells, so
the affected Diagnostics shots need a fresh capture. New tests cover all
256 dot patterns at multiple cell sizes and integrated color/blank-cell
rendering. Operator regression and new physical capture pending.

To distinguish new output, check manifest generator cuewire-canvas-capture/0.2.
Verify original PNG dimensions locally; uploaded chat previews may be resized.

