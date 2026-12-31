# SPDX-License-Identifier: AGPL-3.0-only
"""Demos, comparison and clips over HTTP, with fake voices of a known score."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np

from web.tests.test_voice_api import ALICE, BOB, VoiceApiTestCase, fake_embed

# Importable only once test_voice_api has extended sys.path.
# isort: split
import config
from core import pipeline
from core.models import Clip, ExtractionResult

CAROL = "76561198000000003"
QUIET = "76561198000000004"

# Per uploaded demo: who talks, for how long, and the first coordinate of their
# voiceprint, which is its cosine with a voice at 1.0.
MATCHES = {
    b"match one": {ALICE: (95.0, 1.0), QUIET: (1.2, 0.0)},
    b"match two": {BOB: (80.0, 1.0), CAROL: (60.0, 0.0)},
}


def fake_extract(demo_path, output_dir, demo_id=None) -> ExtractionResult:
    output_dir.mkdir(parents=True)
    clips = []
    for steamid, (seconds, score) in MATCHES[Path(demo_path).read_bytes()].items():
        wav = output_dir / f"match_nick_{steamid}.wav"
        wav.write_text(f"{seconds} {score}")
        clips.append(Clip(steamid, str(wav), seconds, nickname=f"nick {steamid[-1]}"))
    return ExtractionResult(demo_id=demo_id, wav_dir=str(output_dir), clips=clips)


def fake_voice(path):
    seconds, score = map(float, Path(path).read_text().split())
    vector = np.zeros(192, dtype=np.float32)
    vector[0], vector[1] = score, np.sqrt(1 - score**2)
    return replace(
        fake_embed(path),
        chunk_vectors=(vector,),
        chunk_seconds=(seconds,),
        speech_seconds=seconds,
        excerpt=f"voice of {Path(path).stem[-17:]}".encode(),
    )


class CompareApiTest(VoiceApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        for target, name, value in (
            (pipeline.extractor, "extract", fake_extract),
            (pipeline.embedder, "embed_file_detailed", fake_voice),
            (pipeline.audio, "encode_clip", lambda excerpt: excerpt),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.one = self.ingest_match("one.dem", b"match one")
        self.two = self.ingest_match("two.dem", b"match two")

    def ingest_match(self, name: str, content: bytes) -> int:
        job = self.wait_for(self.upload(name, content))
        self.assertEqual(job["status"], "completed", job["error"])
        return job["result"]["demo_id"]

    def compare(self, a: tuple, b: tuple):
        body = {
            side: {"demo_id": demo_id, "steamid": steamid}
            for side, (demo_id, steamid) in {"a": a, "b": b}.items()
        }
        return self.client.post("/api/voice/compare", json=body)

    def closest(self, demo_id: int, steamid: str, other: int):
        body = {"demo_id": demo_id, "steamid": steamid, "other_demo_id": other}
        return self.client.post("/api/voice/closest", json=body)

    def test_demos_and_speakers(self):
        demos = self.client.get("/api/voice/demos").json()
        self.assertEqual(
            [(d["demo_id"], d["name"], d["speaker_count"]) for d in demos],
            [(self.two, "two.dem", 2), (self.one, "one.dem", 2)],
        )
        created = datetime.fromisoformat(demos[0]["created_at"])
        self.assertEqual(created.utcoffset().total_seconds(), 0)

        self.assertEqual(
            self.client.get(f"/api/voice/demos/{self.one}/speakers").json(),
            {
                "demo_id": self.one,
                "name": "one.dem",
                "speakers": [
                    {
                        "steamid": ALICE,
                        "nickname": "nick 1",
                        "speech_sec": 95.0,
                        "usable": True,
                        "has_clip": True,
                    },
                    {
                        "steamid": QUIET,
                        "nickname": "nick 4",
                        "speech_sec": 1.2,
                        "usable": False,
                        "has_clip": False,
                    },
                ],
            },
        )

    def test_one_recording_each_gives_an_answer(self):
        same = self.compare((self.one, ALICE), (self.two, BOB)).json()
        self.assertEqual(
            (same["verdict"], same["confidence"], same["score"], same["warnings"]),
            ("same", "medium", 1.0, ["single_recording"]),
        )
        self.assertEqual(
            same["a"],
            {
                "demo_id": self.one,
                "demo_name": "one.dem",
                "steamid": ALICE,
                "nickname": "nick 1",
                "speech_sec": 95.0,
                "has_clip": True,
                "recordings": 1,
            },
        )
        self.assertGreater(same["position"], 0.6)
        self.assertEqual(same["details"]["pair_scores"], [1.0])

        different = self.compare((self.one, ALICE), (self.two, CAROL)).json()
        self.assertEqual(different["verdict"], "different")
        self.assertLess(different["position"], 0.4)

    def test_closest_voices(self):
        results = self.closest(self.one, ALICE, self.two).json()["results"]

        self.assertEqual([r["steamid"] for r in results], [BOB, CAROL])
        self.assertEqual(
            set(results[0]),
            {
                *("steamid", "nickname", "speech_sec", "has_clip"),
                *("verdict", "position", "score"),
            },
        )

    def test_refusals_are_one_sentence(self):
        alice = (self.one, ALICE)
        for expected, response in (
            (404, self.compare(alice, (99, BOB))),
            (404, self.compare(alice, (self.one, BOB))),
            (422, self.compare(alice, (self.one, QUIET))),
            (422, self.compare(alice, alice)),
            (422, self.compare(alice, (self.two, "../../etc/passwd"))),
            (422, self.compare(alice, (2**70, BOB))),
            (422, self.client.post("/api/voice/compare", json={})),
            (404, self.closest(self.one, ALICE, 99)),
            (422, self.closest(self.one, QUIET, self.two)),
            (404, self.client.get("/api/voice/demos/99/speakers")),
        ):
            with self.subTest(url=str(response.url), detail=response.text):
                self.assertEqual(response.status_code, expected)
                self.assertIsInstance(response.json()["detail"], str)

    def test_a_clip_can_be_played_whole_or_in_part(self):
        url = f"/api/voice/clips/{self.one}/{ALICE}"
        voice = f"voice of {ALICE}".encode()

        whole = self.client.get(url)
        self.assertEqual((whole.status_code, whole.content), (200, voice))
        self.assertEqual(whole.headers["content-type"], "audio/mpeg")
        self.assertEqual(whole.headers["cache-control"], "no-store")

        for wanted, content in (("6-7", voice[6:8]), ("6-", voice[6:])):
            part = self.client.get(url, headers={"Range": f"bytes={wanted}"})
            self.assertEqual((part.status_code, part.content), (206, content))
        self.assertEqual(
            part.headers["content-range"], f"bytes 6-{len(voice) - 1}/{len(voice)}"
        )
        beyond = self.client.get(url, headers={"Range": "bytes=999-"})
        self.assertEqual(beyond.content, voice)

    def test_clip_ids_are_validated(self):
        clips = "/api/voice/clips"
        for url, expected in (
            (f"{clips}/{self.one}/{QUIET}", 404),
            (f"{clips}/99/{ALICE}", 404),
            (f"{clips}/{2**70}/{ALICE}", 422),
            (f"{clips}/one/{ALICE}", 422),
            (f"{clips}/{self.one}/voiceprints.db", 422),
            (f"{clips}/{self.one}/{ALICE}%0a", 422),
            (f"{clips}/{self.one}/..%2f..%2fvoiceprints.db", 404),
            (f"{clips}/..%2f..%2f/{ALICE}", 404),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, expected)
                self.assertIsInstance(response.json()["detail"], str)

    def test_opt_out_removes_the_player_everywhere(self):
        voice = f"voice of {ALICE}".encode()
        self.assertIn(voice, config.DB_PATH.read_bytes())
        self.assertEqual(self.rows("demo_speakers", ALICE), 1)

        self.client.put(f"/api/voice/opt-outs/{ALICE}")
        self.client.put(f"/api/voice/opt-outs/{QUIET}")
        self.ingest_match("one.dem", b"match one")

        for table in ("demo_speakers", "embeddings", "players"):
            self.assertEqual(self.rows(table, ALICE), 0, table)
            self.assertEqual(self.rows(table, QUIET), 0, table)
        for file in config.DATA_DIR.rglob("*"):
            if file.is_file():
                self.assertNotIn(voice, file.read_bytes(), file)
        speakers = self.client.get(f"/api/voice/demos/{self.one}/speakers").json()
        self.assertEqual(speakers["speakers"], [])
        clip = self.client.get(f"/api/voice/clips/{self.one}/{ALICE}")
        self.assertEqual(clip.status_code, 404)
        for refused in (
            self.compare((self.one, ALICE), (self.two, BOB)),
            self.compare((self.two, BOB), (self.one, ALICE)),
            self.closest(self.one, ALICE, self.two),
        ):
            self.assertEqual(refused.status_code, 403)
            self.assertIsInstance(refused.json()["detail"], str)
