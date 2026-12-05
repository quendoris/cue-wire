"""Offline-only tests: no private audio or event capture."""
import sys
from pathlib import Path
import unittest
import numpy as np
from scipy import signal
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import voice_m85_tail_stream as m


def collect(x, g, sizes):
    s = m.TailStream()
    pieces = []
    i = j = 0
    while i < len(x):
        end = min(len(x), i+sizes[j % len(sizes)])
        pieces.extend(s.push(x[i:end], g[m._ceil_frames(i):m._ceil_frames(end)]))
        i, j = end, j+1
    pieces.extend(s.finish(g[-1:]))
    offset = 0
    for start, y in pieces:
        assert start == offset
        offset += len(y)
    assert offset == len(x)
    return np.concatenate([y for _, y in pieces]), s


def fixture(n):
    rng = np.random.default_rng(20261205)
    x = (rng.standard_normal(n)*.04).astype(np.float32)
    g = np.zeros((m._ceil_frames(n)+1, 3))
    g[:, 0] = 125 + np.arange(len(g)) % 80
    g[:, 1] = np.arange(len(g)) % 3 != 0
    g[:, 2] = np.arange(len(g)) % 4 != 0
    return x, g


class TailStreamTests(unittest.TestCase):
    def test_boundaries_fragmentation(self):
        for n in (2048, 2049, 5887, 5888, 5889, 12345):
            x, g = fixture(n)
            expected = m.long_reference(x, g)
            for sizes in ((137,), (512,)):
                with self.subTest(n=n, sizes=sizes):
                    actual, s = collect(x, g, sizes)
                    np.testing.assert_array_equal(actual, expected)
                    self.assertLessEqual(s.high_water, m.MAX_BUFFER)
                    self.assertLessEqual(s.guard_high_water, m._ceil_frames(m.MAX_BUFFER))
                    self.assertEqual(s.buffered, 0)

    def test_prefix_and_no_early_output(self):
        x, g = fixture(13001)
        s = m.TailStream()
        end = m.BLOCK+m.CONTEXT
        pieces = []
        for i in range(0, end, m.BLOCK):
            j = min(end-1, i+m.BLOCK)
            pieces.extend(s.push(x[i:j], g[m._ceil_frames(i):m._ceil_frames(j)]))
        self.assertEqual(pieces, [])
        pieces = s.push(x[end-1:end], g[m._ceil_frames(end-1):m._ceil_frames(end)])
        self.assertEqual(len(pieces), 1)
        altered, guards = x.copy(), g.copy()
        altered[end:] *= -2
        guards[m._ceil_frames(end):] = 0
        for xx, gg in ((x, g), (altered, guards)):
            np.testing.assert_array_equal(pieces[0][1], m.long_reference(xx, gg)[:m.BLOCK])

    def test_invalid_guard_is_transactional(self):
        s = m.TailStream()
        s.push(np.zeros(13), np.zeros((1, 3)))
        before = (s.received, s.emitted, s.buffered, s.high_water, s.guard_high_water)
        for g in (np.zeros((1, 3)), np.zeros((0, 2))):
            with self.assertRaises(ValueError):
                s.push(np.zeros(10), g)
            self.assertEqual((s.received, s.emitted, s.buffered, s.high_water, s.guard_high_water), before)
        for g in (np.array([[100, 2, 0]]), np.array([[0, 1, 1]]), np.array([[np.nan, 0, 0]])):
            with self.assertRaises(ValueError):
                s.push(np.zeros(256), g)
            self.assertEqual((s.received, s.emitted, s.buffered, s.high_water, s.guard_high_water), before)
        with self.assertRaises(ValueError):
            s.finish(np.zeros((1, 3)))
        self.assertFalse(s.closed)

    def test_impulses_and_silence(self):
        x, g = fixture(12345)
        x[:] = 0
        np.testing.assert_array_equal(collect(x, g, (512,))[0], x)
        for i in (0, 255, 256, 511, 512, 5375, 5376, 5887, 5888, len(x)-1):
            x[i] = .5
        np.testing.assert_array_equal(collect(x, g, (1, 127, 511, 33))[0], m.long_reference(x, g))

    def test_original_frozen_reference(self):
        from voice_m6_residual_comb import spectral_references, pitch_protection
        n = 48000+137
        x, _ = fixture(n)
        t = np.arange(n)/m.RATE
        original = (.18*np.sin(2*np.pi*173*t) + .03*np.sin(2*np.pi*346*t)).astype(np.float32)
        residual = x + original
        protection = ((np.arange(n)//1400)%3 != 0).astype(np.float32)
        _, expected, _ = spectral_references(residual, original, protection)
        _, seconds, _ = signal.stft(residual, fs=m.RATE, window='hann',
            nperseg=m.WINDOW, noverlap=m.WINDOW-m.HOP, boundary='zeros', padded=True)
        f0, confident, _ = pitch_protection(original)
        ids = np.clip(np.rint((seconds-.025)/.005).astype(int), 0, len(f0)-1)
        sample_ids = np.clip(np.rint(seconds*m.RATE).astype(int), 0, n-1)
        g = np.column_stack((f0[ids], confident[ids], protection[sample_ids]>.5))
        np.testing.assert_array_equal(m.long_reference(residual, g), expected)
        np.testing.assert_array_equal(collect(residual, g, (137,))[0], expected)

if __name__ == '__main__':
    unittest.main()
