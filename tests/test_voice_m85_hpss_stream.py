"""C006 spectral reference only; synthetic, no hardware or private data."""
import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from voice_m85_incremental_stream import IncrementalStream, BLOCK
from voice_m6_percussive_hpss import harmonic_percussive_reference, add_event_limited_reference


def fixture(n):
    rng = np.random.default_rng(20261205)
    t = np.arange(n)/48000
    x = (.1*np.sin(2*np.pi*173*t)+.03*rng.standard_normal(n)).astype(np.float32)
    for j in (0, 255, 256, 511, 512, 4351, 4352, n-1):
        if j < n:
            x[j] += .3
    return x


def collect(x, sizes):
    s = IncrementalStream('hpss')
    parts = []
    i = j = 0
    while i < len(x):
        end = min(len(x), i+sizes[j % len(sizes)])
        parts.extend(s.push(x[i:end]))
        i, j = end, j+1
    parts.extend(s.finish())
    offset = 0
    for start, y in parts:
        assert start == offset and len(y) == min(BLOCK, len(x)-offset)
        offset += len(y)
    assert offset == len(x)
    return np.concatenate([y for _, y in parts]), s


class HPSSStreamTests(unittest.TestCase):
    def test_frozen_reference_exact_and_fragmented(self):
        for n in (48000, 48001, 48137, 96017):
            x = fixture(n)
            expected, _ = harmonic_percussive_reference(x)
            for sizes in ((512,), (137,), (1, 127, 511, 33)):
                with self.subTest(n=n, sizes=sizes):
                    actual, s = collect(x, sizes)
                    np.testing.assert_array_equal(actual, expected)
                    self.assertEqual(s.analysis_frames, (n+255)//256+1)
                    self.assertEqual(s.synthesis_frames, s.analysis_frames)
                    self.assertLessEqual(s.high_water_frames, 19)
                    self.assertLessEqual(s.high_water_samples, 2048+BLOCK)
                    self.assertLessEqual(s.high_water_output, 2*s.context+2*BLOCK+s.window)
                    self.assertEqual(s.high_water_guards, 0)
                    self.assertEqual(len(s._samples)+len(s._frames)+len(s._acc)+len(s._norm), 0)

    def test_prefix_schedule_and_future(self):
        s = IncrementalStream('hpss')
        self.assertEqual(s.context, 4352)
        x = fixture(48001)
        limit = BLOCK+s.context
        for i in range(0, limit-1, BLOCK):
            self.assertEqual(s.push(x[i:min(i+BLOCK,limit-1)]), [])
        parts = s.push(x[limit-1:limit])
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0][0], 0)
        expected, _ = harmonic_percussive_reference(x)
        np.testing.assert_array_equal(parts[0][1], expected[:BLOCK])
        x[limit:] *= -1
        changed, _ = harmonic_percussive_reference(x)
        np.testing.assert_array_equal(parts[0][1], changed[:BLOCK])

    def test_silence_and_short_eof(self):
        # Frozen public function requires >=48000; only silence identity
        # and fragmentation are asserted in the extended short domain.
        for n in (2048, 2049, 4863, 4864, 4865, 48001):
            x = np.zeros(n, np.float32)
            np.testing.assert_array_equal(collect(x, (137,))[0], x)
            x = fixture(n)
            np.testing.assert_array_equal(collect(x, (137,))[0], collect(x, (512,))[0])

    def test_frozen_pcm16_mixer_block_equivalence(self):
        x = fixture(48137)
        raw = np.rint(x*32768).astype('<i2')
        mic = raw.astype(np.float64)/32768.
        mask = ((np.arange(len(x))//391)%3 != 0).astype(np.float32)*.75
        protect = ((np.arange(len(x))//271)%4 != 0).astype(np.float32)*.9
        baseline = raw.copy()
        baseline[mask!=0] = np.rint(raw[mask!=0]*.9).astype('<i2')
        ref, _ = harmonic_percussive_reference(mic)
        expected = add_event_limited_reference(raw, baseline, ref, mask, protect)
        inc, _ = collect(mic, (137,))
        out = {name: [] for name in expected}
        for i in range(0, len(x), BLOCK):
            sl = slice(i,i+BLOCK)
            got = add_event_limited_reference(raw[sl], baseline[sl], inc[sl], mask[sl], protect[sl])
            for name, pcm in got.items():
                out[name].append(pcm)
        for name, blocks in out.items():
            pcm = np.concatenate(blocks)
            np.testing.assert_array_equal(pcm, expected[name])
            np.testing.assert_array_equal(pcm[mask==0], raw[mask==0])
            np.testing.assert_array_equal(pcm[protect==0], baseline[protect==0])

    def test_invalid_input_and_guards(self):
        s = IncrementalStream('hpss')
        s.push(np.zeros(13))
        before = (s.received,s.emitted,s.analysis_frames,s.synthesis_frames)
        for x, g in ((np.zeros(1), np.zeros((1,3))), (np.array([np.nan]),None), (np.zeros(513),None)):
            with self.assertRaises(ValueError):
                s.push(x,g)
            self.assertEqual((s.received,s.emitted,s.analysis_frames,s.synthesis_frames),before)
        with self.assertRaises(ValueError):
            s.finish()
        self.assertFalse(s.closed)

if __name__ == '__main__':
    unittest.main()
