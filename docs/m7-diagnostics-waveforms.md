# M7.7b — dedicated read-only Diagnostics

Operator confirmed the M7.7a physical and virtual capture taps display
actual levels. Separate Diagnostics from Mixer: the four gain strips
and NumPad remain in Mixer. The original lower dock/footer is unchanged.

## Operation

```sh
python3 -m unittest discover -s tests -p 'test_cuewire_diagnostics.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_meters.py' -v
python3 -m unittest discover -s tests -p 'test_cuewire_workspace.py' -v
python3 tools/cuewire_session.py --run --workspace --hotkeys
```

Tab reaches Diagnostics after Mixer. Enter opens the original dock;
explicitly type meters on, then Esc. No automatic capture merely
because a tab is opened. meters off or leaving Diagnostics releases
both scoped pw-record children and their in-memory histories.

## Visual and measurement semantics

- Red: physical RAW mic, before any M6 DSP.
- Blue: independent music send, N/A until a dedicated measured PCM
  branch exists. No guessed residual signal.
- Green: actual virtual microphone output.
- RMS and sample peak from each real 100ms PCM window.
- Each 20ms bin retains max(abs(sample)), five bins per window.
  A bounded deque of 300 scalar peaks per tap represents up to six
  seconds of received audio, not a synchronized wall-clock timeline.
  Missing history is blank; stale taps show unavailable, and
  history resets after a detected gap. No retained audio recording.
- The symmetric dot envelope is not a signed time-domain waveform.
  Fixed log height from -60 to 0 dBFS, max-pooling for small windows.
  Braille cells contain 2x4 dots; foreground RGB blends with the
  existing skull background. No actual alpha compositing or blur,
  no image protocol, no graphics dependency. Font support required.
- No audio gain, routing, normalization or default setting changes.
  No synthetic live data. Demo shows an inactive diagnostic view.

## Planned music loudness normalization (not active)

Measure each configured track before playback with a validated
ITU-R BS.1770 integrated loudness and true-peak implementation.
Apply one constant per-track gain, separately from local/send user
gain stages. Suggested experimental target -20 LUFS, not a
broadcast compliance claim. Bound boost and protect peak headroom;
some tracks may therefore not reach the target. Preserve dynamics,
original files, and avoid automatic real-time AGC/pumping.
The final combined master must have its own overload protection.
Do not substitute peak or arithmetic sample averages for LUFS.

New six synthetic tests cover envelope bins, max-pooling, Braille
geometry, background preservation, unchanged dock, and read-only
tab isolation. Physical rendering and capture remain to be tested
on the operator's terminal. No normalization or live gains added.


## M7.7c — stationary full-pane virtual output (current behavior)

The operator confirmed the real M7.7b raw and virtual measurements
and requested a single non-scrolling full-pane visualization. This
revision supersedes the six-second scrolling view above.

- Diagnostics draws only the actual measured virtual microphone
  envelope in gold; raw mic is a red numeric reference, and the
  independent music-send value is blue N/A. A playing cue does NOT
  authorize painting the mixed signal blue or inferring components.
- Each latest complete 100ms, 4800-sample mono f32 capture window
  yields 100 exact max(abs(sample)) bins of 48 samples (1ms).
  Coarse 20ms peaks and RMS/peak/full-scale metrics remain compatible.
  Older windows and six-second histories are no longer retained.
- The same horizontal time interval is replaced on every update;
  the center axis does not travel. Downsampling uses peak pooling;
  expansion repeats measured bins, not invented detail.
- Fixed log height -48..0 dBFS (display only). Full scale fills the
  plot; quiet signals remain small; no automatic frame normalization.
  Values below the display floor have no dots but numeric dBFS
  readings remain accurate. This is a symmetric envelope of the
  latest measured window, not an acoustical standing wave or a
  signed, phase-aligned waveform.
- Foreground RGB blends with the existing background; no real alpha
  compositing. The existing dock, Mixer, device routes, gains,
  hotkeys and capture lifecycle remain unchanged.
- Missing/stale output displays no wave; no fallback to raw mic
  or playback state. The raw reference and virtual capture are
  separate, unsynchronized taps and cannot be used to reconstruct
  the missing music or processed voice.
- Future red/blue/violet overlays require independently measured,
  synchronized post-processing voice and music-send stages.
  Violet overlap will be a visualization, not proof of arithmetic
  addition of amplitude envelopes. Music normalization remains OFF.

The existing diagnostics test module now has 12 tests (six new),
including exact 1ms peaks, fixed-window full width, monotonic
geometry, local transients, background preservation and absent
output behavior. Meter tests no longer assume stored history.
An isolated Python reproduction of the measurement and mask
functions passed 100 randomized geometry/monotonicity/peak
preservation cases plus deterministic checks. The entire repository
suite and physical terminal/PipeWire behavior remain to be tested.
