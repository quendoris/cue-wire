# M8.7a — private hybrid A/B listening replay

Operator confirmed the M8.6c suite green after
d9aa6919b59071f5b420e571cdccc0f253e1f9c9 (37 expected tests).
This is an offline listening pilot, NOT a fully causal/live microphone engine.
No new capture is needed. The original M6 physical source and alignment are
pinned and checked before and after processing. Do not overwrite or upload
any private WAV or event record. No system routing or playback is performed
by the exporter.

## Candidate and interpretation

A = unmodified physical PCM16; B = hybrid candidate using the frozen
C005 baseline, event mask and old C005 protection; incremental C006 HPSS
with the original pointwise mixer; incremental M007 attack and tail on
that C006-equivalent residual. New periodicity, broadband evidence and
fusion are used for the ADDITIONAL M007 stage only. This deliberately
does not pretend the old C005 mask/protection have been made causal.
No gain normalization, limiter, resampling or timing shift.

The original empirical class offsets are applied to anonymous timestamps
before fusion. In this finite replay the complete recorded list supplies
event completeness. No claim about live watermark availability or
physical drift. For each completed 5ms frame, additional residual
correction requires keyboard/mixed status, positive current periodicity
and a present broadband row with hold false. All other frames (including
partial EOF) bypass the additional correction. This is deliberately
conservative and may veto useful correction. It is NOT a speech
classifier. It does not disable the older C005/C006 stages on unknown
frames. Intersect with frozen acoustic keyboard gate at exact sample
granularity and taper inside support over up to 240 samples. Tail guard
uses latest periodicity evidence at/before each STFT center, protects
lower bins when pitch is unknown. Frozen M007 C gains 1.2/1.2.
No claim that C007 was previously chosen over B007.

Full-buffer replay collects outputs from genuinely incremental spectral
kernels. Frame decisions can use evidence at the frame end and the
finite complete event list, and tapering uses future context. Memory
and time measurements are not end-to-end live DSP budgets.
Exact checks require raw PCM outside the old event mask and C006 PCM
outside the new residual gate. Clipping and source mismatch fail closed.
The report includes changed sample counts relative to raw and C006,
including the case where no extra residual correction is allowed.

## Verification and listening

Six new synthetic integration tests cover fragment-size equivalence,
off-gate exactness, no-event identity, mouse/unknown bypass, broadband
veto, partial EOF, direct frozen C006 comparison and invalid metadata.
Full execution of these tests in the actual checkout is pending Arch.
No numerical or subjective efficacy result is claimed before replay.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[567]_*.py' -v

Expected 43 tests (37 previous + 6 new), assuming unchanged suite.
Stop on any red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m87_hybrid_ab.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --out .audit/voice-aec/M8-hybrid-listening-001

    cd .audit/voice-aec/M8-hybrid-listening-001
    sha256sum -c SHA256SUMS
    cat report.json

Only six WAVs (A/B for keyboard-only, voice stage, voice+clicks) and a
private report. Listen manually at fixed comfortable volume, R5 first:

    pw-play R5_voice_clicks_holdout/A_original.wav
    pw-play R5_voice_clicks_holdout/B_engine_hybrid.wav

Then R4 and R2 if desired. R4 has some anonymous keyboard events in
the pinned original, not a certified clean speech ground truth.
Report voice naturalness, vowel endings, sibilants, click attack/tail
and artifacts. No independent new recording yet, so no generalization
claim, and this capture predates the new quieter mouse setup.
If output already exists or a run leaves a partial directory, choose a
new sibling path rather than overwrite old evidence.
