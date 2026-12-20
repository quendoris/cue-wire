"""Optional offline parity check against AcousticE. No devices or session."""
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from voice_m92_acoustic_preview import AcousticE, read_pcm


def scenes():
    rng = np.random.default_rng(42)
    t = np.arange(96000) / 48000
    yield 'silence', np.zeros(len(t), dtype='<i2')
    yield 'broadband', rng.normal(0, 2300, len(t)).astype('<i2')
    for hz in (0, 164, 273):
        x = rng.normal(0, 16, len(t)) + 1700 * np.sin(2*np.pi*hz*t)
        for i in range(4560, len(x)-384, 3107):
            x[i:i+312] += rng.normal(0, 4000, 312) * np.exp(-np.arange(312)/67)
        x[13411:13413] = [-32768, 32767]
        yield f'clicks-{hz}', np.rint(x).clip(-32768, 32767).astype('<i2')
    # Time-varying harmonic series, quiet gaps, broadband vetoes and
    # overlapping attacks, exercising many wraps of the fixed-size caches.
    rng = np.random.default_rng(497)
    t = np.arange(48000*15) / 48000
    pitch = 123 + 77*np.sin(t*3.2) + 42*np.sin(t*7.3)
    phase = 2*np.pi*np.cumsum(pitch)/48000
    x = rng.normal(0, 24, len(t))
    x += (np.sin(t*7.5)+.4).clip(0, 1) * sum(
        (2800/i)*np.sin(phase*i) for i in range(1, 13))
    for _ in range(120):
        i = rng.integers(0, len(t)-5000)
        n = rng.integers(120, 5000)
        x[i:i+n] += rng.normal(0, rng.uniform(700, 9000), n) * np.exp(
            -np.arange(n)/rng.uniform(20, 2000))
    yield 'changing-pitch', np.rint(x).clip(-32768, 32767).astype('<i2')
    for path in sys.argv[1:]:
        yield Path(path).name, read_pcm(path)


def reference(x):
    engine = AcousticE()
    pcm = np.clip(x, -32112, 32112)
    out = np.empty_like(x)
    cursor = 0
    for a in range(0, len(x), 512):
        for pos, y in engine.push(pcm[a:a+512]):
            assert pos == cursor
            out[pos:pos+len(y)] = y
            cursor += len(y)
    # The live return does not publish the final, unconfirmed tail.
    peaks = pcm != x
    out[peaks] = x[peaks]
    published = engine.nonzero_weights - int(np.count_nonzero(engine._mix._weight))
    return out[:cursor], (engine._mask.onsets, engine.active_tiles, published)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / 'replay'
        subprocess.run(['cc', '-std=gnu11', '-O3', '-ffp-contract=off',
                        'tests/voice_native_replay.c', 'tools/cuewire_dsp.c',
                        '-lm', '-o', exe], check=True, cwd=ROOT)
        for name, x in scenes():
            expected, counts = reference(x)
            def run(chunk):
                p = subprocess.run([exe, str(chunk)], check=True, input=x.tobytes(),
                                   capture_output=True)
                return p.stdout, tuple(map(int, p.stderr.split()))
            data, stats = run(512)
            assert (data, stats) == run(137)
            if name == 'changing-pitch':
                for size in (1, 47, 240, 511):
                    assert (data, stats) == run(size)
            result = np.frombuffer(data, dtype='<i2')
            assert len(result) == len(expected), (name, len(result), len(expected))
            diff = np.abs(result.astype(np.int32) - expected)
            print(name, len(result), stats, counts, 'diff', np.count_nonzero(diff),
                  'max', diff.max(initial=0), flush=True)
            assert stats[:3] == counts and diff.max(initial=0) <= 1
            assert stats[3] == np.count_nonzero(result != x[:len(result)])


if __name__ == '__main__':
    main()
