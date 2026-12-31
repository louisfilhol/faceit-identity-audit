# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import shutil
import unittest
from dataclasses import replace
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

    def test_total_failure_raises_and_logs_the_cause(self):
        self.voices = {"one": 10.0, "two": 10.0, "short": 0.5}
        self.embed_with(OSError("model not found"))

        with (
            self.assertLogs("core.pipeline", "ERROR") as logs,
            self.assertRaisesRegex(pipeline.EmbeddingFailedError, "None of the voices"),
        ):
            self.ingest()
        self.assertIn("model not found", logs.output[0])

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

    def test_players_who_talked_too_little_are_remembered_as_not_usable(self):
        self.voices = {"one": 10.0, "short": 0.5, "mostly silence": 12.0}
        self.embed_with(
            NotEnoughSpeechError("1.5s left", speech_seconds=1.5),
            only_for="mostly silence",
        )

        self.ingest()

        demo, speaker_count = store.all_demos()[0]
        self.assertEqual((demo.name, speaker_count), ("match.dem", 3))
        self.assertEqual(
            [
                (s.steamid, s.nickname, s.speech_sec, s.usable)
                for s in store.speakers_in_demo(demo.id)
            ],
            [
                ("one", "nick one", 30.0, True),
                ("mostly silence", "nick mostly silence", 1.5, False),
                ("short", "nick short", 0.5, False),
            ],
        )

    def test_already_ingested_demo_is_not_a_failure(self):
        self.assertEqual(self.ingest(), {"player": "embedded"})
        self.embed_with(OSError("model not found"))
        self.assertEqual(self.ingest(), {"player": "skipped"})


class ConcurrentIngestTest(PipelineTestCase):
    """A second ingest of the same demo runs while the first one is embedding."""

    def setUp(self) -> None:
        super().setUp()
        self.demo = self.root / "match.dem"
        self.demo.write_bytes(b"demo")

    def _ingest_during(self, other_ingest) -> list[dict]:
        def embed(path):
            self.embed = lambda path: embedding_output()
            other_ingest()
            return embedding_output()

        self.embed = embed
        return pipeline.ingest_demo(self.demo)

    def test_the_failure_of_one_does_not_detach_the_voices_of_the_other(self):
        def failing_ingest():
            def fail(path):
                raise OSError("model not found")

            self.embed = fail
            with self.assertRaises(pipeline.EmbeddingFailedError):
                pipeline.ingest_demo(self.demo)

        demo_id, _, stats = self._ingest_during(failing_ingest)

        self.assertEqual([stat["status"] for stat in stats], ["embedded"])
        self.assertEqual(store.get_demo(demo_id).path, str(self.demo))
        self.assertEqual([e.demo_id for e in store.embeddings_for("player")], [demo_id])
        again_id, _, stats = pipeline.ingest_demo(self.demo)
        self.assertEqual([stat["status"] for stat in stats], ["skipped"])
        self.assertEqual(again_id, demo_id)

    def test_voices_are_stored_once(self):
        _, _, stats = self._ingest_during(lambda: pipeline.ingest_demo(self.demo))

        self.assertEqual([stat["status"] for stat in stats], ["skipped"])
        self.assertEqual(len(store.embeddings_for("player")), 1)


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

    def test_an_opted_out_player_with_little_speech_is_not_remembered(self):
        self.voices = {PLAYER: 0.5, OTHER: 10.0}

        def embed(path):  # OTHER is embedded after PLAYER was found too short
            store.opt_out(PLAYER)
            return embedding_output()

        self.embed = embed
        self.ingest()

        self.assertEqual([s.steamid for s in store.speakers_in_demo(1)], [OTHER])
        self.assertIsNone(store.get_player(PLAYER))

        store.opt_out(OTHER)
        self.assertEqual(store.speakers_in_demo(1), [])

    def test_opt_out_deletes_the_playable_clip(self):
        audio = {PLAYER: b"voice of the player", OTHER: b"voice of the other"}

        def embed(path):
            steamid = PLAYER if PLAYER in path else OTHER
            return replace(embedding_output(), excerpt=audio[steamid])

        self.embed = embed
        with patch.object(pipeline.audio, "encode_clip", lambda excerpt: excerpt):
            self.ingest()
            self.assertEqual(store.get_clip(1, PLAYER), audio[PLAYER])
            self.assertIn(audio[PLAYER], config.DB_PATH.read_bytes())

            store.opt_out(PLAYER)
            self.ingest()

        self.assertIsNone(store.get_clip(1, PLAYER))
        self.assertEqual(store.get_clip(1, OTHER), audio[OTHER])
        # Nothing is left on the disk either, in the database or next to it.
        for file in self.data.rglob("*"):
            if file.is_file():
                self.assertNotIn(audio[PLAYER], file.read_bytes(), file)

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

    def test_opting_out_and_back_in_while_being_embedded_keeps_the_player(self):
        def embed(path):
            if PLAYER in path:
                store.opt_out(PLAYER)
                store.opt_in(PLAYER)
            return embedding_output()

        self.embed = embed

        self.assertEqual(self.ingest(), {PLAYER: "embedded", OTHER: "embedded"})
        self.assertEqual(store.get_player(PLAYER).nickname, f"nick {PLAYER}")

    def test_opting_out_just_before_wavs_are_kept_deletes_them(self):
        move = shutil.move

        def opt_out_then_move(source, destination):
            store.opt_out(PLAYER)
            return move(source, destination)

        with (
            patch.object(config, "DELETE_WAV_AFTER_EMBEDDING", False),
            patch.object(pipeline.shutil, "move", opt_out_then_move),
        ):
            self.ingest()

        kept = [path.name for path in config.WAV_DIR.rglob("*.wav")]
        self.assertEqual(kept, [f"match_nick_{OTHER}.wav"])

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
