# Current signal contract for the native DSP candidate

The default launch uses the [native microphone worker](native-startup.md). The M9.6e mathematical reference is preserved below.

## 1. Routing

~~~text
physical ALSA mic
 -> native PipeWire capture, bounded raw PCM16 ring
 -> C AcousticE strong worker in the bridge process
 -> native wet return / absolute coordinate dry fallback and taper
 -> intermediate cuewire-m91-e-source
 -> Rust 48 kHz f32 PCM mixer
 -> final CueWire Microphone (mono voice + music send) -> game
Local audio file -> validate/measure/decode -> mixer -> local stereo and game send
~~~

Without --acoustic use selected physical source directly. Digital cue does
not enter F. Physical leakage still possible. Final mic, not intermediate
F, is selected in game. [Session](../../tools/cuewire_acoustic_session.py),
[worker](../../tools/cuewire_dsp_worker.c), [PCM](../../src/pcm_live.rs).

## 2. F acoustic permission

Signed mono PCM16 x[n], 48 kHz. F uses 48-sample/1 ms acoustic evidence
rows; first positive transient after two known negatives starts onset p.
Unknown evidence cannot create onset; no keyboard identity or speech
absence claim. For lo=p-144, hi=p+1680:

    shape_p(n) = clip(min((n-lo)/144,(hi-1-n)/384),0,1)
    mask(n) = .5 * max_p shape_p(n)

Outside support, unknown rows, and EOF mask emission are dry.
Lookahead 1152 samples (24 ms), envelope 144/1680/384 samples
(3/35/8 ms). Rows <=25, peaks <=64.
[Mask](../../tools/voice_m92_acoustic_mask.py).

Inherited 240-sample frame policy: missing or distributed/held broadband
gain 0; periodic/held .25; otherwise capped .50. Unsmoothed F products
<=.125 periodic and <=.25 unclassified. Scheduler smooths permission across
frame boundaries, so do not treat these unsmoothed values as fixed
per-sample weights for an entire frame.
[Base policy](../../tools/voice_m87_base_mix.py),
[scheduler](../../tools/voice_m87_scheduler.py).

## 3. Spectral estimates

Hann STFT, median-dependent harmonic/percussive estimates, three parallel
references from raw rather than serially processed base.

| Reference | Window | Hop | Temporal radius | Frequency median |
| --- | ---: | ---: | ---: | ---: |
| HPSS | 1024 | 128 | 3 | 11 |
| Attack | 512 | 128 | 3 | 19 |
| Tail | 1024 | 128 | 4 | 11 |

Quadratic rises 650–1450, 1000–2000, 900–1850 Hz; high tapers
11500–13500, 12000–14000, 11000–13000 Hz respectively. Tail pitch guard,
unknown pitch protected below 4200 Hz per compact protocol.
[Compact](../../tools/voice_m88_compact.py),
[incremental](../../tools/voice_m85_incremental_stream.py).
The [native DSP](../../tools/cuewire_dsp.c) uses 256-sample tiles, a
240-sample evidence clock, 1440 samples of finalized gain lookahead and
an 8192-sample raw history ring. Dry tiles skip spectral synthesis. The
reference keeps its own cache bounds and SciPy transform checks.
[Sparse reference](../../tools/voice_m89_sparse.py), [fixed](../../tools/voice_m89_fixed.py).

## 4. Conditional PCM arithmetic

For finalized w[n], normalized HPSS H, attack A, tail T, first candidate:

    B_candidate = rint(x - 32768*w*H)

Select B only if w>0, finite and in signed PCM16 range; otherwise B=x.
Residual strong-profile candidate:

    C_candidate = rint(B - 32768*w*(1.125*A + .75*T))

Here B is the selected base. If abs(B)>32112, set residual weight zero.
Select C only if positive weight, finite and in range; otherwise C=B.
Copy raw/base and overwrite valid positions: zero mask exact without epsilon.
Overflow bypasses rather than clips. Two rounding stages cannot be
collapsed without proof. NumPy rint differs from C truncation. Spectral
input amplitude contract is stricter than full PCM16.
[Base](../../tools/voice_m87_base_mix.py),
[sparse join](../../tools/voice_m89_sparse.py),
[coefficients](../../tools/voice_m87_cascade.py).

## 5. Native transport

Raw and wet rings 8192 frames each, absolute monotonic coordinates.
Bounded startup EMPTY, first foreground PCM requires request+3072 raw
frames in active mode. The nominal 64 ms lead is a buffering parameter. Quantum variable. Late wet prefixes discarded, no moving them
to later sample positions. Active F publishes:

    g = min(previous_gain+1,128,remaining_wet_after_current)
    y = x + trunc_toward_zero((wet-x)*g/128)

Missing wet requires g=0 and publishes exact same-coordinate raw.
Last ready wet sample g=0. Integer product magnitude <=65535*128 =
8,388,480 (fits int32). Truncated interpolation cannot overshoot endpoints.
Fade bounds gain changes under valid contiguous-return invariant, not
arbitrary audio derivative or guaranteed click-free output.
Raw starvation, packet gap, clock fault or full worker failure fatal.
No restart. Counters distinguish output=wet+dry, remaining raw/returned
tails; interrupted session only checked prefix. [Active C](../../tools/voice_m92_active.h),
[startup](../../tools/voice_m92_startup.h), [deadline](../../tools/voice_m91_deadline.h).
See [formal model](../../formal/README.md) for proof boundary.

## 6. Mixer, safety and normalization

v=voice, L/R=stereo cue, u/l/s/m independently ramped voice/local/send/master
gains, N_s/N_l independent track plans.

    voice_pre = v*u*m
    music_pre = ((L*N_s+R*N_s)/2)*s*m
    send_pre = voice_pre+music_pre
    local_L = L*N_l*l
    local_R = R*N_l*l

Separate send/local safety states. Peak p (max of absolute stereo channels
for local). required=0.875/p when p>0.875 else 1; attenuation =
min(previous+1/4800,required). Multiply and clamp ±0.875 then cast f32.
7/8 sample ceiling (~-1.16 dBFS), not reconstructed true peak. Gain ramp
240 samples/5 ms, full-scale release 4800/100 ms.
[Engine](../../src/mixer/engine.rs).

FFmpeg ebur128 measures the decoded track. The managed launcher can defer cache misses to the live importer. Only confirmed plans are playable. For measured integrated L and
true peak P, target T=-20 send or -8.3 local:

    applied_dB = min(T-L,+6,-3-(P+.1))
    N = 10^(applied_dB/20)

.1 dB decimal-report margin, not estimator accuracy proof. Target/peak
policy on measured track, not final mix. Normalized startup local .8,
voice 1, send .35, master .8; unnormalized local .45. Invalid/silent
measurements refused. [Plan](../../src/mixer/normalization.rs),
[measurement](../../src/loudness_live.rs).

## 7. Operator lifecycle

Managed Python scope, verified owned native nodes, owner-only Unix socket,
dynamic Hyprland registrations scoped to session token and InvocationID,
outer guardian restores TTY/removes handles. No permanent configs/daemon.
Stop immediate; ambiguous single waits 400 ms, matching pair wins; Super+C
independent scope kill. Folder scan max 512 entries, private JSON under
ignored .audit. [Launcher](../../tools/cuewire_session.py),
[hotkeys](../../tools/cuewire_dynamic_hotkeys.py),
[router](../../src/main.rs), [workspace](../../tools/cuewire_workspace.py).
Implementation description only, not new physical verification.
