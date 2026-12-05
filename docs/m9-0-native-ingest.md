# M9.0c — bounded native PCM ingest and graph epoch diagnostics

## M9.0b acceptance

Operator supplied screenshot after 6077e24da6b661930d01799a751b8f2767b9bdaa.
1396 buffers of 1024 frames, 1429504 frames, 1396 valid cycle pairs,
1395 adjacent comparisons; zero tick/size mismatch, backwards,
rejected, breaks or overflow. Graph now minus buffer cycle exactly 0 ns
for all pairs. Graph/cycle step residual min -82336000 and max
4236176000 in ns*48000, approximately -1.715 and +88.254 microseconds.
Callback minus cycle 38377..528607 ns. No PTS header. These establish
observed graph/PCM coordinate consistency, not hardware acquisition
time or a drift bound. No raw timestamp series committed.

## New diagnostic

Separate executable based on accepted M9.0b. Request MAP_BUFFERS and
read actual mono S16_LE PCM temporarily into a 1024-byte stack block.
Each chunk is split into <=512 frames at absolute contiguous positions;
honor chunk offset modulo maxsize, including wrap. Reject invalid
alignment, size, null data, >8192 frames/chunk, or EMPTY/CORRUPTED flags;
discontinuous/corrupt header also stops. No invented PCM. The sink
checks sequential coordinates/counts and discards each block; no DSP,
audio file, playback, device changes, event acquisition or child
process. Aggregate peak magnitude, signed rail count and samples
outside the accepted DSP amplitude contract (abs >=32113) only.
Peak/rail count is not proof of ADC clipping. Old strict DSP amplitude
contract remains unchanged. No gain or normalization. No per-block
PCM or absolute timestamp output.

For each qualified graph observation (rate 1/48000, buffer cycle equal
to graph now, size equal to chunk frames), retain first and last
coordinates and four recent points. Compare exact residual
48000*(t_j-t_i)-1e9*(s_j-s_i), relative to epoch start and lags 1..4.
A break resets the epoch when observations are missing, inconsistent,
nonmonotonic or fail the qualification. Min/max aggregate across
epochs; inspect counts before interpreting the ranges. At 1024 frames
per cycle four lags span nominal 85.333 ms. Residual is signed
ns*48000; divide by 48000 for ns or by 1e9 for equivalent samples.
Graph-clock comparison, not a physical clock calibration or claim
about unobserved intervals. Native ok flag verifies capture and
count agreement, not calibrated timing.

References:
https://docs.pipewire.org/structpw__buffer.html
https://docs.pipewire.org/structpw__time.html
https://docs.pipewire.org/structspa__chunk.html
https://docs.pipewire.org/group__pw__stream.html

## Verification

Exact header blob 9b730b1907cec62fa7f7ec76bcf37bada9ec4769 matches
locally tested source. cc -std=gnu11 -O2 -Wall -Wextra -Werror
selftest passed, also passed with AddressSanitizer and UBSan.
17425 synthetic wrap/linear cases verified each byte independently,
including 1025 frame chunks, offset modulo buffer size, partial
blocks, amplitude contract and invalid alignment/size. Graph selftest
checks 1..4 lag counts, 1 ns residual and epoch reset. Native PipeWire
translation unit not compiled here (development headers absent);
first full test on Arch. No live DSP or event mapping yet.

    cd /data/cue-wire
    git pull --ff-only
    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_INGEST_SELFTEST tools/voice_m90_ingest.h -o .audit/m9-native/ingest-selftest
    .audit/m9-native/ingest-selftest
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m90_pw_ingest_probe.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-ingest-probe

Resolve same explicit physical input via fresh pw-dump and run
pw-ingest-probe SERIAL 30. Test ordinary speech and a few mechanical
clicks if desired; do not intentionally raise gain. No keyboard
identities or timing collected. Send aggregate JSON only.
If successful, proceed to calibration of anonymous events relative
to graph-labelled audio, without equating graph time with acquisition
time. Then independent live capture and playout ownership, teardown
Super+C. No automatic start or persistent settings. live_ready=false.
