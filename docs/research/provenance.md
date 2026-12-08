# Provenance and dependency ledger

Scope: source inspection at `7f01096f86880304651712eede41e1f3b5add580`. This is classification and
attribution, not a new license certification. Historical license descriptions
come from the original [model matrix](../voice-license-and-model-matrix.md),
[open-source survey](../open-source-voice-research-2026-11.md) and
[M2 survey](../voice-research-M2-restoration-beyond-denoise.md).
Exact upstream versions, notices, model checkpoint terms and redistribution
rights must be checked separately before release.

## A. Current runtime and measurement

| Upstream | Actual role | Attribution boundary |
| --- | --- | --- |
| [Rust](https://www.rust-lang.org/) standard library | PCM mixer, supervisor | CueWire code; Cargo has no third-party Rust crates. |
| [Python](https://www.python.org/) | TUI, launcher, F supervisor | Standard library operator path; F requires NumPy/SciPy. |
| [NumPy](https://numpy.org/) | Arrays, masks, finite checks, rint rounding | External numerical primitives, not CueWire inventions. |
| [SciPy](https://scipy.org/) | Hann, FFT/STFT, median operations | CueWire specializes/orchestrates these primitives; exact installed versions matter. |
| [PipeWire](https://pipewire.org/) / [WirePlumber](https://pipewire.pages.freedesktop.org/wireplumber/) | Graph, native client, pw CLI transport, default inspection | External server/session APIs; native binary links libpipewire-0.3. |
| [FFmpeg](https://ffmpeg.org/) | Decode/resample, ebur128 measurement | EBU R128/ITU-R BS.1770 analysis external; gain policy CueWire. Build-specific license review required. |
| [Hyprland](https://hypr.land/) / systemd | Dynamic Lua handles, transient user scope | External lifecycle mechanisms; behavior requires physical testing. |
| [wl-clipboard](https://github.com/bugaevc/wl-clipboard) | Optional explicit one-shot clipboard read | No clipboard watcher or runtime model. |

Historical [voice_ab_requirements.txt](../../tools/voice_ab_requirements.txt)
pins numpy 2.3.5, scipy 1.17.0, soundfile 0.13.1, noisereduce 2.0.1.
Not evidence that the current local interpreter matches those versions or
that all packages are required for F. Inventory actual dependencies.

## B. External research candidates, not F runtime dependencies

| Project | Role/outcome | Rights status |
| --- | --- | --- |
| [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) | M4 offline compensated cleaner; historical Rust CLI 0.5.6. | Historical MIT/Apache-2.0 code/weights statement; verify actual binary/model. |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) / DPDFNet2 | M4 offline soft denoiser, 12 dB cap. | Recover pinned model from original manifests, review exact terms. |
| [RNNoise](https://github.com/xiph/rnnoise) | Neural realtime baseline and earlier auditions. | Historical BSD-3 code; weights separate. |
| [ClearerVoice-Studio](https://github.com/modelscope/ClearerVoice-Studio), [Resemble Enhance](https://github.com/resemble-ai/resemble-enhance), [VoiceFixer](https://github.com/haoheliu/voicefixer) | Offline restoration alternatives. | Code, models and datasets separate. |
| [LavaSR](https://github.com/ysharma3501/LavaSR), [FlowHigh](https://github.com/jjunak-yun/FLowHigh_code), [AP-BWE](https://github.com/yxlu-0102/AP-BWE), [audiosronnx](https://github.com/TigreGotico/audiosronnx) | M2 bandwidth reconstruction; tested variants inferior to accepted baseline. | Research; no weights bundled. |
| [SGMSE](https://github.com/sp-uhh/sgmse), [Sidon](https://github.com/sarulab-speech/Sidon), GAP-URGENet, MossFormer2-SR | Survey / proposed or partial adapters. Do not claim all tested. | Model-specific checks. |
| [Demucs](https://github.com/facebookresearch/demucs), [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator), RoFormer | Music source separation; not current mic runtime. | Individual checkpoint terms. |
| [SpeexDSP](https://github.com/xiph/speexdsp) | Actual offline M5 AEC and real/zero reference controls. | Exact tested library version/notice pending; no live F dependency. |
| WebRTC AEC3 | External comparison proposal. | No accepted implementation claim. |

M1 exact upstream chain remains unresolved in this public synthesis until
private verified ordered keys and checkpoint information are available.
Do not infer from shortlisted models or M4. No new private audio export.

## C. Established mathematics vs project contributions

Established concepts: PCM quantization, FIR convolution, STFT/FFT, Hann
windows, median harmonic/percussive separation, spectral masks, energy/RMS,
periodicity, bounded buffers, absolute sample coordinates, interpolation,
loudness normalization. Later bibliographic review should include Harris
(1978), On the use of windows for harmonic analysis with the discrete Fourier
transform; FitzGerald (2010), Harmonic/Percussive Separation Using Median
Filtering; EBU R128 and ITU-R BS.1770. These are literature anchors, not
evidence that the historical implementation copied code from those papers.

Project-specific engineering decisions: protected permission mask with exact
off-mask sample selection; M6/M8 experiment series; compact E parameters,
bounded scheduling and sparse specialization; F acoustic-only mask; native
coordinate deadline fallback and integer wet taper; independent local/send
mixer; scoped hotkey lifecycle. No claim of mathematical novelty or patent
priority follows from this list.

## D. Inspected source pins

Git blob IDs are SHA-1, not SHA-256, signatures, or new execution results.

| Source | Git blob |
| --- | --- |
| tools/voice_m92_acoustic_mask.py | f88fa67233612e3197cb7785d4eea657a290c350 |
| tools/voice_m89_sparse.py | 237b39a2b2ba0b9aa9420c5a0dbf9bb02aa57e9d |
| tools/voice_m88_compact.py | 9f9b6ac4de15201f1d88aca8ce837a220bf25121 |
| tools/voice_m87_base_mix.py | 6e3a474e12fd03bb4cd05765805557631bbfe6fb |
| tools/voice_m91_deadline.h | ea1aa611d5eba1525b9a6f8a0011cedc4196a478 |
| tools/voice_m91_pw_deadline_bridge.c | 8c2a1d3cf56082ef4265343064e90771eaeccedb |
| tools/cuewire_acoustic_session.py | 75f2a03f7d06d86de656036ed4fba05f6bfdfc61 |
| src/mixer/engine.rs | 416d2760f9764e20a09d218c615bef5ab37b6bf7 |
| src/mixer/normalization.rs | 56ab58fd1a7b582f42ffea5f46ff50ed31193d3c |
| LICENSE | ccebb4fce3058d7881e0bfeaeb56988e58ff80b8 |

Full source pin: accepted commit above. Generate tracked SHA-256 inventory
locally using the audit script. MIT license of CueWire does not authorize
redistribution of model weights, audio, artwork or dependencies. Before a
release inspect actual package notices, FFmpeg build flags, tracked history
and distributed archive; .gitignore alone is not a privacy proof.
