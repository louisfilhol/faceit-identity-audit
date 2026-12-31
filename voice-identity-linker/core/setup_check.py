# SPDX-License-Identifier: AGPL-3.0-only
"""Errors that a user can act on, and a quick check that voice analysis can run."""

from __future__ import annotations

import os
import shutil
from importlib.util import find_spec

import config

NOT_INSTALLED = (
    "The app isn't fully installed. Run ./setup.sh again, then restart the app."
)
PACKAGES = ("torch", "torchaudio", "speechbrain", "soundfile")
CSGOVE_LIBRARIES = ("libopus.so.0", "libtier0_client.so", "vaudio_celt_client.so")


class UserError(RuntimeError):
    """What happened and what to do, in words for someone who is not technical.

    Its text is shown as it is: no path and no exception text. The technical
    cause goes to the log. Any other exception is shown as a general sentence.
    """


def missing_parts() -> list[str]:
    """Name what voice analysis needs and this machine lacks.

    Cheap enough for every page load: it looks for the packages without importing
    them. ffmpeg and zstd come last, because setup.sh does not install them.
    """
    packages = [*PACKAGES, *(["silero_vad"] if config.VAD_ENABLED else [])]
    missing = [name for name in packages if find_spec(name) is None]
    if not os.access(config.CSGOVE_BIN, os.X_OK) or not config.CSGOVE_BIN.is_file():
        missing.append("csgove")
    folder = config.CSGOVE_BIN.parent
    missing += [name for name in CSGOVE_LIBRARIES if not (folder / name).is_file()]
    if shutil.which("ffmpeg") is None:
        missing.append("ffmpeg")
    # FACEIT demos are compressed with zstd.
    if shutil.which("zstd") is None and find_spec("zstandard") is None:
        missing.append("zstd")
    return missing


def voice_problem() -> str | None:
    """Return why voice analysis cannot work here, or None if it can."""
    missing = missing_parts()
    if not missing:
        return None
    if missing[0] in ("ffmpeg", "zstd"):
        return program_missing(missing[0])
    return NOT_INSTALLED


def program_missing(name: str) -> str:
    return (
        f"The {name} program is missing. Install it (on Ubuntu or Debian: "
        f"sudo apt install {name}), then try again."
    )
