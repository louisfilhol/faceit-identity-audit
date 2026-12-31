# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import unittest

import cli
import config
from core import store
from typer.testing import CliRunner

from tests.helpers import PipelineTestCase

PLAYER = "76561198000000001"
OTHER = "76561198000000002"


class CliTest(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.voices = {PLAYER: 10.0, OTHER: 10.0}
        self.demo = self.root / "match.dem"
        self.demo.write_bytes(b"demo")

    def run_cli(self, *args: str, exit_code: int = 0) -> str:
        result = CliRunner().invoke(cli.app, args)
        self.assertEqual(result.exit_code, exit_code, result.output)
        # rich wraps long lines; compare on single spaces.
        return " ".join(result.output.split())

    def test_opt_out_round_trip(self):
        self.run_cli("ingest", str(self.demo))
        self.run_cli("match", PLAYER)

        self.assertIn("1 voiceprint(s) deleted", self.run_cli("opt-out", PLAYER))
        self.assertIn(PLAYER, self.run_cli("opt-outs"))
        for command in (
            ("verify", PLAYER, OTHER),
            ("match", PLAYER),
            ("scan", str(self.demo), PLAYER, "--ref", OTHER),
        ):
            self.assertIn("has opted out", self.run_cli(*command, exit_code=1))

        self.run_cli("opt-in", PLAYER)
        self.run_cli("opt-in", PLAYER, exit_code=1)
        self.assertNotIn(PLAYER, self.run_cli("opt-outs"))

    def test_invalid_steamid_is_a_clean_error(self):
        self.assertIn("SteamID64", self.run_cli("opt-out", "nope", exit_code=2))

    def test_scan_leaves_no_audio_behind(self):
        self.run_cli("ingest", str(self.demo), "--only", OTHER)
        self.run_cli("scan", str(self.demo), PLAYER, "--ref", OTHER)

        self.assertEqual(len(store.embeddings_for(PLAYER)), 1)
        self.assertEqual(list(config.WAV_DIR.iterdir()), [])

    def test_total_failure_sets_the_exit_code(self):
        def embed(path):
            raise OSError("model not found")

        self.embed = embed
        output = self.run_cli("ingest", str(self.demo), exit_code=1)
        self.assertIn("model not found", output)


if __name__ == "__main__":
    unittest.main()
