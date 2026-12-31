# SPDX-License-Identifier: AGPL-3.0-only
"""Shared test setup: every test gets its own empty data directory."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config


class TempDataTestCase(unittest.TestCase):
    """Redirect every data path to a temporary directory."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "data"
        for name, path in {
            "DATA_DIR": self.data,
            "DEMOS_DIR": self.data / "demos",
            "WAV_DIR": self.data / "wav",
            "DB_PATH": self.data / "voiceprints.db",
            "MIN_FREE_DISK_BYTES": 0,
        }.items():
            patcher = patch.object(config, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
