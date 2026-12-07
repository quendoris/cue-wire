# M9.2b — variable-quantum foreground startup

## M9.2a hardware checkpoint
Operator screenshot shows CueWire E (dry validation) in Steam voice input
selector. Ctrl+C native interrupted=true, foreground=true, supervisor
interrupted=true, native_reaped=true, complete_session_verified=false.
Post-stop wpctl shows physical default source unchanged and no E source
or capture client; pgrep output empty. This accepts ordinary observed
foreground teardown and visibility, not arbitrary hard kill, every
restart scenario, or full EOF verification. User reports success.

Native input 1130240, returned 1127680, publication 1128192, raw tail
2048. E published 530944, original bypass 597248 in 671 blocks,
discarded late E returns 596736, remaining returned ring 0.
Publication age 41106890..58741741 ns. Successful graph block sizes
256..1024, startup silence 3072 frames, first E ready 256, ring peak
512, raw ring peak 3072. No flagged input, no buffer, clock, raw
deadline fault or native PCM mismatch. Supervisor verified 1128704
input prefix samples and wrote same number to return pipe; manual
interrupt intentionally does not verify terminal tail. Bypass share
597248/1128192 (~52.94%). Active correction remains disabled.
Steam visibility and process cleanup do not independently prove
consumer PCM identity or active suppression quality.

## Change
Request 1024 on streams as before, but actual graph quantum is
negotiated and can change. Prior foreground startup depended on
first wet request size; small initial requests can choose a shallow
publication lead. For foreground only, first PCM now requires raw
available >= current request + 3072 frames and wet available >=
current request + existing BRIDGE_RESERVE (build zero). The 3072
raw-frame lead after first publication is a sample-coordinate
initialization criterion (64 ms nominal), not an additional wet
reserve or a guarantee of measured latency. Quantization and graph
scheduling can add delay. Once started, old deadline policy unchanged:
no extra wait, whole-block exact original bypass and late prefix
discard. No forced graph rate or quantum, no global settings.
Startup EMPTY bounded by 8192 frames and 128 requests, no post-start
silence. Both rings stay bounded to 8192. Finite experiments retain
old startup path and old eight-request limit. New report fields
foreground_initial_raw_lead_frames, first_raw_remaining_frames,
min_raw_remaining_frames, max_raw_remaining_frames distinguish raw
lead from wet queue. First value after initial publication must be
at least 3072 on new foreground build. This is not a steady-state
lower bound when scheduling changes.

## Tests
Exact local header blob ae161b0dae9a3d362329030178c0cc83e1ca33d4,
dependencies verified blobs ea1aa611d5eba1525b9a6f8a0011cedc4196a478
and 0b97e0c5c2609a6d64a3699ddc39dab99e2de604.
Compiled -Wall -Wextra -Werror, and separately combined ASan/UBSan.
All passed. Constructed 3000-cycle schedules starting 256/512/1024
then alternating 256/512/1024, fixed 2304-frame return lag:
1778176 + 1786112 + 1801984 = 5366272 exact frames, zero bypass.
Separate 3072-frame test forces 1024-frame bypass then recovery;
both startup limits verified. Not real PipeWire, actual E timing or
worst-case scheduling. Full C client not compiled locally (headers
absent).

    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 -DCUEWIRE_M92_STARTUP_SELFTEST tools/voice_m92_startup.h -o .audit/m9-native/startup-selftest
    .audit/m9-native/startup-selftest
    cc -std=gnu11 -O2 -Wall -Wextra -DBRIDGE_RESERVE=0 tools/voice_m91_pw_deadline_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-deadline-live-v2

Launch existing run-e pointing to v2. Test Steam voice settings
with same explicit mic and no private speech, then Ctrl+C.
Check bypass fraction and actual measured age, first raw remaining,
fault counters, and cleanup. Do not optimize endlessly; aim for
reliable E availability rather than exact 50 ms. No keyboard
access or active correction in this checkpoint. Next integrate
active processing with separate validation of dry/wet transitions;
sound cues and display remain separate. No changes to Python,
Rust, old binaries, device settings or compositor bindings.
