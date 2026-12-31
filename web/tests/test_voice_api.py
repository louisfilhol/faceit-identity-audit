# SPDX-License-Identifier: AGPL-3.0-only
"""The voice API over HTTP, with fakes instead of csgove and the speaker model."""

import logging
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

VOICE_DIR = Path(__file__).resolve().parents[2] / "voice-identity-linker"
if str(VOICE_DIR) not in sys.path:
    sys.path.insert(0, str(VOICE_DIR))

import config  # noqa: E402
from core import linking, pipeline, setup_check, store  # noqa: E402
from core.embedder import EmbeddingOutput  # noqa: E402
from core.models import Clip, ExtractionResult  # noqa: E402

from web.main import app  # noqa: E402
from web.routers import voice  # noqa: E402

ALICE = "76561198000000001"
BOB = "76561198000000002"
JOB_TIMEOUT_SEC = 10


def fake_extract(demo_path, output_dir, demo_id=None) -> ExtractionResult:
    output_dir.mkdir(parents=True)
    clips = []
    for steamid in (ALICE, BOB):
        wav = output_dir / f"{Path(demo_path).stem}_nick_{steamid}.wav"
        wav.write_bytes(b"audio")
        clips.append(Clip(steamid, str(wav), 10.0, nickname="nick"))
    return ExtractionResult(demo_id=demo_id, wav_dir=str(output_dir), clips=clips)


def fake_embed(path) -> EmbeddingOutput:
    vector = np.ones(192, dtype=np.float32)
    return EmbeddingOutput(
        vector=vector,
        chunk_vectors=(vector,),
        chunk_seconds=(10.0,),
        speech_seconds=10.0,
        raw_seconds=10.0,
        speech_ratio=1.0,
        preprocessing="none",
        segment_count=1,
    )


class VoiceApiTestCase(unittest.TestCase):
    """A private data directory, and helpers to upload demos."""

    def setUp(self) -> None:
        # The friends-monitor tests disable logging for the whole test run.
        self.addCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.NOTSET)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        data = Path(directory.name)
        for target, name, value in (
            (config, "DATA_DIR", data),
            (config, "DEMOS_DIR", data / "demos"),
            (config, "WAV_DIR", data / "wav"),
            (config, "DB_PATH", data / "voiceprints.db"),
            (config, "MIN_FREE_DISK_BYTES", 0),
            (setup_check, "missing_parts", list),  # CI has no model or csgove
            (pipeline.extractor, "extract", fake_extract),
            (pipeline.embedder, "embed_file_detailed", fake_embed),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(app, base_url="http://127.0.0.1:8000")

    def ingest(self) -> dict:
        """Upload the same demo and wait for its background job."""
        return self.wait_for(self.upload())

    def upload(self, name: str = "match.dem", content: bytes = b"demo") -> dict:
        accepted = self.client.post(
            "/api/voice/ingest", files={"file": (name, content)}
        )
        self.assertEqual(accepted.status_code, 202)
        return accepted.json()

    def wait_for(self, accepted: dict) -> dict:
        deadline = time.monotonic() + JOB_TIMEOUT_SEC
        while time.monotonic() < deadline:
            job = self.client.get(accepted["status_url"]).json()
            if job["status"] in {"completed", "failed"}:
                return job
            time.sleep(0.01)
        self.fail("ingest job did not finish")

    def statuses(self) -> dict[str, str]:
        job = self.ingest()
        self.assertEqual(job["status"], "completed", job["error"])
        return {p["steamid"]: p["status"] for p in job["result"]["players"]}

    def rows(self, table: str, steamid: str) -> int:
        """Count rows in SQLite directly, without going through the store."""
        c = sqlite3.connect(config.DB_PATH)
        try:
            return c.execute(
                f"SELECT COUNT(*) FROM {table} WHERE steamid = ?", (steamid,)
            ).fetchone()[0]
        finally:
            c.close()


class VoiceApiTest(VoiceApiTestCase):
    def verify(self):
        return self.client.post(
            "/api/voice/verify", json={"steamid_a": ALICE, "steamid_b": BOB}
        )

    def match(self, steamid: str):
        return self.client.post("/api/voice/match", json={"steamid": steamid})

    def test_opt_out_and_back_in(self):
        self.assertEqual(self.statuses(), {ALICE: "embedded", BOB: "embedded"})
        self.assertEqual(self.verify().status_code, 200)
        matches = self.match(ALICE).json()["matches"]
        self.assertEqual([m["steamid"] for m in matches], [BOB])
        self.assertEqual(self.rows("embeddings", ALICE), 1)

        response = self.client.put(f"/api/voice/opt-outs/{ALICE}")
        self.assertEqual(response.json(), {"steamid": ALICE, "deleted_voiceprints": 1})
        self.assertEqual(self.rows("embeddings", ALICE), 0)
        self.assertEqual(self.rows("players", ALICE), 0)
        self.assertEqual(self.rows("embeddings", BOB), 1)
        listed = self.client.get("/api/voice/opt-outs").json()
        self.assertEqual([item["steamid"] for item in listed], [ALICE])

        for refused in (self.verify(), self.match(ALICE)):
            self.assertEqual(refused.status_code, 403)
            self.assertIn(f"{ALICE} has opted out", refused.json()["detail"])
        self.assertEqual(self.match(BOB).json()["matches"], [])

        # Uploading the same demo again must not reuse the finished job.
        self.assertEqual(self.statuses(), {ALICE: "skipped_opted_out", BOB: "skipped"})
        self.assertEqual(self.rows("embeddings", ALICE), 0)
        self.assertEqual(self.rows("players", ALICE), 0)

        self.assertEqual(
            self.client.delete(f"/api/voice/opt-outs/{ALICE}").status_code, 200
        )
        self.assertEqual(self.client.get("/api/voice/opt-outs").json(), [])
        self.assertEqual(self.rows("embeddings", ALICE), 0)

        self.assertEqual(self.statuses(), {ALICE: "embedded", BOB: "skipped"})
        self.assertEqual(self.rows("embeddings", ALICE), 1)
        self.assertEqual(self.verify().status_code, 200)

    def test_a_candidate_who_opts_out_during_a_search_is_left_out(self):
        self.statuses()
        find = linking.find_matches_for_player

        def search_then_opt_out(*args, **kwargs):
            results = find(*args, **kwargs)
            store.opt_out(BOB)
            return results

        with patch.object(linking, "find_matches_for_player", search_then_opt_out):
            response = self.match(ALICE)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["matches"], [])

    def test_uploading_a_demo_that_is_being_ingested_joins_its_job(self):
        started, finish = threading.Event(), threading.Event()
        self.addCleanup(finish.set)

        def slow(path):
            started.set()
            finish.wait(JOB_TIMEOUT_SEC)
            return fake_embed(path)

        with patch.object(pipeline.embedder, "embed_file_detailed", slow):
            first = self.upload()
            self.assertTrue(started.wait(JOB_TIMEOUT_SEC))
            second = self.upload()
            finish.set()
            self.assertEqual(self.wait_for(first)["status"], "completed")

        self.assertEqual(second["job_id"], first["job_id"])
        self.assertTrue(second["deduplicated"])

    def test_a_failed_job_keeps_a_file_it_did_not_upload(self):
        self.statuses()
        uploaded = list(config.DEMOS_DIR.iterdir())
        store.opt_out(ALICE)
        store.opt_in(ALICE)

        def broken(path):
            raise OSError("model not found")

        with patch.object(pipeline.embedder, "embed_file_detailed", broken):
            self.assertEqual(self.ingest()["status"], "failed")

        self.assertEqual(len(uploaded), 1)
        self.assertEqual(list(config.DEMOS_DIR.iterdir()), uploaded)

    def test_server_start_removes_the_audio_of_a_killed_ingest(self):
        abandoned = config.WAV_DIR / ".ingest-x" / "wav"
        abandoned.mkdir(parents=True)

        voice.cleanup_orphaned_uploads()

        self.assertEqual(list(config.WAV_DIR.iterdir()), [])

    def test_opt_out_errors(self):
        invalid = self.client.put("/api/voice/opt-outs/not-a-steamid")
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("SteamID64", invalid.json()["detail"])
        self.assertEqual(
            self.client.delete(f"/api/voice/opt-outs/{ALICE}").status_code, 404
        )

    def test_total_embedding_failure_fails_the_job(self):
        def broken(path):
            raise OSError("model not found")

        with patch.object(pipeline.embedder, "embed_file_detailed", broken):
            job = self.ingest()

        self.assertEqual(job["status"], "failed")
        self.assertIn("None of the voices", job["error"])
        self.assertEqual(list(config.DEMOS_DIR.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
