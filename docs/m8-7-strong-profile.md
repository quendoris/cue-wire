# M8.7g — opt-in stronger residual profile

## Physical M8.7f listening checkpoint
Operator supplied successful same-source A/B/C replay after
277e3bd66d76e52ae169651bdea3e3ed1e7d85e9. Subjective: hybrid B suppresses
isolated keyboard more noticeably than cascade C; when speech and
keyboard overlap, keyboard is already perceived in the background.
Operator requested slightly stronger suppression before continuing.
No claim of independently measured click SNR or speech quality.

C replay: 2127872 samples (44.330667 s), 23.9981 s compute,
159816 nonzero base weights, 153843 changed vs raw, 148568 residual
changes vs base, no overflow bypass or unsafe analysis, peak residual
queue and weight tap 6144 each, 29 pitch rows. Six events after final
replay watermark. Changed samples vs raw by scene: R2 42475/432050,
R4 6428/288050, R5 48309/423657. B changed 113148, 8078, 141129
respectively in the prior report. Counts are not attenuation or SNR.
No private WAV, individual timestamps, or raw report committed.
A/B hashes in the supplied reports agree; no independent test
console or sha256sum output was supplied for M8.7f.

## Controlled change
Default standard profile C unchanged: attack=.75, tail=.50.
New explicit strong profile D: attack=1.125, tail=.75 (both x1.5).
Base HPSS, event windows, mask support, broadband veto, periodic
protection, pitch guard, scheduling, overflow bypass and input
contract unchanged. This increases residual subtraction amplitude
within existing permission; it does not establish larger attenuation
or improve missed/long clicks outside that support. No global gain
changes, no source normalization or new lookahead.
The previous C implementation is pinned by commit and its default
behavior remains checked. D is not a new default.

Three new tests passed locally in 2.665 s: exact strong-profile PCM
against the existing independent full-buffer oracle with changed
coefficients, exact dry support, chunk sizes 137 and 512, standard
profile equality, no-event/mouse-only identity, invalid profile and
instance isolation. Local dependencies are the M8.7f test environment
with some transcribed earlier modules, not a full checkout.
Source and test blob hashes match the locally tested files.
Physical exporter and full suite not run here.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[567]_*.py' -v

Expected 78 tests (75 prior + 3). Stop on any failure.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m87_strong_abcd.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --baseline .audit/voice-aec/M8-cascade-listening-001 \
      --out .audit/voice-aec/M8-strong-listening-001

    cd .audit/voice-aec/M8-strong-listening-001
    sha256sum -c SHA256SUMS
    pw-play R5_voice_clicks_holdout/A_original.wav
    pw-play R5_voice_clicks_holdout/C_engine_cascade.wav
    pw-play R5_voice_clicks_holdout/D_engine_strong.wav
    cat report.json

A/B/C are copied byte-for-byte after local report and checksum
verification; D alone recomputed. Prior checks are local consistency
checks, not trusted signatures. Same original physical recording,
not independent validation. Compare R2 if desired and R4 to ensure
voice naturalness. If D still leaves isolated keyboard too prominent,
investigate support and veto coverage rather than blindly increasing
gains. Next: latency/compute optimization, independent new physical
capture, live clock/watermark acquisition, PipeWire integration and
Super+C teardown. No automatic playback, device reads, autostart,
background services or persistent settings changes.
