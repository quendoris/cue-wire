# Native microphone processing and startup timing

This is a candidate for workstation testing. The 40 ms launch target and
end-to-end microphone latency have yet to be measured on Arch with Hyprland,
PipeWire, the user's devices and the game.

## Running the prepared build

From a clean Git checkout after updating the branch, run the following.

```bash
./run --prepare --refresh
./run
```

Use `--library-dir /absolute/path` on the first launch if no folder is saved.
Close normally with Ctrl+C. Start again with `./run` alone.
The prepared runtime uses the Rust mixer and a native C microphone worker.
The Python standard library handles the terminal, supervision and graph checks.
The optional reference implementation keeps its original pinned dependencies.
The native path never probes these packages and skips wheel and venv setup.
The explicit `--bootstrap` command builds from source again on every launch.

## Reading the measurements

```bash
python3 -m json.tool .audit/last-startup.json
```

The report is replaced after the first interactive frame of a managed launch.
It survives normal exit. If a launch fails earlier, the previous report remains.
Use the interrupted session journal under `.audit/crashes` for that case.
The report contains numeric timings and counts only.

* `elapsed_ms` runs from the Bash entry timestamp through the first successful
  stdout flush of the interactive workspace. If no Bash timestamp is available,
  timing begins in the launcher. Terminal emulation and monitor scanout after
  that write are outside this measurement.
* `offsets_ms` contains cumulative offsets. Subtract consecutive timestamps to
  isolate preparation, scope setup, hotkeys, library checks, device resolution,
  microphone registration, mixer startup and workspace restoration.
* `tty_ms`, `render_ms` and `write_ms` measure terminal setup, first frame
  computation and the write plus flush. The verification line covers only
  artifact validation. The microphone ready line covers graph ownership.
* `native_dsp` is 1 for the in-process C worker and 0 for the optional
  Python reference. The Runtime panel shows the selected backend when
  the mixer reports a connected acoustic input.
* `cache_hits`, `cache_misses` and `deferred` describe initial library work.
  Changing the engine binary invalidates old measurements. Check the first
  launch after an update separately from the next launch with a warm cache.

The managed workspace uses verified cache entries immediately. Other tracks
go to the existing single low-priority importer after the first frame. Strict
SHA verification also runs there. Startup reserves the original slot IDs and
prioritizes saved bindings. Each group becomes active only after every path
has a confirmed plan. Edits supersede pending restoration. Unsupported tracks
never receive an unmeasured gain. Legacy profiles with the same path in
multiple slots keep eager loading because live import requires unique paths.
Folder updates still use inotify. There is no periodic directory scan.

## Playback under load

The live mixer reads up to 48,000 stereo frames (375 KiB) ahead from the
current decoder. The first 960 frames (20 ms of source audio) still suffice
to start or resume a cue. A short file can start as soon as EOF is confirmed.
Stop and replacement clear decoded music immediately. The existing five
millisecond transition applies to music only. The offline scheduler keeps
its original 4,800-frame limit.

Audio I/O wakes the mixer as soon as a useful pipe is ready. An idle wait
times out after 1 ms to check controls. Local playback and the game send
share a single render clock. If one pipe is blocked, its bounded queue can
retain up to 1,200 already mixed frames (25 ms). The other output can keep
moving within that limit. The mixer tries writes immediately, including the
last block of each turn. Pending mixed audio can delay an audible stop under
backpressure. PipeWire, device and OS pipe buffering are additional.
The 750 ms transport stall check remains in place.

After a normal managed exit, inspect the latest available report.

```bash
python3 -m json.tool .audit/last-playback.json
```

* `cue_underruns` counts music starvation events. `music_peak_frames`
  records the largest decoded reserve reached in this session.
* `pump_gap_us` measures the longest gap between mixer turns during a cue.
  `capture_gap_us`, `send_gap_us` and `local_gap_us` measure the largest
  observed intervals between input or output progress. These include
  normal PipeWire block timing. They cannot identify hardware dropouts.
* `send_backlog_frames` and `local_backlog_frames` show peak pending frames
  after writes. A peak of 1,200 means that branch used the entire queue.
* Optional `bridge` counters describe microphone timing and correction
  over the full session. See the capture timing section below.

Only numeric counters survive normal cleanup. A crash, emergency stop or
missing summary can leave the previous report in place. Check the file
time before interpreting it. Crash journals are kept separately.

The offline tests simulate an 800 ms decoder interruption, short writes,
different output speeds, and rapid stop and replacement. CI also runs the
Rust mixer and FFmpeg with two competing processes on one CPU, feeding
synthetic input through pipes and comparing both outputs byte for byte.
The test uses stand-ins for the physical audio endpoints. It cannot measure
device latency or guarantee uninterrupted playback during CPU starvation.

## Recovery after a killed terminal

Super+C targets the marked CueWire scope. A compositor action such as
Super+Shift+C can kill a terminal without running the guardian's cleanup.
The next managed launch and explicit preparation serialize on the same
private lock. They require an inactive scope before removing a stale endpoint.
The path must be a single-link, owned 0600 socket with a refused connection,
no matching kernel socket and unchanged identity. A live session, a socket
bound before listen, an unknown file or an uncertain check blocks recovery.
The next managed launch also checks session-tagged temporary key registrations
and preserves unfinished crash evidence. No automatic relaunch occurs.

## Processing contract and tests

[Native DSP](../../tools/cuewire_dsp.c) implements the strong live path
with onset masking, periodic and broadband guards, STFT, frequency and time
medians, HPSS, attack and tail suppression and two checked PCM16 rounding
steps. The raw signal at absolute magnitude above 32112 is preserved.
[The worker](../../tools/cuewire_dsp_worker.c) uses two bounded 16-slot
queues inside the bridge. Only the processing thread can wait for a slot.
[The bridge](../../tools/voice_m91_pw_deadline_bridge.c) retains
same-coordinate dry fallback and acknowledged timeline resets. The output
clock remains independent of the worker. No microphone PCM is sent to Python
in native mode.

## Capture timing

The time on a [queued capture buffer](https://docs.pipewire.org/structpw__buffer.html)
can differ from the [latest driver cycle](https://docs.pipewire.org/structpw__time.html)
when a callback runs late. Both live acoustic backends index valid mono S16
PCM at 48 kHz by the number of frames actually delivered. A clock discrepancy
only changes the timing diagnostics. The bridge never skips, duplicates or
inserts samples to align with a snapshot. It compares adjacent ticks only
when both snapshots match their buffers, using the previous block length.
This cannot establish whether the device lost samples before delivery.

Dry validation still fails on the first clock discrepancy. Invalid formats,
corrupt or discontinuous chunks, raw ring exhaustion, transport errors and
disconnects remain fatal in live capture.

Read the bridge summary on exit or the crash journal's `acoustic.log`.
`clock_warnings` counts affected live buffers. Individual counters may
overlap when a snapshot differs in both time and size. `clock_faults` counts
terminal clock failures. `clock_last_*` records the last discrepancy and the
previous matched tick if available. Zero previous frames means no anchor.
`publication_age_max_frame` identifies the output sample that waited the
longest inside the bridge. These fields contain no audio.

CI exercises the real input callback with synthetic buffers, injected clock
discrepancies and an identity worker. It compares every published byte and
checks the 3072-frame raw reserve across varying block sizes. This test does
not require a running PipeWire server.

## Offline checks

```bash
python3 -B -m unittest discover -s tests -p 'test_cuewire_*.py'
```

For an offline numerical comparison, run the following with the reference
environment (NumPy 2.3.5 and SciPy 1.17.0) and a local C compiler.

```bash
python3 -B tests/cuewire_native_reference.py
```

The six deterministic signals include silence, broadband noise, isolated
clicks, two steady pitches with clicks and a changing harmonic series with
noise bursts. This run compared 1,190,656 published samples. One differed
by one PCM16 unit. Onset counts, active tiles and nonzero weights for the
published prefix matched. Native output was identical at different fragment
sizes. The unpublished live tail is excluded. Other compilers, recordings
and listening conditions still require testing. Optional arguments accept
local mono PCM16 WAVs at 48 kHz up to 60 seconds each. The comparison opens
no audio devices and makes no recordings.

For a live A/B check with an existing pinned interpreter, explicitly select
the reference path with `./run --prepare --refresh --acoustic-python /absolute/path/to/python`.
A plain `./run --prepare --refresh` returns to the native worker. Retain the
normalizer settings for the comparison. Check speech, keyboard clicks,
music transitions, rapid hotkeys, terminal closure and immediate manual
restart while the game is connected.
