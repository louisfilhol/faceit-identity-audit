# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import sqlite3
import threading
import unittest
from dataclasses import replace
from unittest.mock import patch

import config
import numpy as np
from core import store

from tests.helpers import TempDataTestCase, embedding_output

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


class FailedIngestCleanupTest(TempDataTestCase):
    def test_a_demo_that_still_has_voiceprints_is_kept(self):
        demo_id = store.add_demo("local", "match.dem")
        store.upsert_player("player")
        store.add_embedding("player", demo_id, np.ones(192))
        store.add_demo("local", "empty.dem")

        self.assertEqual(store.delete_empty_demos_for_path("match.dem"), 0)
        self.assertEqual(store.delete_empty_demos_for_path("empty.dem"), 1)

        self.assertIsNotNone(store.get_demo(demo_id))


class ClipTransactionTest(TempDataTestCase):
    def test_a_clip_that_fails_half_way_stores_nothing(self):
        store.add_demo("local", "match.dem")
        store.upsert_player("player")
        good = embedding_output(windows=2)
        clip = replace(good, chunk_vectors=(good.vector, None))

        with self.assertRaises(AttributeError):
            store.add_clip("player", clip, source="local", path="match.dem")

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


PLAYER = "76561198000000001"
OTHER = "76561198000000002"


class OptOutTest(TempDataTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.demo_id = store.add_demo("local", "match.dem")

    def test_opt_out_deletes_one_player_and_refuses_them(self):
        # A recognisable vector, to look for it in the raw database file.
        secret = np.random.default_rng(1).random(192).astype(np.float32)
        store.upsert_player(PLAYER, nickname="Nick")
        store.add_embedding(PLAYER, self.demo_id, secret)
        store.upsert_player(OTHER)
        store.add_embedding(OTHER, self.demo_id, np.ones(192))
        self.assertIn(secret.tobytes()[:64], config.DB_PATH.read_bytes())

        self.assertEqual(store.opt_out(PLAYER), 1)

        self.assertIsNone(store.get_player(PLAYER))
        self.assertEqual(store.embeddings_for(PLAYER), [])
        self.assertNotIn(secret.tobytes()[:64], config.DB_PATH.read_bytes())
        self.assertEqual([sid for sid, _ in store.opted_out_players()], [PLAYER])
        self.assertEqual(len(store.embeddings_for(OTHER)), 1)
        with self.assertRaises(store.OptedOutError):
            store.upsert_player(PLAYER)
        with self.assertRaises(store.OptedOutError):
            store.add_clip(PLAYER, embedding_output(), source="local", path="match.dem")

    def test_unknown_player_can_opt_out_twice(self):
        self.assertEqual(store.opt_out(PLAYER), 0)
        self.assertEqual(store.opt_out(PLAYER), 0)
        self.assertEqual(len(store.opted_out_players()), 1)

    def test_a_mistyped_steamid_is_refused(self):
        for steamid in ("", "nickname", PLAYER[:-1], PLAYER + "0"):
            with self.assertRaisesRegex(ValueError, "SteamID64"):
                store.opt_out(steamid)
        self.assertEqual(store.opted_out_players(), [])

    def test_opt_in_only_lifts_the_exclusion(self):
        store.upsert_player(PLAYER)
        store.add_embedding(PLAYER, self.demo_id, np.ones(192))
        store.opt_out(PLAYER)

        self.assertTrue(store.opt_in(PLAYER))
        self.assertFalse(store.opt_in(PLAYER))

        self.assertEqual(store.embeddings_for(PLAYER), [])
        store.upsert_player(PLAYER)

    def test_opt_out_rolls_back_as_a_whole(self):
        store.upsert_player(PLAYER)
        store.add_embedding(PLAYER, self.demo_id, np.ones(192))
        with store._connection() as c:
            c.execute(
                "CREATE TRIGGER fail BEFORE DELETE ON players "
                "BEGIN SELECT RAISE(ABORT, 'disk error'); END"
            )

        with self.assertRaisesRegex(sqlite3.Error, "disk error"):
            store.opt_out(PLAYER)

        self.assertEqual(len(store.embeddings_for(PLAYER)), 1)
        self.assertEqual(store.opted_out_players(), [])


FIRST_RELEASE_SCHEMA = """
CREATE TABLE demos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, path TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE players (
    steamid TEXT PRIMARY KEY, nickname TEXT, consent INTEGER NOT NULL DEFAULT 0,
    notes TEXT, first_seen TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, steamid TEXT NOT NULL,
    demo_id INTEGER NOT NULL, vector BLOB NOT NULL,
    clip_count INTEGER NOT NULL DEFAULT 1, audio_sec REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE consent_log (
    steamid TEXT NOT NULL, granted_at TEXT NOT NULL DEFAULT (datetime('now')),
    basis TEXT, note TEXT
);
"""


class OldDatabaseTest(TempDataTestCase):
    def setUp(self) -> None:
        super().setUp()
        config.ensure_dirs()
        c = sqlite3.connect(config.DB_PATH)
        c.executescript(FIRST_RELEASE_SCHEMA)
        c.execute("INSERT INTO demos (source, path) VALUES ('local', 'old.dem')")
        for steamid, consent in ((PLAYER, 1), (OTHER, 0)):
            c.execute(
                "INSERT INTO players (steamid, consent) VALUES (?, ?)",
                (steamid, consent),
            )
            c.execute(
                "INSERT INTO embeddings (steamid, demo_id, vector) VALUES (?, 1, ?)",
                (steamid, np.ones(192, dtype=np.float32).tobytes()),
            )
            c.execute("INSERT INTO consent_log (steamid) VALUES (?)", (steamid,))
        c.commit()
        c.close()

    def _legacy(self, sql: str) -> list[tuple]:
        c = sqlite3.connect(config.DB_PATH)
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def test_old_data_is_kept_and_consent_zero_is_not_an_opt_out(self):
        self.assertEqual(store.opted_out_players(), [])
        self.assertEqual(set(store.mean_vectors()), {PLAYER, OTHER})
        store.require_not_opted_out(PLAYER, OTHER)
        store.upsert_player(OTHER, nickname="Nick")
        store.upsert_player("76561198000000003")

        self.assertEqual(
            self._legacy("SELECT consent FROM players ORDER BY steamid"),
            [(1,), (0,), (0,)],
        )
        self.assertEqual(self._legacy("SELECT COUNT(*) FROM consent_log"), [(2,)])

    def test_old_demos_list_their_speakers(self):
        hashed = f"/data/demos/{'a' * 64}.dem.zst"  # how web uploads are stored
        c = sqlite3.connect(config.DB_PATH)
        c.execute("INSERT INTO demos (source, path) VALUES ('upload', ?)", (hashed,))
        c.execute("UPDATE players SET nickname = 'Nick' WHERE steamid = ?", (PLAYER,))
        c.execute("UPDATE embeddings SET audio_sec = 45 WHERE steamid = ?", (PLAYER,))
        c.commit()
        c.close()

        self.assertEqual(
            [(demo.name, count) for demo, count in store.all_demos()],
            [("Demo 2", 0), ("old.dem", 2)],
        )
        first = store.speakers_in_demo(1)[0]
        self.assertEqual(
            (first.steamid, first.nickname, first.speech_sec, first.usable),
            (PLAYER, "Nick", 45.0, True),
        )
        # Uploading the demo again gives it back its name.
        self.assertEqual(store.add_demo("upload", hashed, name="match.dem"), 2)
        self.assertEqual(store.get_demo(2).name, "match.dem")

    def test_opt_out_also_clears_the_old_consent_log(self):
        self.assertEqual(store.opt_out(PLAYER), 1)
        self.assertEqual(self._legacy("SELECT steamid FROM consent_log"), [(OTHER,)])


if __name__ == "__main__":
    unittest.main()
