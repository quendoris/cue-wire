# M9.0f — frozen-offset sensitivity and shifted controls

## M9.0e independent physical checkpoint
Operator supplied aggregate screenshot for frozen validation:
2811 buffers of 1024 frames, 2878464 PCM frames, 5622 sink blocks,
89952 feature records, 29 anonymous transitions, 344 ignored repeats.
No graph breaks, rejected PCM or event fault. Both classes train=0.
Release: 14 isolated, 1 edge, 7 weak, 7 strong, 7 within ±12 ms;
residual -10788593..7663806 ns. Press: 14 isolated, 5 weak, 9 strong,
5 within ±12 ms; residual -16329378..2640903 ns. Frozen offsets
release -14939146 ns, press 1398177 ns. Overall 12/28 isolated
events met the feature and timing criteria. Four strong press
matches fell outside tolerance. This is not sufficient physical
calibration, despite working transport. No individual timestamps
or audio committed.

## Same-session comparison
Retain the frozen offsets, original peak feature, ±120 ms search
window, 300 ms event isolation and ±12 ms scoring tolerance.
Compare four predeclared threshold pairs (absolute first-difference
peak in PCM LSB, multiplier of lower median feature magnitude):
64/4 (baseline), 32/4, 16/4, 32/6. All share exactly the same
selected maximum and eligible event set. Lowering a threshold
can recover weak features but cannot move a previously chosen
peak or fix its timing. Do not select or refit offsets from this
run. Baseline counters and residual extrema must exactly equal
the existing frozen validator before success is reported.

For each eligible event also consider a pseudo-event at +500 ms
with the same class and offset, only when every recorded transition
is at least 300 ms away and the full search window exists.
Controls are a proxy for coincidental peaks, not independently
labelled silence and not a measured general false-positive rate.
Count eligible, strong, within tolerance and residual extrema
separately for real and shifted-control windows by class and rule.
Compare rates with their denominators; controls can be fewer than
real events. A rule selected from this exploratory comparison
needs fresh validation, including speech/no-keyboard controls.
Do not enable live correction or expand mask support. No change
to DSP, event capture, buffering, sample rate or system settings.

## Verification
Standalone C selftest passed locally with -Wall -Wextra -Werror
and separately UBSan. Synthetic eight-event test checks baseline
equivalence, threshold recovery, deliberate shifted-control hit,
fixed-offset residuals and invalid input. Git blob
72d864fcaba00c2f9da5b8c7fa58bc1cc6936d39 matches tested header.
Native client not built locally (PipeWire development headers
absent). Separate native executable; old validator unchanged.

    cd /data/cue-wire
    git pull --ff-only
    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_SENS_SELFTEST tools/voice_m90_sensitivity.h -o .audit/m9-native/sens-selftest
    .audit/m9-native/sens-selftest
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m90_pw_sensitivity.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-sensitivity

Run pw-sensitivity SERIAL 60 KEYBOARD, same explicit physical
source and keyboard, same gain and position. Initial/final quiet,
approximately one second hold and one second pause, no private
typing, no speech in this first controlled comparison. Send
aggregate JSON only. No raw PCM files, key identities, event
trace export, device settings changes or resident processes.
physical_clock_calibrated=false, live_ready=false.
