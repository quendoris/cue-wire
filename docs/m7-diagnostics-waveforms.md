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
