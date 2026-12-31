# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import unittest

from core import pipeline, store
from core.embedder import NotEnoughSpeechError

from tests.helpers import PipelineTestCase, embedding_output


class IngestOutcomeTest(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.demo = self.root / "match.dem"
        self.demo.write_bytes(b"demo")

    def ingest(self) -> dict[str, str]:
        _, _, stats = pipeline.ingest_demo(self.demo)
        return {stat["steamid"]: stat["status"] for stat in stats}

    def embed_with(self, error: Exception, only_for: str = ""):
        def embed(path):
            if only_for in str(path):
                raise error
            return embedding_output()

        self.embed = embed

    def test_total_failure_raises_with_the_cause(self):
        self.voices = {"one": 10.0, "two": 10.0, "short": 0.5}
        self.embed_with(OSError("model not found"))

        with self.assertRaisesRegex(
            pipeline.EmbeddingFailedError, r"2 failed.*model not found"
        ):
            self.ingest()

        self.assertIsNone(store.get_demo(1))

    def test_partial_failure_keeps_the_voices_that_worked(self):
        self.voices = {"one": 10.0, "two": 10.0}
        self.embed_with(OSError("unreadable"), only_for="_one.wav")

        self.assertEqual(self.ingest(), {"one": "error", "two": "embedded"})
        self.assertEqual(len(store.embeddings_for("two")), 1)

    def test_only_short_clips_is_not_a_failure(self):
        self.voices = {"short": 0.5, "mostly silence": 10.0}
        self.embed_with(NotEnoughSpeechError("1.0s left"))

        self.assertEqual(
            self.ingest(),
            {"short": "skipped_short", "mostly silence": "skipped_short"},
        )

    def test_already_ingested_demo_is_not_a_failure(self):
        self.assertEqual(self.ingest(), {"player": "embedded"})
        self.embed_with(OSError("model not found"))
        self.assertEqual(self.ingest(), {"player": "skipped"})


if __name__ == "__main__":
    unittest.main()
