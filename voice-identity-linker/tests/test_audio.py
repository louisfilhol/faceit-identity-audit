# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import shutil
import subprocess
import unittest
from unittest.mock import patch

import numpy as np
from core import audio

SR = 16000


class ExcerptTest(unittest.TestCase):
    def test_steady_speech_wins_over_a_single_shout(self):
        wav = np.full(60 * SR, 0.01, dtype=np.float32)
        wav[5 * SR : 6 * SR] = 1.0  # one shout in a quiet part
        wav[30 * SR : 40 * SR] = 0.2  # ten seconds of normal speech

        excerpt = audio.clearest_excerpt(wav, SR)

        self.assertEqual(len(excerpt), int(audio.CLIP_SEC * SR))
        self.assertGreater(float(np.median(excerpt)), 0.1)
        self.assertLess(float(excerpt.max()), 1.0)

    def test_a_short_voice_is_kept_whole(self):
        wav = np.ones(3 * SR, dtype=np.float32)
        self.assertEqual(len(audio.clearest_excerpt(wav, SR)), 3 * SR)


class EncodeClipTest(unittest.TestCase):
    speech = np.sin(np.arange(60 * SR) * 0.1).astype(np.float32) * 0.01

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_the_clip_is_a_small_mp3_of_at_most_ten_seconds(self):
        clip = audio.encode_clip(audio.clearest_excerpt(self.speech, SR))

        self.assertLess(len(clip), 100_000)
        decoded = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-f", "mp3", "-i", "pipe:0"]
            + ["-f", "f32le", "pipe:1"],
            input=clip,
            capture_output=True,
            check=True,
        ).stdout
        samples = np.frombuffer(decoded, dtype=np.float32)
        self.assertTrue(9.5 < len(samples) / SR <= 10.0, len(samples) / SR)
        self.assertGreater(float(np.abs(samples).max()), 0.5)  # made louder

    def test_no_clip_without_sound_or_ffmpeg(self):
        self.assertIsNone(audio.encode_clip(None))
        self.assertIsNone(audio.encode_clip(np.zeros(SR, dtype=np.float32)))
        with patch.object(audio.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(audio.encode_clip(self.speech))


if __name__ == "__main__":
    unittest.main()
