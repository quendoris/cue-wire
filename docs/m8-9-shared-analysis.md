# M8.9b — exact shared compact spectral analysis

## M8.9a physical paced checkpoint

Operator provided complete report after 65817c96332e002c231620a92314f79268225964.
2127872 samples exactly match unpaced E, max 0 LSB, three accepted E
scenes exact. 159816 nonzero base weights, 154241 changed vs raw,
151983 residual changes, zero overflow and unsafe analysis.
Paced wall time 44.341892753 s, first regular output availability
49.473154 ms (not necessarily modified PCM). 8306 regular output
blocks and six EOF blocks. Regular availability min/p50/p95/p99/max
41.886504 / 51.298896 / 82.625155 / 121.065520 / 146.343732 ms.
60/80/100/120 ms budgets missed 1281/459/223/94 regular blocks,
zero EOF misses. Input-start lateness p99/max 67.265968/93.036695 ms.
Per-input service p50/p95/p99/max 6.746133/14.727375/18.653803/
28.814476 ms. Unpaced compute 26.233721833094023 s. This supports
paced PCM exactness but NOT live deadline acceptance. Separate
regression console or checksum verification not supplied. No private
audio, event identities/times or raw report copied into Git.

## Exact optimization

E HPSS and Tail consume the same raw PCM at window 1024, hop 128,
frequency median 11. Their analysis (window extraction, STFT, abs,
frequency median) is identical; their temporal median radii, spectral
masks and synthesis differ. SharedHPSS performs the inherited
analysis once and publishes the read-only (z,amp,perc) tuple with
absolute frame index. SharedTail consumes it exactly once and
maintains its independent counters, retention, guards, median and
synthesis. Same source and order guaranteed by inherited CompactStream
feed/finish calls (HPSS first, Tail last). No shared synthesis,
no gain/filter changes, no altered event completeness or output
schedule. Transfer queue checked empty after each paired feed
and finish, maximum 16 frames, no worker thread. Short dry EOF
retains the inherited behavior. Original CompactStream unchanged;
SharedCompactStream is explicit opt-in. Internal error requires
discarding instance.

For 2127872 input samples, expected 16625 analysis frames per
branch including EOF. Avoid 16625 duplicate STFT and frequency
median evaluations, i.e. one third of the three branch analysis
calls (not one third of all computations). Exact inherited
synthesis arithmetic and order unchanged. First-output schedule
remains 1920 input samples (2048 in 512-chunk replay).
No new latency reduction claimed until actual timing.

## Local verification

Shared module Git blob 5c5f97c10f6a75a2699e9169388d9a7e7a75b699
matches local source. Isolated numerical run used a transcription
of the repository's HPSS/Tail analysis, synthesis and ready-drain
math, not the whole checkout. Exact array equality across lengths
1024,1025,2049,12017,48017 and chunks 137,240,512, varied pitch
guards: 384792 compared reference sample values, zero differences.
Maximum observed transfer queue 5. Exploratory 48017-sample
two-branch run at chunk 240: original 0.415512229 s, shared
0.304622308 s (26.7% lower), not full engine or device measurement.
Five regression tests added; full integration and physical audit
pending Arch. Expected 106 tests if prior 101 unchanged.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56789]_*.py' -v

Stop on any red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m89_shared_audit.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-compact-listening-001 \
      --out .audit/voice-aec/M8-shared-audit-001

    cd .audit/voice-aec/M8-shared-audit-001
    sha256sum -c SHA256SUMS
    cat report.json

Both original and shared run paced, same 512 input chunk, same
exclusive event watermark n. Compare entire PCM exactly and three
accepted E scenes; report both timing distributions and avoided
analysis count. Sequential fixed order single runs are not a
controlled benchmark. No WAV export or playback, only private
aggregate report. No device access, settings edits, services,
or background tasks. Actual hardware clock mapping and transport
remain untested. Optimize worst-case service before choosing
playout buffer. Do not use 120ms as proven safe after prior misses.
Independent capture and Super+C process-tree teardown still
required before live activation.
