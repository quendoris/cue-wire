"""Incremental exactness, frame-count and resource regression tests."""
import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from voice_m85_incremental_stream import IncrementalStream, BLOCK
from voice_m85_attack_stream import short_reference
from voice_m85_tail_stream import long_reference


def fixture(kind, n, seed=20261205):
    s = IncrementalStream(kind)
    rng = np.random.default_rng(seed)
    x = (rng.standard_normal(n)*.04).astype(np.float32)
    g = np.column_stack((rng.uniform(90, 470, s._ceil(n)+1),
                         rng.integers(0, 2, s._ceil(n)+1),
                         rng.integers(0, 2, s._ceil(n)+1)))
    return x, g


def collect(kind, x, g, sizes):
    s = IncrementalStream(kind)
    parts = []
    i = j = 0
    while i < len(x):
        end = min(len(x), i+sizes[j % len(sizes)])
        parts += s.push(x[i:end], None if kind == 'attack' else g[s._ceil(i):s._ceil(end)])
        i, j = end, j+1
    parts += s.finish(None if kind == 'attack' else g[-1:])
    offset = 0
    for start, y in parts:
        assert start == offset
        assert len(y) == min(BLOCK, len(x)-offset)
        offset += len(y)
    assert offset == len(x)
    return np.concatenate([y for _, y in parts]), s


def reference(kind, x, g):
    return short_reference(x) if kind == 'attack' else long_reference(x, g)


class IncrementalTests(unittest.TestCase):
    def test_exact_boundaries_and_fragmentation(self):
        for kind in ('attack', 'tail'):
            k = IncrementalStream(kind)
            for n in (k.window, k.window+1, k.context+BLOCK-1,
                      k.context+BLOCK, k.context+BLOCK+1, 48137):
                x, g = fixture(kind, n)
                expected = reference(kind, x, g)
                for sizes in ((137,), (512,), (1, 127, 511, 33)):
                    with self.subTest(kind=kind, n=n, sizes=sizes):
                        actual, s = collect(kind, x, g, sizes)
                        np.testing.assert_array_equal(actual, expected)
                        self.assertEqual(s.analysis_frames, s._ceil(n)+1)
                        self.assertEqual(s.synthesis_frames, s.analysis_frames)

    def test_impulses_silence_and_tones(self):
        for kind in ('attack', 'tail'):
            n = 16001
            k = IncrementalStream(kind)
            x, g = fixture(kind, n)
            x[:] = 0
            np.testing.assert_array_equal(collect(kind, x, g, (512,))[0], x)
            for j in (0, k.hop-1, k.hop, 511, 512, k.context-1, k.context, n-1):
                x[j] = .5
            x += (.1*np.sin(2*np.pi*173*np.arange(n)/48000)).astype(np.float32)
            np.testing.assert_array_equal(collect(kind, x, g, (137,))[0], reference(kind, x, g))

    def test_prefix_schedule_and_future_invariance(self):
        for kind in ('attack', 'tail'):
            s = IncrementalStream(kind)
            n = 16001
            x, g = fixture(kind, n)
            limit = s.context+BLOCK
            parts = []
            for i in range(0, limit-1, BLOCK):
                j = min(i+BLOCK, limit-1)
                parts += s.push(x[i:j], None if kind == 'attack' else g[s._ceil(i):s._ceil(j)])
            self.assertEqual(parts, [])
            parts = s.push(x[limit-1:limit], None if kind == 'attack' else g[s._ceil(limit-1):s._ceil(limit)])
            self.assertEqual(len(parts), 1)
            self.assertEqual(parts[0][0], 0)
            x[limit:] *= -2
            g[s._ceil(limit):] = 0
            np.testing.assert_array_equal(parts[0][1], reference(kind, x, g)[:BLOCK])

    def test_bounded_storage_and_single_evaluation(self):
        for kind in ('attack', 'tail'):
            x, g = fixture(kind, 96017)
            y, s = collect(kind, x, g, (512,))
            self.assertEqual(len(y), len(x))
            self.assertEqual(s.analysis_frames, s._ceil(len(x))+1)
            self.assertEqual(s.synthesis_frames, s.analysis_frames)
            self.assertLessEqual(s.high_water_frames, 2*s.radius+1)
            self.assertLessEqual(s.high_water_samples, s.window+BLOCK)
            self.assertLessEqual(s.high_water_output, 2*s.context+2*BLOCK+s.window)
            self.assertLessEqual(s.high_water_guards, s._ceil(s.context+s.window+BLOCK)+2)
            self.assertEqual(len(s._samples)+len(s._frames)+len(s._acc)+len(s._norm)+len(s._guards), 0)
            with self.assertRaises(RuntimeError):
                s.push(np.zeros(1))

    def test_invalid_input_does_not_advance(self):
        for kind in ('attack', 'tail'):
            s = IncrementalStream(kind)
            g = None if kind == 'attack' else np.zeros((1, 3))
            s.push(np.zeros(13), g)
            before = (s.received, s.emitted, s.analysis_frames, s.synthesis_frames, len(s._guards))
            for bad in (np.array([np.nan]), np.array([1.]), np.zeros(BLOCK+1), np.array([1j])):
                with self.assertRaises(ValueError):
                    s.push(bad, g)
                self.assertEqual((s.received, s.emitted, s.analysis_frames, s.synthesis_frames, len(s._guards)), before)
            if kind == 'tail':
                with self.assertRaises(ValueError):
                    s.push(np.zeros(256), np.array([[0,1,1]]))
            with self.assertRaises(ValueError):
                s.finish(g)
            self.assertFalse(s.closed)
            self.assertEqual((s.received, s.emitted, s.analysis_frames, s.synthesis_frames, len(s._guards)), before)

if __name__ == '__main__':
    unittest.main()
