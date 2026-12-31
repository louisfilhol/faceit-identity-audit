# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import threading
import unittest
from unittest.mock import patch

import config
import numpy as np
from core import store
from core.embedder import EmbeddingOutput

from tests.helpers import TempDataTestCase

WRITES_PER_THREAD = 300


class ConcurrentAccessTest(TempDataTestCase):
    def test_two_writers_and_two_readers_lose_nothing(self):
        demo_id = store.add_demo("local", "match.dem")
        for steamid in ("writer-0", "writer-1"):
            store.upsert_player(steamid)
        errors: list[Exception] = []
        writers_done = threading.Event()

        def write(steamid: str) -> None:
            for i in range(WRITES_PER_THREAD):
                try:
                    vector = np.full(192, i + 1, dtype=np.float32)
                    store.add_embedding(steamid, demo_id, vector, audio_sec=1.0)
                except Exception as e:
                    errors.append(e)

        def read() -> None:
            while not writers_done.is_set():
                try:
                    store.all_players()
                    store.embeddings_for_demo(demo_id)
                    store.mean_vector("writer-0")
                except Exception as e:
                    errors.append(e)

        writers = [
            threading.Thread(target=write, args=(f"writer-{n}",)) for n in range(2)
        ]
        readers = [threading.Thread(target=read) for _ in range(2)]
        for thread in [*writers, *readers]:
            thread.start()
        for thread in writers:
            thread.join()
        writers_done.set()
        for thread in readers:
            thread.join()

        stored = store.embeddings_for_demo(demo_id)
        self.assertEqual(
            (len(errors), len(stored)),
            (0, 2 * WRITES_PER_THREAD),
            f"first errors: {errors[:3]}",
        )
        # The mean must reflect every write, not a copy cached half-way through.
        expected = (WRITES_PER_THREAD + 1) / 2
        self.assertAlmostEqual(
            float(store.mean_vector("writer-0")[0]), expected, places=2
        )


class ClipTransactionTest(TempDataTestCase):
    def test_a_clip_that_fails_half_way_stores_nothing(self):
        demo_id = store.add_demo("local", "match.dem")
        store.upsert_player("player")
        clip = EmbeddingOutput(
            vector=np.ones(192, dtype=np.float32),
            chunk_vectors=(np.ones(192, dtype=np.float32), None),  # 2nd is broken
            chunk_seconds=(30.0, 30.0),
            speech_seconds=60.0,
            raw_seconds=60.0,
            speech_ratio=1.0,
            preprocessing="none",
            segment_count=1,
        )

        with self.assertRaises(AttributeError):
            store.add_clip("player", demo_id, clip)

        self.assertEqual(store.embeddings_for("player"), [])


class DatabasePathTest(TempDataTestCase):
    def test_changing_the_path_switches_database(self):
        demo_id = store.add_demo("local", "match.dem")
        store.upsert_player("player")
        store.add_embedding("player", demo_id, np.ones(192, dtype=np.float32))
        self.assertIsNotNone(store.mean_vector("player"))

        with patch.object(config, "DB_PATH", self.data / "other.db"):
            self.assertEqual(store.all_players(), [])
            self.assertIsNone(store.mean_vector("player"))

        self.assertEqual(len(store.all_players()), 1)


if __name__ == "__main__":
    unittest.main()
