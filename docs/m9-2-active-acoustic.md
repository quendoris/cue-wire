# M9.2d — foreground acoustic F opt-in

## M9.2c listening checkpoint
Operator reports audible improvement and requests integration.
Source report SHA256 df54f967e2da516637248da756cbfec5f46d35932ddb0e6955deff4833bf6a6c.
Three reused scenes: R2 432050 samples, 78427 changed vs A, 94 onsets,
3133984698 ns; R4 288050, 24609 changed, 30 onsets, 1096125850 ns;
R5 423657, 110655 changed, 145 onsets, 2132344236 ns. All exact
512/137 fragmentation, zero overflow bypass. Output hashes
452fbd5dfecafa264f520c8776aec290f07597c7b97a04e45f818980bfd8d1de
4009b1c63913ed37b6dd41a2f2c8356c684e0627b5546e59f0edcf7bb729d6fc
91ab5bbf18696794308779f2c7eef9857d25f08fee568c8dd8299f22f61158e3.
Accepted by operator listening, not independent holdout or proof of
speech preservation, per-callback deadline or noise attenuation in dB.
No audio committed. Keep mask and spectral engine unchanged.

## Explicit opt-in
Existing Rust run-e passes remaining flags unchanged. Python --acoustic
uses exactly AcousticE from offline preview, instantiates before device
acquisition and passes explicit --acoustic to native client. Old native
binary rejects extra argument. Dry default remains same ReturnShadow
and original exact native comparison. Active path validates contiguous
PCM16 format, coordinates and counts, reports actual differences,
does not claim dry equality. Aggregate changed<=nonzero_weights checked
on normal EOF; not an independent per-sample authorization check.
Engine retains its own off-mask PCM invariant. Interrupted session
reports checked prefix, not complete session verification. Existing
input amplitude contract still applies (unsafe input stops).
No keyboard opened, no new background process or persistent setting.

Native active mode only accepted with foreground duration 0. Source
description CueWire F (acoustic), same node name and explicit physical
input, same 3072-frame startup lead, zero reserve, variable graph
quantum. No latency tuning. Native active path may publish a partial
available processed prefix, then exact raw at same absolute coordinates.
Late returned coordinates discarded with existing deadline_return.
Use per-sample integer correction y=x+trunc((w-x)*g/128),
g=min(previous+1,128,remaining_ready_after_current). Last available
processed sample has g=0; absent wet requires g=0. No invented wet
data, no extrapolation, no new waiting window. Gain changes by at most
one unit per consecutive sample under the contiguous return invariant;
this bounds transition of gain, not arbitrary audio derivative.
128 samples is 2.667 ms at 48 kHz. Convex integer mix cannot exceed
PCM16 bounds. Active output is not always identical to offline F
because correction tapers at ready frontier. Audible continuity still
requires real listening, not guaranteed click-free. Counts:
output = e_published_frames (available E/F coordinates, including
tapered ones) + dry_bypass_frames (no available processed result).
active_changed_frames counts actual native differences, active_tapered_frames
counts available wet coordinates with gain below full scale.
Native exact comparison disabled explicitly only for active mode;
native_pcm_mismatch=false does not certify active raw equality.
Raw starvation, pipe/worker fault, invalid coordinate, unsafe amplitude
remain fatal. No arbitrary worker recovery, no automatic restart.

## Verification
C header/test exact blobs 05256472b44a2859c2b8b296f57654ae9cc5ebbc,
28de8a081cf8df54e524c43aa5f25873953b0869, compiled with
-Wall -Wextra -Werror and separately combined ASan/UBSan, both passed.
513536 output frames before terminal starvation test, 1001 forced
misses with complete and partial processed ranges, extreme PCM16
values, integer envelope checked against formula, late-prefix trim
and cursor conservation. Two new Python tests passed locally (1.312 s):
changed PCM over real duplex Linux pipes with fake native and engine,
51200 returned samples, coordinate rejection and process reaping.
Previous three terminal tests passed (5.806 s), including dry mode
and SIGINT cleanup. Exact new blobs 1847c6e4d4deac8dd6adf29d733bc1d9c1624907,
9266a00b322d4c3c548e79c17b9c81fabb4115dc and terminal
217ff8267c53d8e62bf067ebef44b0668347ea90. Local shadow dependency
was a reproduction from prior tests, not complete checkout.
Native PipeWire source not compiled locally (headers unavailable).
Actual F live operation and transition quality pending Arch.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m91_*.py' -v
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m92_*.py' -v
    cc -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 tests/voice_m92_active_selftest.c -o .audit/m9-native/active-selftest
    .audit/m9-native/active-selftest
    cc -std=gnu11 -O2 -Wall -Wextra -DBRIDGE_RESERVE=0 tools/voice_m91_pw_deadline_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-deadline-live-v3
    ./target/release/cuewire run-e --python "$HOME/.venvs/cuewire-voice-lab/bin/python" --mic alsa_input.pci-0000_00_1f.3.analog-stereo --bridge .audit/m9-native/pw-deadline-live-v3 --acoustic

Listen in Steam voice settings, then Ctrl+C. Check both reports,
actual changed frames, bypass share, fault and cleanup. No raw
recording or key logging. Compare same binary without --acoustic
if needed. Keep old v2 intact. If active compute cannot keep up,
measure rather than shrink context or increase delays arbitrarily.
Music cues, NumPad controls and standing-wave display not connected
in this change. Full end-to-end latency and Super+C not certified.
