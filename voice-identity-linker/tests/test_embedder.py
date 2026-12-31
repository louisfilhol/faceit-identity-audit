# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import sys
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
from core import audio, embedder


class NotEnoughSpeechTest(unittest.TestCase):
    def test_a_clip_that_is_mostly_silence_has_its_own_error(self):
        speech = audio.SpeechAudio(
            wav=np.zeros(8000, dtype=np.float32),
            sample_rate=16000,
            preprocessing="silero-vad",
            raw_seconds=20.0,
            speech_seconds=0.5,
            speech_ratio=0.025,
            segment_count=1,
        )
        with (
            patch.dict(sys.modules, {"torch": MagicMock()}),
            patch.object(embedder, "_load"),
            patch.object(audio, "prepare_speech", return_value=speech),
            self.assertRaises(embedder.NotEnoughSpeechError),
        ):
            embedder.embed_file_detailed("player.wav")


if __name__ == "__main__":
    unittest.main()
