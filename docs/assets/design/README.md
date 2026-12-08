# CueWire publication cover

The cover is a vector design, not a literal UI screenshot. The source is
[`00-preview.png`](../screenshots/00-preview.png), the author's selected
3840 × 2160 live Canvas export. Its original SHA-256 remains recorded in
`../SHA256SUMS` and the corresponding capture manifest.

`build-cover.py` checks the source hash, selects the graph-only rectangle
(x=80..3759, y=530..1299), and extracts 9,412 separate 37-pixel Braille
components in 114 colors. Every detected center and RGB color is preserved;
all centers use one uniform scale of 0.4 and translation. Vector circles
replace the original raster dots. The background, corner accents, skull
silhouette, lettering, and legend are decorative design elements, not
measurements. No interpolated or fabricated telemetry is added. The full
unmodified source screenshot is linked in both READMEs. A different
live Diagnostics frame is displayed in the feature section to avoid
repeating the cover signal.

The vector lettering uses outlines from local DejaVu Sans Mono (regular
and bold); no font files are included. Font input hashes used for this
render:

- regular: `54bf827eb99404e8f430c330ad30f063334f637eba0109b6a18d4f566a8e9dd8`
- bold: `0d3c03d1b667192f91223660a3163325cf83132662fe4d9f7d6e596bf7a995c2`

Optional reproduction requires Pillow, NumPy, SciPy, fontTools and local
DejaVu Sans Mono fonts; these are design-time tools, not CueWire runtime
requirements. Run from the repository root:

```bash
python3 docs/assets/design/build-cover.py --font-dir /usr/share/fonts/TTF --out /tmp/cuewire-cover.svg
cmp docs/assets/cover.svg /tmp/cuewire-cover.svg
```

A byte-identical reproduction requires matching font bytes and compatible
versions of the design tools. No changes to audio code, proof sources,
or capture originals are made by this design.
