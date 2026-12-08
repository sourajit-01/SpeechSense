from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

from ml.inference.asr import transcribe
from ml.preprocessing.audio import AudioError, RATE, augment, chunks, decode, is_silent, log_mel, prepare, rms

class AudioTests(unittest.TestCase):
    def test_stereo_pcm_is_resampled_and_limits_are_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            name = Path(folder) / "stereo.wav"
            audio = np.broadcast_to(np.arange(8000, dtype="<i2")[:, None], (8000, 2)).copy()
            with wave.open(str(name), "wb") as writer:
                writer.setparams((2, 2, 8000, 0, "NONE", "not compressed"))
                writer.writeframes(audio.tobytes())
            self.assertEqual(len(decode(name)), RATE)
            with self.assertRaises(AudioError):
                decode(name, max_seconds=0.2)

    def test_silence_skips_weights(self):
        result = transcribe(np.zeros(RATE, dtype=np.float32), identifier="unused-checkpoint")
        self.assertEqual(result["segments"], [])
        self.assertIsNone(result["language"])

    def test_windows_have_exact_coverage_and_context(self):
        duration = 70 * RATE
        windows = list(chunks(duration, seconds=24, overlap=4))
        self.assertEqual(windows[0].keep_start, 0)
        self.assertEqual(windows[-1].keep_stop, duration)
        for a, b in zip(windows, windows[1:]):
            self.assertEqual(a.keep_stop, b.keep_start)
            self.assertGreater(a.stop - b.start, 0)
        with self.assertRaises(ValueError):
            list(chunks(duration, seconds=8, overlap=4))

    def test_denoising_does_not_distort_clock(self):
        rng = np.random.default_rng(7)
        clean = np.zeros(RATE * 2, dtype=np.float32)
        clean[RATE:] = np.sin(np.arange(RATE) * 0.25) * 0.16
        noisy = (clean + rng.normal(0, 0.012, len(clean))).astype(np.float32)
        filtered = prepare(noisy, denoise=True)
        self.assertEqual(len(noisy), len(filtered))
        self.assertTrue(np.isfinite(filtered).all())
        self.assertLess(rms(filtered[:RATE]) / rms(filtered[RATE:]), rms(noisy[:RATE]) / rms(noisy[RATE:]))
        self.assertFalse(is_silent(filtered))
        self.assertEqual(log_mel(filtered).shape[0], 80)
        np.testing.assert_array_equal(augment(filtered, np.random.default_rng(4)),
                                      augment(filtered, np.random.default_rng(4)))

