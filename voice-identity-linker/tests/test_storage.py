# SPDX-License-Identifier: AGPL-3.0-only
import gzip
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from core import pipeline, storage, store

from tests.helpers import PipelineTestCase


class StorageHelpersTest(unittest.TestCase):
    def test_content_addressed_upload_deduplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "first.part"
            second = root / "second.part"
            first.write_bytes(b"same demo")
            second.write_bytes(b"same demo")

            one, one_deduplicated = storage.commit_content_addressed_upload(
                first, root, "a" * 64, "match.dem.zst"
            )
            two, two_deduplicated = storage.commit_content_addressed_upload(
                second, root, "a" * 64, "renamed.dem.zst"
            )

            self.assertEqual(one, two)
            self.assertFalse(one_deduplicated)
            self.assertTrue(two_deduplicated)
            self.assertEqual(one.read_bytes(), b"same demo")
            self.assertFalse(first.exists())
            self.assertFalse(second.exists())

    def test_free_space_reserves_incoming_write(self):
        with patch.object(storage, "free_bytes", return_value=100):
            self.assertEqual(storage.require_free_space(".", 60, 40), 100)
            with self.assertRaises(storage.InsufficientStorageError):
                storage.require_free_space(".", 60, 41)


class IngestArtifactsTest(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.source = self.root / "match.dem.gz"
        self.source.write_bytes(gzip.compress(b"compressed match"))
        self.neighbour = self.root / "match.dem"

    def test_unrelated_dem_next_to_the_archive_is_neither_used_nor_deleted(self):
        self.neighbour.write_bytes(b"another match")

        pipeline.ingest_demo(self.source)

        self.assertEqual(self.extracted, [b"compressed match"])
        self.assertEqual(self.neighbour.read_bytes(), b"another match")

    def test_unrelated_dem_survives_when_decompressed_demos_are_kept(self):
        self.neighbour.write_bytes(b"another match")

        with patch.object(config, "RETAIN_COMPRESSED_DEMO_ONLY", False):
            pipeline.ingest_demo(self.source)

        self.assertEqual(self.neighbour.read_bytes(), b"another match")

    def test_success_leaves_only_the_archive(self):
        pipeline.ingest_demo(self.source)

        self.assertTrue(self.source.exists())
        self.assertFalse(self.neighbour.exists())
        self.assertEqual(list(config.WAV_DIR.iterdir()), [])

    def test_retention_settings_keep_the_generated_files(self):
        with (
            patch.object(config, "DELETE_WAV_AFTER_EMBEDDING", False),
            patch.object(config, "RETAIN_COMPRESSED_DEMO_ONLY", False),
        ):
            pipeline.ingest_demo(self.source)

        self.assertEqual(self.neighbour.read_bytes(), b"compressed match")
        self.assertEqual(
            [path.name for path in (config.WAV_DIR / "match").iterdir()],
            ["match_nick_player.wav"],
        )

    def test_failure_removes_generated_files_whatever_the_settings(self):
        with (
            patch.object(config, "DELETE_WAV_AFTER_EMBEDDING", False),
            patch.object(config, "RETAIN_COMPRESSED_DEMO_ONLY", False),
            patch.object(pipeline, "embedder_ok", side_effect=RuntimeError("failed")),
            self.assertRaisesRegex(RuntimeError, "failed"),
        ):
            pipeline.ingest_demo(self.source)

        self.assertTrue(self.source.exists())
        self.assertFalse(self.neighbour.exists())
        self.assertEqual(list(config.WAV_DIR.iterdir()), [])

    def test_duplicate_upload_only_replaces_managed_copies(self):
        config.ensure_dirs()
        original = self.root / "original.dem"
        original.write_bytes(b"compressed match")
        demo_id, _, _ = pipeline.ingest_demo(original, source="upload")
        first = config.DEMOS_DIR / "first.dem"
        first.write_bytes(b"compressed match")
        second = config.DEMOS_DIR / "second.dem.gz"
        second.write_bytes(self.source.read_bytes())

        pipeline.ingest_demo(first, source="upload")
        self.assertEqual(store.get_demo(demo_id).path, str(first))
        pipeline.ingest_demo(second, source="upload")

        # One upload is kept, the compressed one; the user's own file stays.
        self.assertEqual(store.get_demo(demo_id).path, str(second))
        self.assertEqual(list(config.DEMOS_DIR.iterdir()), [second])
        self.assertTrue(original.exists())


class AbandonedWorkdirTest(unittest.TestCase):
    def test_only_directories_of_dead_processes_are_removed(self):
        finished = subprocess.Popen([sys.executable, "-c", ""])
        finished.wait()
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            abandoned = parent / f".ingest-{finished.pid}-x"
            active = parent / f".ingest-{os.getpid()}-x"
            kept_wavs = parent / "match"
            for path in (abandoned, active, kept_wavs):
                path.mkdir()

            storage.remove_abandoned_workdirs(parent)

            self.assertEqual(set(parent.iterdir()), {active, kept_wavs})


if __name__ == "__main__":
    unittest.main()
