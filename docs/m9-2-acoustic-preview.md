# M9.2c — acoustic-only E candidate, offline listening checkpoint

## M9.2b observed foreground checkpoint
Operator screenshot: native ok=true, fault=null, interrupted=true,
input 1165056, returned 1162496, publication 1161984, raw tail 3072.
Graph block sizes 256..1024, zero reserve, first and minimum raw
remaining 3072, first wet ready 1280, minimum wet ready 1024,
minimum wet remaining 256. Startup EMPTY 4096 frames in 10 requests.
Publication age 62942140..80396142 ns; no clock/no-buffer/flagged input
faults. Supervisor interrupted=true, native_reaped=true, observed
1165056 input, verified 1163520 output. No full EOF verification.
The native report tail is cropped: exact bypass counts not supplied.
Minimum successful ready >= maximum observed successful request
is consistent with no bypass, not a direct count. No new post-stop
registry check supplied. Keep transport unchanged; no latency tuning.

## Audio-only candidate F
Do not fabricate anonymous keyboard events or claim calibration.
E's original event mask is unchanged, not enabled live.
Offline subclass replaces only the candidate mask with actual
1 ms high-band transient evidence: first true after two known
false rows. No onset from unknown or sustained positive rows.
Reuse 24 ms lookahead, attack 144, tail 1680 and release 384
samples with maximum overlap. Scale candidate mask by 0.5, retain
existing frame policy and smoothing, strong E spectral references
and PCM rounding. Thus maximum base correction weight 0.25
unclassified, 0.125 periodic, broadband veto unchanged.
This detects acoustic onsets, not keyboard identity or speech absence.
It can attenuate speech transients; unknown rows explicitly dry
and EOF last 24 ms dry. It is not a general stationary noise
suppressor, nor is quality/latency proven. No hardware events or
device access. No live output changes. Dense masks might be
more expensive than previous event-gated E.

## Verification
Four local tests of actual mask source passed in 2.273 s, including
5000 onsets over 15000 evidence rows, exact single onset envelope,
unknown and sustained rules, lookahead, EOF, invalid inputs and
queue bounds. Git blobs f88fa67233612e3197cb7785d4eea657a290c350
and dd7f5afbec46c6cff22395e36a5d758d24e23351 match local files.
Full SparseCompactStream and preview exporter not executed locally.
Run Arch preview against accepted M8.7g listening files. Verify
A and D SHA256 against report before processing, no overwrites.
Each scene processed independently (different context from old D).
Compare 512 and 137 input chunks for exact PCM and selected counts.
Output F only plus aggregate report and SHA256SUMS, local private
.audit; no automatic playback. Existing A and D unchanged.
Listen A/D/F at same gain, R4 voice safety first, then R5 and R2.
These reused recordings are not independent holdout for F.
Next if useful, implement active return policy and dry/wet transition
tests before making an explicit opt-in live mode. If quality poor,
do not tune indefinitely or mislabel as accepted E. Music mixing
and display separate from candidate mask. Ctrl+C remains required.

    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m92_acoustic_mask.py' -v
    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m92_acoustic_preview.py --baseline .audit/voice-aec/M8-strong-listening-001 --out .audit/voice-aec/M92-acoustic-preview-001
