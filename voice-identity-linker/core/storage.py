# SPDX-License-Identifier: AGPL-3.0-only
"""Small, dependency-free helpers for bounded runtime storage."""

from __future__ import annotations

import fcntl
import logging
import math
import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from core.setup_check import UserError

log = logging.getLogger(__name__)

WORKDIR_PREFIX = ".ingest-"


class InsufficientStorageError(UserError):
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
        log.warning(
            "only %d bytes free; %d required (%d byte reserve)",
            *(free, required, minimum_free_bytes),
        )
        to_free = math.ceil((required - free) / 1024**3)
        raise InsufficientStorageError(
            f"Not enough disk space: free up about {to_free} GB, then try again."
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
    file that existed before. The directory stays locked while it is in use; the
    system releases the lock when the process ends, even if it is killed.
    """
    parent = Path(parent)
    parent.mkdir(parents=True, exist_ok=True)
    remove_abandoned_workdirs(parent)
    with _open_directory(parent) as parent_fd:
        # Held until the new directory is locked, so no sweep runs in between.
        fcntl.flock(parent_fd, fcntl.LOCK_EX)
        workdir = Path(tempfile.mkdtemp(prefix=WORKDIR_PREFIX, dir=parent))
        workdir_fd = os.open(workdir, os.O_RDONLY)
        fcntl.flock(workdir_fd, fcntl.LOCK_EX)
    try:
        yield workdir
    finally:
        try:
            shutil.rmtree(workdir)
        finally:
            os.close(workdir_fd)


def remove_abandoned_workdirs(parent: str | Path) -> None:
    """Delete the working directories of killed processes, never one in use."""
    with _open_directory(parent) as parent_fd:
        fcntl.flock(parent_fd, fcntl.LOCK_EX)
        for workdir in Path(parent).glob(f"{WORKDIR_PREFIX}*"):
            try:
                with _open_directory(workdir) as fd:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    shutil.rmtree(workdir)
            except (BlockingIOError, FileNotFoundError):
                continue  # in use, or its ingest just finished


@contextmanager
def _open_directory(path: str | Path) -> Iterator[int]:
    """Yield a file descriptor for a directory; closing it releases its lock."""
    fd = os.open(path, os.O_RDONLY)
    try:
        yield fd
    finally:
        os.close(fd)


def delete_player_wavs(parent: str | Path, steamid: str) -> None:
    """Delete the retained voice recordings of one player."""
    for wav in Path(parent).glob(f"*/*_{steamid}.wav"):
        wav.unlink(missing_ok=True)
