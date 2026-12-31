# SPDX-License-Identifier: AGPL-3.0-only
"""What the browser is told when a demo cannot be analysed."""

import asyncio
from unittest.mock import patch

from web.main import app
from web.routers import voice
from web.tests.test_voice_api import ALICE, BOB, VoiceApiTestCase

# Importable only once test_voice_api has extended sys.path.
# isort: split
import config
from core import extractor, pipeline, setup_check, storage, store


class SetupProblemTest(VoiceApiTestCase):
    def health(self) -> dict:
        return self.client.get("/api/health").json()

    def test_health_tells_what_to_do(self):
        self.assertIsNone(self.health()["voice_problem"])
        with patch.object(setup_check, "missing_parts", return_value=["csgove"]):
            self.assertEqual(self.health()["voice_problem"], setup_check.NOT_INSTALLED)
        # The voice modules themselves cannot be imported.
        broken = {"loaded": False, "error": "No module named 'numpy'", "ns": None}
        with patch.object(voice, "_state", broken):
            self.assertEqual(self.health()["voice_problem"], setup_check.NOT_INSTALLED)
        self.assertEqual(voice.NOT_INSTALLED, setup_check.NOT_INSTALLED)

    def refused_before_the_file(self, content_length: int = 500_000_000):
        """Start an upload that fails if the server reads any of the file."""
        sent = []

        async def receive():
            raise AssertionError("the upload was read")

        async def send(message):
            sent.append(message)

        headers = {
            "host": "127.0.0.1:8000",
            "content-type": "multipart/form-data; boundary=x",
            "content-length": str(content_length),
        }
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/voice/ingest",
            "query_string": b"",
            "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        }
        asyncio.run(app(scope, receive, send))
        return sent[0]["status"], sent[1]["body"].decode()

    def test_an_upload_that_cannot_work_is_refused_at_once(self):
        with (
            patch.object(setup_check, "missing_parts", return_value=["ffmpeg"]),
            self.assertLogs("web.routers.voice", "ERROR") as logs,
        ):
            status, body = self.refused_before_the_file()
        self.assertEqual(status, 503)
        self.assertIn("sudo apt install ffmpeg", body)
        self.assertIn("['ffmpeg']", logs.output[0])

        status, body = self.refused_before_the_file(2 * 1024**3)
        self.assertEqual(status, 413)
        self.assertIn("the limit is 1 GB", body)

        with patch.object(storage, "free_bytes", return_value=0):
            status, body = self.refused_before_the_file()
        self.assertEqual(status, 507)
        self.assertIn("free up about 1 GB", body)


class MessageTest(VoiceApiTestCase):
    def failed_job(self) -> str:
        job = self.ingest()
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["progress"]["message"], job["error"])
        self.assertNotIn(str(config.DATA_DIR), str(job))
        self.assertEqual(self.client.get("/api/voice/demos").json(), [])
        return job["error"]

    def test_a_job_explains_known_problems(self):
        def no_voices(*args, **kwargs):
            raise setup_check.UserError(extractor.NO_VOICES)

        with patch.object(pipeline.extractor, "extract", no_voices):
            self.assertEqual(self.failed_job(), extractor.NO_VOICES)

    def test_a_job_hides_and_logs_unexpected_errors(self):
        def broken(*args, **kwargs):
            raise PermissionError("[Errno 13] /home/someone/secret.wav")

        with (
            patch.object(pipeline.extractor, "extract", broken),
            self.assertLogs("web.routers.voice", "ERROR") as logs,
        ):
            self.assertEqual(self.failed_job(), voice.UNEXPECTED_ERROR)
        self.assertIn("secret.wav", "\n".join(logs.output))

    def test_refused_files(self):
        def upload(name: str, content: bytes):
            return self.client.post(
                "/api/voice/ingest", files={"file": (name, content)}
            )

        with patch.object(config, "MAX_UPLOAD_BYTES", 10):
            too_large = upload("match.dem", b"x" * 11)
        for response, status, words in (
            (upload("match.zip", b"x"), 400, "ends with .dem, .dem.gz or .dem.zst"),
            (upload("match.dem", b""), 400, "This file is empty"),
            (too_large, 413, "This file is too large"),
            (self.client.post("/api/voice/ingest"), 422, "No file was received"),
        ):
            self.assertEqual(response.status_code, status)
            self.assertIn(words, response.json()["detail"])

    def test_other_refusals(self):
        api = "/api/voice"
        pair = {"steamid_a": ALICE, "steamid_b": BOB}
        for response, status, words in (
            (self.client.get(f"{api}/ingest/unknown"), 404, "Upload the demo again"),
            (self.client.delete(f"{api}/opt-outs/{ALICE}"), 404, "opt-out list"),
            (self.client.put(f"{api}/opt-outs/x"), 422, "17 digits"),
            (self.client.post(f"{api}/verify", json=pair), 404, "no stored voice"),
        ):
            self.assertEqual(response.status_code, status)
            self.assertIn(words, response.json()["detail"])

    def test_a_crash_is_one_sentence_too(self):
        def broken():
            raise OSError("disk I/O error at /home/someone")

        with (
            patch.object(store, "all_demos", broken),
            self.assertLogs("web.routers.voice", "ERROR") as logs,
        ):
            response = self.client.get("/api/voice/demos")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"detail": voice.UNEXPECTED_ERROR})
        self.assertIn("disk I/O error", "\n".join(logs.output))
