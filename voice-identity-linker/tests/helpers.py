# SPDX-License-Identifier: AGPL-3.0-only
"""Shared test setup: private data directories and a pipeline without a model."""

import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
import numpy as np
from core import pipeline
from core.embedder import EmbeddingOutput
from core.models import Clip, ExtractionResult


class TempDataTestCase(unittest.TestCase):
    """Redirect every data path to a temporary directory."""

    def setUp(self) -> None:
        # The friends-monitor tests disable logging for the whole test run.
        self.addCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.NOTSET)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "data"
        for name, path in {
            "DATA_DIR": self.data,
            "DEMOS_DIR": self.data / "demos",
            "WAV_DIR": self.data / "wav",
            "DB_PATH": self.data / "voiceprints.db",
            "MIN_FREE_DISK_BYTES": 0,
        }.items():
            patcher = patch.object(config, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)


def embedding_output(windows: int = 1) -> EmbeddingOutput:
    vector = np.ones(192, dtype=np.float32)
    return EmbeddingOutput(
        vector=vector,
        chunk_vectors=(vector,) * windows,
        chunk_seconds=(30.0,) * windows,
        speech_seconds=30.0 * windows,
        raw_seconds=40.0 * windows,
        speech_ratio=0.75,
        preprocessing="silero-vad",
        segment_count=1,
    )


class PipelineTestCase(TempDataTestCase):
    """Replace csgove and the speaker model with fakes.

    `self.voices` maps SteamID -> seconds of audio in every "demo". The fake
    extractor writes one WAV per voice; `self.embed` can be replaced by a test.
    """

    def setUp(self) -> None:
        super().setUp()
        self.voices: dict[str, float] = {"player": 10.0}
        self.embed = lambda path: embedding_output()
        self.extracted: list[bytes] = []  # content of each demo handed to csgove
        self.wavs: list[Path] = []
        for module, name, fake in (
            (pipeline.extractor, "extract", self._extract),
            (pipeline.embedder, "embed_file_detailed", lambda path: self.embed(path)),
        ):
            patcher = patch.object(module, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _extract(self, demo_path, output_dir=None, demo_id=None) -> ExtractionResult:
        output_dir = Path(output_dir or config.WAV_DIR / Path(demo_path).stem)
        self.extracted.append(Path(demo_path).read_bytes())
        output_dir.mkdir(parents=True, exist_ok=True)
        clips = []
        for steamid, seconds in self.voices.items():
            wav = output_dir / f"{Path(demo_path).stem}_nick_{steamid}.wav"
            wav.write_bytes(b"audio")
            self.wavs.append(wav)
            clips.append(Clip(steamid, str(wav), seconds, nickname=f"nick {steamid}"))
        return ExtractionResult(demo_id=demo_id, wav_dir=str(output_dir), clips=clips)
