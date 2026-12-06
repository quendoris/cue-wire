# M9.0e — independent frozen-offset validation

## M9.0d second physical attempt
Operator provided successful aggregate screenshot. 2811 buffers of
1024 frames, 2878464 PCM frames, 5622 sink blocks, 89952 feature
records, no graph breaks or event faults, no rejected PCM or range
violations. 35 anonymous events, 313 ignored repeats. Delivery lag
1064924..20133892 ns, observational only.
Release: 15 isolated, 2 crowded, 1 edge, 9 weak, 3 train, 3 holdout.
Offset -14939146 ns; holdout residual -822965..6313203 ns, 3/3
within ±12 ms. Press: 15 isolated, 2 crowded, 0 edge, 6 weak,
3 train, 6 holdout. Offset 1398177 ns; holdout residual
-11032261..-4912438 ns, 6/6 within ±12 ms. Only 15/30 isolated
events had usable features (including training), and all six
press holdout residuals are negative. This is a preliminary
same-session fit, not a physical clock calibration, detection
recall guarantee, or proof of acoustic causality. No audio or
individual event timestamps committed.

## Frozen independent session
Keep exactly the prior class offsets in ns, release -14939146,
press 1398177. Do not fit or update either from the new session.
The shared calibration header now exposes cal_validate; existing
cal_summarize retains the original alternating split. All eligible
strong features in validation mode enter holdout; train must be zero.
Same isolation (300 ms), search (±120 ms), feature rule (64 LSB
and four times median), and tolerance (±12 ms), no relaxation.
Report within_12ms_of_all_isolated as numerator/denominator so weak
features are counted against coverage. No claim that a selected
maximum is the true mechanical impulse. Negative control and
independently annotated ground truth remain pending. Aim for 20
isolated press/release pairs under same hardware/gain conditions;
prefer at least ten isolated events per class and inspect coverage
and residuals before deciding on any live mapping. No automatic
acceptance, no live use of offsets.

Separate native executable, same bounded finite acquisition and
privacy contract as M9.0d. No settings changes, raw audio storage,
key code storage, or trace exports. No live DSP. Only aggregate
results. Same explicit source serial and selected evdev keyboard.
No permission changes. A fresh independent session is required,
not merely re-scoring the previous recording.

## Verification
Updated calibration header compiled and selftest passed locally with
cc -std=gnu11 -O2 -Wall -Wextra -Werror and separately with UBSan.
Exact local Git blob 7edb97b910c064e18e211931d2f81d82af34773d.
Original fit test retained; fixed correct offsets give 12/12
matches, wrong offsets +20 ms give 0/12, both with zero train
events. Invalid fixed input rejected. Native integration not
compiled locally because libpipewire-0.3 dev package is absent.

    cd /data/cue-wire
    git pull --ff-only
    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_CAL_SELFTEST tools/voice_m90_calibrate.h -o .audit/m9-native/cal-selftest
    .audit/m9-native/cal-selftest
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m90_pw_validate.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-validate

Resolve same physical microphone serial from current registry and
use same explicit keyboard path. Run pw-validate SERIAL 60 KEYBOARD.
Initial/final quiet time, one second hold and one second pause;
do not type private text or change microphone gain. Send aggregate
JSON only. Preserve old executable and DSP. physical_clock_calibrated
and live_ready remain false.
