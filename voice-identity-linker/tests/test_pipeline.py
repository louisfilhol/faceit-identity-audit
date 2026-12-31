# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import unittest
from unittest.mock import patch

import config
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


PLAYER = "76561198000000001"
OTHER = "76561198000000002"


class OptOutIngestTest(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.demo = self.root / "match.dem"
        self.demo.write_bytes(b"demo")
        self.voices = {PLAYER: 10.0, OTHER: 10.0}

    def ingest(self) -> dict[str, str]:
        _, _, stats = pipeline.ingest_demo(self.demo)
        return {stat["steamid"]: stat["status"] for stat in stats}

    def test_opted_out_player_is_skipped_until_they_opt_in(self):
        embedded = []
        self.embed = lambda path: embedded.append(path) or embedding_output()
        store.opt_out(PLAYER)

        self.assertEqual(
            self.ingest(), {PLAYER: "skipped_opted_out", OTHER: "embedded"}
        )
        self.assertEqual(len(embedded), 1)
        self.assertIsNone(store.get_player(PLAYER))
        self.assertEqual(store.embeddings_for(PLAYER), [])

        store.opt_in(PLAYER)
        self.assertEqual(self.ingest(), {PLAYER: "embedded", OTHER: "skipped"})

    def test_opting_out_while_being_embedded_stores_nothing(self):
        def embed(path):
            if PLAYER in path:
                store.opt_out(PLAYER)
            return embedding_output()

        self.embed = embed

        self.assertEqual(
            self.ingest(), {PLAYER: "skipped_opted_out", OTHER: "embedded"}
        )
        self.assertIsNone(store.get_player(PLAYER))
        self.assertEqual(store.embeddings_for(PLAYER), [])

    def test_kept_wavs_never_include_opted_out_players(self):
        def kept() -> list[str]:
            return sorted(path.name for path in config.WAV_DIR.glob("*/*.wav"))

        with patch.object(config, "DELETE_WAV_AFTER_EMBEDDING", False):
            store.opt_out(PLAYER)
            self.ingest()
        self.assertEqual(kept(), [f"match_nick_{OTHER}.wav"])

        store.opt_out(OTHER)
        self.assertEqual(kept(), [])


if __name__ == "__main__":
    unittest.main()
