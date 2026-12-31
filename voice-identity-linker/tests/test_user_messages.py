# SPDX-License-Identifier: AGPL-3.0-only
"""Whatever goes wrong, the user reads one plain sentence."""

from __future__ import annotations

import gzip
import shutil
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import config
import numpy as np
from core import audio, embedder, extractor, pipeline, setup_check, storage
from core.setup_check import UserError

from tests.helpers import PipelineTestCase, TempDataTestCase

REAL_EMBED = embedder.embed_file_detailed  # PipelineTestCase replaces it


class InstallationTestCase(TempDataTestCase):
    """A complete fake installation, from which each test removes a part."""

    def setUp(self) -> None:
        super().setUp()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.packages = {*setup_check.PACKAGES, "silero_vad"}
        self.programs = {"ffmpeg", "zstd"}
        self.csgove("exit 0")
        for name in setup_check.CSGOVE_LIBRARIES:
            (self.bin / name).touch()
        for target, name, value in (
            (config, "CSGOVE_BIN", self.bin / "csgove"),
            (config, "VAD_ENABLED", True),
            (setup_check, "find_spec", lambda name: name in self.packages or None),
            (
                setup_check,
                "shutil",
                SimpleNamespace(which=lambda n: n if n in self.programs else None),
            ),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def csgove(self, script: str) -> None:
        binary = self.bin / "csgove"
        binary.write_text(f"#!/bin/sh\n{script}\n")
        binary.chmod(0o755)


class SetupCheckTest(InstallationTestCase):
    def test_nothing_is_wrong_with_a_complete_installation(self):
        self.assertIsNone(setup_check.voice_problem())

    def test_missing_packages_or_extractor_ask_to_run_setup_again(self):
        for name in sorted(self.packages):
            with self.subTest(missing=name):
                self.packages.remove(name)
                self.assertEqual(setup_check.voice_problem(), setup_check.NOT_INSTALLED)
                self.packages.add(name)
        (self.bin / "csgove").chmod(0o644)
        self.assertEqual(setup_check.missing_parts(), ["csgove"])
        (self.bin / "csgove").unlink()
        self.assertEqual(setup_check.voice_problem(), setup_check.NOT_INSTALLED)
        self.csgove("exit 0")
        (self.bin / "libopus.so.0").unlink()
        self.assertEqual(setup_check.voice_problem(), setup_check.NOT_INSTALLED)

    def test_silence_removal_is_only_needed_when_enabled(self):
        self.packages.remove("silero_vad")
        with patch.object(config, "VAD_ENABLED", False):
            self.assertIsNone(setup_check.voice_problem())

    def test_a_missing_program_is_named_with_how_to_install_it(self):
        for name in ("ffmpeg", "zstd"):
            self.programs.remove(name)
            self.assertIn(f"sudo apt install {name}", setup_check.voice_problem())
            self.programs.add(name)
        self.programs.remove("zstd")
        self.packages.add("zstandard")
        self.assertIsNone(setup_check.voice_problem())

    def test_the_check_does_not_load_the_voice_packages(self):
        setup_check.voice_problem()
        self.assertNotIn("speechbrain", sys.modules)


class ExtractionTest(InstallationTestCase):
    """csgove v3.1.6 exits with 0 for most demos it cannot read."""

    def extract(self) -> str:
        demo = self.root / "match.dem"
        demo.write_bytes(b"demo")
        with (
            self.assertLogs("core.extractor", "ERROR") as logs,
            self.assertRaises(UserError) as raised,
        ):
            extractor.extract(demo, output_dir=self.root / "wav")
        self.log = "\n".join(logs.output)
        return str(raised.exception)

    def test_damaged_demo(self):
        for script in (
            r"printf 'Unsupported demo format: T\377\n' >&2",  # not valid UTF-8
            "echo 'Failed to read demo timestamp: /x/match.dem' >&2",
            "echo 'panic: unknown command' >&2; exit 2",
        ):
            with self.subTest(script=script):
                self.csgove(script)
                self.assertEqual(self.extract(), extractor.UNREADABLE_DEMO)
        self.assertIn("panic", self.log)

    def test_demo_without_voices(self):
        self.csgove("echo 'No voice data found in demo /x/match.dem' >&2")
        self.assertEqual(self.extract(), extractor.NO_VOICES)

    def test_broken_installation(self):
        self.csgove("echo 'libopus.so.0 does not exist' >&2; exit 20")
        self.assertEqual(self.extract(), setup_check.NOT_INSTALLED)

    def test_missing_extractor(self):
        (self.bin / "csgove").unlink()
        demo = self.root / "match.dem"
        demo.touch()
        with self.assertRaisesRegex(UserError, "fully installed"):
            extractor.extract(demo, output_dir=self.root / "wav")


class CompressedDemoTest(TempDataTestCase):
    def ensure_dem(self, name: str, content: bytes) -> str:
        path = self.root / name
        path.write_bytes(content)
        with self.assertRaises(UserError) as raised:
            pipeline.ensure_dem(path, self.root)
        return str(raised.exception)

    def test_damaged_archives(self):
        complete = gzip.compress(bytes(range(256)) * 100)
        for content in (b"not gzip", complete[:-20], complete[:15] + b"x" * 40):
            self.assertEqual(
                self.ensure_dem("match.dem.gz", content), extractor.UNREADABLE_DEMO
            )

    @unittest.skipUnless(shutil.which("zstd"), "needs zstd")
    def test_damaged_zstd_archive(self):
        self.assertEqual(
            self.ensure_dem("match.dem.zst", b"not zstd"), extractor.UNREADABLE_DEMO
        )

    def test_zstd_is_missing(self):
        with (
            patch.object(pipeline.shutil, "which", return_value=None),
            patch.dict(sys.modules, {"zstandard": None}),
        ):
            message = self.ensure_dem("match.dem.zst", b"")
        self.assertIn("sudo apt install zstd", message)


class DiskSpaceTest(TempDataTestCase):
    def test_the_space_to_free_is_in_gigabytes(self):
        for free, gigabytes in ((3782426624, 2), (5369009321, 1)):
            with (
                patch.object(storage, "free_bytes", return_value=free),
                self.assertLogs("core.storage", "WARNING"),
                self.assertRaises(storage.InsufficientStorageError) as raised,
            ):
                storage.require_free_space(".", 5369009322)
            self.assertEqual(
                str(raised.exception),
                f"Not enough disk space: free up about {gigabytes} GB, then try again.",
            )


class ModelTest(PipelineTestCase):
    def load(self, speaker_module) -> str:
        modules = {
            "speechbrain": SimpleNamespace(),
            "speechbrain.inference": SimpleNamespace(),
            "speechbrain.inference.speaker": speaker_module,
        }
        with (
            patch.dict(sys.modules, modules),
            patch.object(embedder, "_verifier", None),
            self.assertRaises(UserError) as raised,
        ):
            embedder._load()
        return str(raised.exception)

    def test_model_download_fails(self):
        def offline(**kwargs):
            raise OSError("https://huggingface.co unreachable, cache /home/x empty")

        message = self.load(
            SimpleNamespace(SpeakerRecognition=SimpleNamespace(from_hparams=offline))
        )

        self.assertIn("Check your internet connection", message)
        self.assertNotIn("huggingface", message)

    def test_speechbrain_cannot_be_imported(self):
        self.assertEqual(self.load(None), setup_check.NOT_INSTALLED)

    def test_the_ingest_stops_at_the_first_voice_without_a_model(self):
        self.voices = {"one": 10.0, "two": 10.0}
        tried = []

        def embed(path):
            tried.append(path)
            raise UserError("The voice model could not be downloaded.")

        self.embed = embed
        demo = self.root / "match.dem"
        demo.write_bytes(b"demo")

        with self.assertRaisesRegex(UserError, "voice model"):
            pipeline.ingest_demo(demo)
        self.assertEqual(len(tried), 1)


class PlayerReasonTest(PipelineTestCase):
    def test_reasons_and_progress_are_readable(self):
        self.voices = {"one": 10.0, "broken": 10.0, "short": 1.99}

        def embed(path):
            if "broken" in Path(path).name:
                raise OSError(f"cannot read {path}")
            return self.output

        self.output = pipeline.embedder.EmbeddingOutput(
            np.ones(192), (np.ones(192),), (10.0,), 10.0, 10.0, 1.0, "none", 1
        )
        self.embed = embed
        demo = config.DATA_DIR / f"{'a' * 64}.dem"  # how web uploads are stored
        demo.parent.mkdir(parents=True)
        demo.write_bytes(b"demo")
        events = []

        with self.assertLogs("core.pipeline", "ERROR") as logs:
            _, _, stats = pipeline.ingest_demo(
                demo, name="match.dem", progress_fn=events.append
            )

        self.assertEqual(
            {stat["steamid"]: stat.get("reason") for stat in stats},
            {
                "one": None,
                "broken": "This voice could not be analysed.",
                "short": "Not enough speech: 1.9 s, at least 2 s are needed.",
            },
        )
        self.assertIn("cannot read", "\n".join(logs.output))
        self.assertEqual(events[0]["message"], "Reading the voices in match.dem…")
        for event in events:
            self.assertNotIn("aaaa", event["message"])

    def test_the_length_after_silence_removal_is_given_too(self):
        prepared = audio.SpeechAudio(
            np.zeros(16000), 16000, "silero-vad", 12.0, 1.0, 0.08, 1
        )
        with (
            patch.dict(sys.modules, {"torch": SimpleNamespace()}),
            patch.object(embedder, "_verifier", object()),
            patch.object(audio, "prepare_speech", return_value=prepared),
            self.assertRaises(embedder.NotEnoughSpeechError) as raised,
        ):
            REAL_EMBED("clip.wav")
        self.assertEqual(
            str(raised.exception), "Not enough speech: 1.0 s, at least 2 s are needed."
        )
        self.assertEqual(raised.exception.speech_seconds, 1.0)


if __name__ == "__main__":
    unittest.main()
