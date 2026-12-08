# Publication gallery — maintainer workflow

Run from the CueWire checkout on the capture workstation:

```bash
python3 tools/collect_publication_gallery.py
cd .audit/publication-gallery
sha256sum -c SHA256SUMS
```

The script reads both original capture directories, validates their live
capture manifests and PNG dimensions, verifies byte counts and SHA-256,
and copies PNGs and unmodified manifests into a new private gallery.
No images are deleted, resized or overwritten. Pillow is required.
Incomplete .pending-* captures are ignored. Other invalid entries abort
the operation. The script refuses to overwrite a previous gallery.
Tab numbers reflect the real six-tab workspace, not guessed content.

Review the PNGs visually. Copy chosen frames into the gallery's selected/
subdirectory and rename those copies as follows (keep the gallery originals
and their manifests untouched):

| Name | Content |
| --- | --- |
| 01-overview.png | Overview |
| 02-devices.png | Devices, with no private identifiers |
| 03-bindings.png | Library of assigned sounds |
| 04-assignment.png | A gesture being assigned |
| 05-library.png | Prepared music library |
| 06-mixer.png | Mixer levels and active cue |
| 07-diagnostics-voice.png | Voice only |
| 08-diagnostics-music.png | Music only |
| 09-diagnostics-mixed.png | Voice and music simultaneously |

Select another mixed frame as 10-diagnostics-alternate.png if worthwhile.
Do not infer whether a frame shows music solely from its manifest; it
records the tab and renderer, not the audio scenario. Reject missing
glyph rectangles, private filenames and sensitive device information.
A frame with a legacy Diagnostics renderer is flagged for review, not
automatically published. Keep the full 4K images local until review;
publication copies and their source hashes will be staged explicitly.
The preferred README hero is a real corrected mixed Diagnostics capture.
Do not add broken image links to README or user guides before assets exist.

The README will be a compact product introduction with the hero, a quick
start, feature explanation and links. English and Russian user guides
will use the same reviewed image sequence and include concrete preparation,
first launch, binding, game input selection, mixer, diagnostics and exit.
A later Habr article is a separate publication.
