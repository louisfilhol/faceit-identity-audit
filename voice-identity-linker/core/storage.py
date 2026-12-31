# SPDX-License-Identifier: AGPL-3.0-only
"""Small, dependency-free helpers for bounded runtime storage."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

WORKDIR_PREFIX = ".ingest-"


class InsufficientStorageError(RuntimeError):
    """Raised when an operation would cross the configured free-space floor."""


def free_bytes(path: str | Path) -> int:
    """Return free bytes on the filesystem containing *path*."""
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(target).free


def require_free_space(
    path: str | Path,
    minimum_free_bytes: int,
    incoming_bytes: int = 0,
) -> int:
    """Ensure an incoming write leaves the configured safety reserve intact."""
    free = free_bytes(path)
    required = max(0, int(minimum_free_bytes)) + max(0, int(incoming_bytes))
    if free < required:
        raise InsufficientStorageError(
            f"only {free} bytes free; {required} bytes required "
            f"({minimum_free_bytes} byte reserve)"
        )
    return free


def demo_extension(filename: str) -> str:
    """Return the supported compound demo extension for a safe upload name."""
    lower = filename.lower()
    for suffix in (".dem.zst", ".dem.gz", ".dem"):
        if lower.endswith(suffix):
            return suffix
    raise ValueError("expected a .dem, .dem.zst or .dem.gz file")


def commit_content_addressed_upload(
    temporary_path: str | Path,
    demos_dir: str | Path,
    digest: str,
    original_filename: str,
) -> tuple[Path, bool]:
    """Atomically retain one physical copy of an upload.

    The complete temporary file is hard-linked to its SHA-256-based canonical
    name.  Competing/equivalent uploads converge on the same path without an
    overwrite window. Returns ``(path, deduplicated)``.
    """
    temporary = Path(temporary_path)
    destination = Path(demos_dir) / f"{digest}{demo_extension(original_filename)}"
    try:
        os.link(temporary, destination)
        deduplicated = False
    except FileExistsError:
        if destination.stat().st_size != temporary.stat().st_size:
            raise RuntimeError(
                f"content-address collision at {destination}; refusing overwrite"
            )
        deduplicated = True
    temporary.unlink(missing_ok=True)
    return destination, deduplicated


@contextmanager
def private_workdir(parent: str | Path) -> Iterator[Path]:
    """Yield a new directory that belongs to one ingest and is always removed.

    Everything an ingest generates lives here, so cleaning up can never touch a
    file that existed before.
    """
    parent = Path(parent)
    parent.mkdir(parents=True, exist_ok=True)
    remove_abandoned_workdirs(parent)
    with tempfile.TemporaryDirectory(
        prefix=f"{WORKDIR_PREFIX}{os.getpid()}-", dir=parent
    ) as directory:
        yield Path(directory)


def remove_abandoned_workdirs(parent: str | Path) -> None:
    """Delete working directories left by a process that no longer exists."""
    for workdir in Path(parent).glob(f"{WORKDIR_PREFIX}*"):
        pid = workdir.name.removeprefix(WORKDIR_PREFIX).split("-")[0]
        if pid.isdigit() and not _process_exists(int(pid)):
            shutil.rmtree(workdir, ignore_errors=True)


def _process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)  # signal 0 only checks that the process exists
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def delete_player_wavs(parent: str | Path, steamid: str) -> None:
    """Delete the retained voice recordings of one player."""
    for wav in Path(parent).glob(f"*/*_{steamid}.wav"):
        wav.unlink(missing_ok=True)
