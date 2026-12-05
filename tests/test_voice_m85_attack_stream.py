"""Offline synthetic regressions, no hardware or private audio."""
import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import voice_m85_attack_stream as m


def collect(x, sizes):
    stream = m.AttackStream()
    parts = []
    i = 0
    while i < len(x):
        n = sizes[i % len(sizes)]
        parts.extend(stream.push(x[i:i+n]))
        i += n
    parts.extend(stream.finish())
    offset = 0
    for start, y in parts:
        if start != offset:
            raise AssertionError('noncontiguous output')
        offset += len(y)
    if offset != len(x):
        raise AssertionError('incorrect total length')
    return np.concatenate([y for _, y in parts]), stream


class AttackStreamTests(unittest.TestCase):
    def test_boundaries_and_fragmentation(self):
        rng = np.random.default_rng(20261205)
        for n in (512, 513, 2048, 2559, 2560, 2561, 48000, 48137):
            x = (rng.standard_normal(n)*.03).astype(np.float32)
            expected = m.short_reference(x)
            for sizes in ((137,), (512,)):
                with self.subTest(n=n, sizes=sizes):
                    actual, s = collect(x, sizes)
                    np.testing.assert_array_equal(actual, expected)
                    self.assertLessEqual(s.high_water, m.MAX_BUFFER)
                    self.assertEqual(s.buffered, 0)

    def test_future_cannot_change_already_emitted_prefix(self):
        rng = np.random.default_rng(77)
        x = (rng.standard_normal(8192)*.03).astype(np.float32)
        s = m.AttackStream()
        parts = []
        for i in range(0, m.BLOCK + m.CONTEXT, m.BLOCK):
            parts.extend(s.push(x[i:i+m.BLOCK]))
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0][0], 0)
        altered = x.copy()
        altered[m.BLOCK+m.CONTEXT:] *= -5
        for source in (x, altered):
            np.testing.assert_array_equal(parts[0][1], m.short_reference(source)[:m.BLOCK])

    def test_no_early_emission_and_silence(self):
        s = m.AttackStream()
        for _ in range(4):
            self.assertEqual(s.push(np.zeros(m.BLOCK, np.float32)), [])
        self.assertEqual(s.push(np.zeros(m.BLOCK-1, np.float32)), [])
        pieces = s.push(np.zeros(1, np.float32))
        self.assertEqual(len(pieces), 1)
        self.assertEqual(pieces[0][0], 0)
        np.testing.assert_array_equal(pieces[0][1], np.zeros(m.BLOCK))
        for _, y in s.finish():
            np.testing.assert_array_equal(y, np.zeros(len(y)))
        with self.assertRaises(RuntimeError):
            s.push(np.zeros(1))

    def test_invalid_input_preserves_stream_state(self):
        s = m.AttackStream()
        s.push(np.zeros(13))
        before = (s.received, s.emitted, s.buffered, s.high_water)
        for bad in (np.array([np.nan]), np.array([np.inf]), np.array([1.0]),
                    np.ones((2, 2)), np.zeros(m.BLOCK+1), np.array([1j])):
            with self.assertRaises(ValueError):
                s.push(bad)
            self.assertEqual((s.received, s.emitted, s.buffered, s.high_water), before)
        with self.assertRaises(ValueError):
            s.finish()
        self.assertFalse(s.closed)

    def test_impulses_at_block_and_hop_boundaries(self):
        x = np.zeros(16385, np.float32)
        for i in (0, 127, 128, 511, 512, 2047, 2048, 4095, 4096, 16384):
            x[i] = .5
        actual, s = collect(x, (1, 127, 511, 33))
        np.testing.assert_array_equal(actual, m.short_reference(x))
        self.assertLessEqual(s.high_water, m.MAX_BUFFER)

    def test_original_frozen_reference(self):
        from voice_m6_residual_comb import spectral_references
        rng = np.random.default_rng(7)
        t = np.arange(48000)/48000
        x = (.1*np.sin(2*np.pi*173*t)+.01*rng.standard_normal(len(t))).astype(np.float32)
        for i in (511, 2048, 4096, 17001, 47999):
            x[i] += .3
        attack, _, _ = spectral_references(x, x, np.zeros_like(x))
        actual, _ = collect(x, (137,))
        np.testing.assert_array_equal(actual, attack)

if __name__ == '__main__':
    unittest.main()
