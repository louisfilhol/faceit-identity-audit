# SPDX-License-Identifier: AGPL-3.0-only
"""High-level orchestration: ingest a demo end-to-end.

Used by both the CLI and the web layer so the flow is defined once:
    register demo  ->  extract WAVs  ->  embed each player  ->  store
"""

from __future__ import annotations

import gzip
import hashlib
import logging
import re
import shutil
import subprocess
import zlib
from collections.abc import Callable
from pathlib import Path

import config

from core import audio, embedder, extractor, storage, store
from core.models import ExtractionResult
from core.setup_check import UserError, program_missing

log = logging.getLogger(__name__)


class EmbeddingFailedError(UserError):
    """Every voice that should have been embedded failed."""


def demo_fingerprint(path: str | Path) -> str:
    """Return a content hash so duplicate ingests do not multiply evidence."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(4 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_dem(demo_path: str | Path, workdir: Path) -> Path:
    """Return a raw .dem path, decompressing .dem.zst / .dem.gz into `workdir`.

    FACEIT serves demos compressed as `.dem.zst`; the extractor (csgove) needs
    the raw `.dem`. Uses the `zstd` CLI (like csgove) or gzip, avoiding a heavy
    Python dependency. A .dem that happens to sit next to the compressed file is
    ignored: nothing proves it is the same match.
    """
    path = Path(demo_path).resolve()
    supported = {".zst": _decompress_zstd, ".gz": gzip_decompress}
    if path.suffix not in supported:
        return path
    out = workdir / path.stem
    storage.require_free_space(workdir, config.MIN_FREE_DISK_BYTES)
    supported[path.suffix](path, out)
    log.info("decompressed %s", path.name)
    return out


def _decompress_zstd(src: Path, dst: Path) -> None:
    zstd = shutil.which("zstd")
    if zstd is None:
        try:
            import zstandard  # type: ignore

            with zstandard.open(str(src), "rb") as fi, open(dst, "wb") as fo:
                _copy_with_disk_guard(fi, fo, dst.parent)
            return
        except ImportError:
            raise UserError(program_missing("zstd"))
    proc = subprocess.Popen(
        [zstd, "-d", "-c", str(src)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        with open(dst, "wb") as fo:
            _copy_with_disk_guard(proc.stdout, fo, dst.parent)
        stderr = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
        returncode = proc.wait()
    except Exception:
        proc.kill()
        proc.wait()
        raise
    if returncode != 0:
        log.error("zstd failed: %s", stderr.strip())
        raise UserError(extractor.UNREADABLE_DEMO)


def gzip_decompress(src: Path, dst: Path) -> None:
    try:
        with gzip.open(str(src), "rb") as fi, open(dst, "wb") as fo:
            _copy_with_disk_guard(fi, fo, dst.parent)
    except (gzip.BadGzipFile, EOFError, zlib.error) as e:
        raise UserError(extractor.UNREADABLE_DEMO) from e


def _copy_with_disk_guard(source, destination, filesystem_path: Path) -> None:
    """Copy a decompression stream without crossing the free-space floor."""
    while chunk := source.read(4 << 20):
        storage.require_free_space(
            filesystem_path,
            config.MIN_FREE_DISK_BYTES,
            len(chunk),
        )
        destination.write(chunk)


def _keep_configured_artifacts(source: Path, working: Path, wav_dir: Path) -> None:
    """Move what the retention settings keep out of the working directory.

    An existing file or directory is never replaced.
    """
    kept = []
    if not config.DELETE_WAV_AFTER_EMBEDDING and wav_dir.exists():
        kept.append((wav_dir, config.WAV_DIR / working.stem))
    if working != source and not config.RETAIN_COMPRESSED_DEMO_ONLY:
        kept.append((working, source.with_suffix("")))
    for generated, destination in kept:
        if destination.exists():
            log.warning("not keeping %s: it already exists", destination)
        else:
            shutil.move(generated, destination)
    # After the move: a player who opts out during this ingest is caught either
    # here or by the deletion in store.opt_out.
    for steamid, _ in store.opted_out_players():
        storage.delete_player_wavs(config.WAV_DIR, steamid)


def ingest_demo(
    demo_path: str | Path,
    source: str = "local",
    only_steamids: set[str] | None = None,
    progress_fn: Callable[[dict], None] | None = None,
    web_upload: bool = False,
    name: str | None = None,
) -> tuple[int, ExtractionResult, list[dict]]:
    """Ingest a demo and always apply success/failure retention rules.

    `name` is the file name to show to the user, if it is not the one on disk.

    `web_upload` is only for the web layer: it allows deleting `demo_path` when
    another upload of the same match is already kept.
    """
    if web_upload:
        source = "upload"
    source_path = Path(demo_path).resolve()
    with storage.private_workdir(config.WAV_DIR) as workdir:
        working_path = ensure_dem(source_path, workdir)
        wav_dir = workdir / "wav"
        try:
            response = _ingest_demo(
                working_path,
                stored_path=source_path,
                wav_dir=wav_dir,
                source=source,
                name=name or source_path.name,
                only_steamids=only_steamids,
                progress_fn=progress_fn,
            )
            if web_upload:
                _keep_one_upload(response[0], source_path)
            _keep_configured_artifacts(source_path, working_path, wav_dir)
        except Exception:
            store.delete_empty_demos_for_path(str(source_path))
            raise
    return response


def _keep_one_upload(demo_id: int, source_path: Path) -> None:
    """Keep a single physical copy when two uploads contain the same demo.

    The raw-demo fingerprint may match a differently named or differently
    compressed upload. Only copies made by the web layer are ever deleted, never
    a file the user put in DEMOS_DIR or ingested from somewhere else.
    """
    registered = store.get_demo(demo_id)
    if registered is None:
        return
    registered_path = Path(registered.path).resolve()
    if registered_path == source_path or not _is_web_copy(source_path):
        return
    registered_is_upload = registered.source == "upload" and _is_web_copy(
        registered_path
    )
    current_is_compressed = source_path.suffix in {".zst", ".gz"}
    registered_is_compressed = registered_path.suffix in {".zst", ".gz"}
    if not registered_is_upload or (
        current_is_compressed and not registered_is_compressed
    ):
        store.update_demo_path(demo_id, "upload", str(source_path))
        if registered_is_upload:
            registered_path.unlink(missing_ok=True)
    elif registered_path.exists():
        source_path.unlink(missing_ok=True)


def _is_web_copy(path: Path) -> bool:
    """True for files named by storage.commit_content_addressed_upload."""
    return path.parent == config.DEMOS_DIR.resolve() and bool(
        re.fullmatch(r"[0-9a-f]{64}\.dem(\.zst|\.gz)?", path.name)
    )


def _ingest_demo(
    demo_path: str | Path,
    stored_path: str | Path,
    wav_dir: Path,
    name: str,
    source: str = "local",
    only_steamids: set[str] | None = None,
    progress_fn: Callable[[dict], None] | None = None,
) -> tuple[int, ExtractionResult, list[dict]]:
    """Full pipeline for one .dem. Returns (demo_id, extraction, per-player stats).

    Embeds every player whose clip is long enough — or only the players in
    `only_steamids` if given (the others are extracted to WAV but not embedded,
    which is the fast path for "check this one SteamID against a known voice").
    Short clips are skipped with a logged reason, and their players remembered as
    not usable. Players are upserted with their observed nickname, except those who opted out: nothing about them is
    embedded or stored.
    """
    demo_path = Path(demo_path).resolve()
    demo = {
        "source": source,
        "path": str(Path(stored_path).resolve()),
        "fingerprint": demo_fingerprint(demo_path),
        "name": name,
    }
    demo_id = store.add_demo(**demo)

    def report(
        phase: str,
        current: int = 0,
        total: int = 0,
        players: list[dict] | None = None,
        message: str = "",
    ) -> None:
        if progress_fn is None:
            return
        progress_fn(
            {
                "phase": phase,
                "current": current,
                "total": total,
                "percent": 5
                if phase == "extracting"
                else (10 + round(90 * current / total) if total else 100),
                "players": players or [],
                "message": message,
                "demo_id": demo_id,
            }
        )

    report("extracting", message=f"Reading the voices in {name}…")

    storage.require_free_space(
        config.WAV_DIR,
        config.MIN_FREE_DISK_BYTES,
        int(demo_path.stat().st_size * config.EXTRACTION_HEADROOM_FACTOR),
    )

    result = extractor.extract(demo_path, output_dir=wav_dir, demo_id=demo_id)

    stats: list[dict] = []
    short_speakers: list[tuple[str, str | None, float]] = []
    player_progress = [
        {
            "steamid": clip.steamid,
            "nickname": clip.nickname,
            "audio_sec": clip.duration_sec,
            "status": "queued",
        }
        for clip in result.clips
    ]
    total = len(result.clips)
    report(
        "embedding",
        total=total,
        players=player_progress,
        message=f"Found {total} player{'s' if total != 1 else ''} talking…",
    )

    for index, clip in enumerate(result.clips):
        player_progress[index]["status"] = "running"
        report(
            "embedding",
            current=index,
            total=total,
            players=player_progress,
            message=f"Analysing {clip.nickname or clip.steamid}…",
        )

        def finish(stat: dict, *, progress_index: int = index) -> None:
            stats.append(stat)
            player_progress[progress_index].update(
                {
                    key: value
                    for key, value in stat.items()
                    if key
                    in {
                        "status",
                        "audio_sec",
                        "raw_audio_sec",
                        "speech_ratio",
                        "preprocessing",
                        "clip_count",
                        "reason",
                    }
                }
            )
            report(
                "embedding",
                current=progress_index + 1,
                total=total,
                players=player_progress,
                message=f"Analysed {progress_index + 1} of {total} players",
            )

        if only_steamids is not None and clip.steamid not in only_steamids:
            finish(
                {
                    "steamid": clip.steamid,
                    "nickname": clip.nickname,
                    "status": "skipped_other",
                    "audio_sec": clip.duration_sec,
                }
            )
            continue
        opted_out_stat = {
            "steamid": clip.steamid,
            "nickname": clip.nickname,
            "status": "skipped_opted_out",
            "audio_sec": clip.duration_sec,
        }
        try:
            store.upsert_player(
                steamid=clip.steamid,
                nickname=clip.nickname,
            )
        except store.OptedOutError:
            finish(opted_out_stat)
            continue
        # Skip embedding if this player already has a voiceprint from this demo.
        already_stored_stat = {**opted_out_stat, "status": "skipped"}
        if any(e.demo_id == demo_id for e in store.embeddings_for(clip.steamid)):
            finish(already_stored_stat)
            continue

        ok, reason = embedder_ok(clip.duration_sec)
        if not ok:
            log.info(
                "skip %s (%s): %s",
                clip.nickname or clip.steamid,
                f"{clip.duration_sec:.1f}s",
                reason,
            )
            short_speakers.append((clip.steamid, clip.nickname, clip.duration_sec))
            finish(
                {
                    "steamid": clip.steamid,
                    "nickname": clip.nickname,
                    "status": "skipped_short",
                    "audio_sec": clip.duration_sec,
                    "reason": reason,
                }
            )
            continue

        try:
            embedded = embedder.embed_file_detailed(clip.path)
            playable = audio.encode_clip(embedded.excerpt)
            demo_id, stored = store.add_clip(
                clip.steamid,
                embedded,
                nickname=clip.nickname,
                playable=playable,
                **demo,
            )
            if not stored:  # by another ingest of this demo, in the meantime
                finish(already_stored_stat)
                continue
            log.info(
                "embedded %s (%.1fs speech, %.0f%% retained by %s)",
                clip.nickname or clip.steamid,
                embedded.speech_seconds,
                embedded.speech_ratio * 100,
                embedded.preprocessing,
            )
            finish(
                {
                    "steamid": clip.steamid,
                    "nickname": clip.nickname,
                    "status": "embedded",
                    "audio_sec": embedded.speech_seconds,
                    "raw_audio_sec": embedded.raw_seconds,
                    "speech_ratio": embedded.speech_ratio,
                    "preprocessing": embedded.preprocessing,
                    "clip_count": len(embedded.chunk_vectors),
                }
            )
        except store.OptedOutError:  # opted out while being embedded
            finish(opted_out_stat)
        except embedder.NotEnoughSpeechError as e:
            short_speakers.append((clip.steamid, clip.nickname, e.speech_seconds))
            finish(
                {
                    "steamid": clip.steamid,
                    "nickname": clip.nickname,
                    "status": "skipped_short",
                    "audio_sec": clip.duration_sec,
                    "reason": str(e),
                }
            )
        except UserError:  # no model: every other voice would fail as well
            raise
        except Exception:
            log.exception("failed to embed %s", clip.path)
            finish(
                {
                    "steamid": clip.steamid,
                    "nickname": clip.nickname,
                    "status": "error",
                    "audio_sec": clip.duration_sec,
                    "reason": "This voice could not be analysed.",
                }
            )

    # A demo where everyone was skipped is a normal result. One where voices were
    # tried and none worked means the model or its setup is broken.
    failures = [stat for stat in stats if stat["status"] == "error"]
    if failures and not any(stat["status"] == "embedded" for stat in stats):
        raise EmbeddingFailedError(
            "None of the voices in this demo could be analysed. Restart the app and "
            "try again. If it still fails, run ./setup.sh again."
        )
    # Only now: a failed ingest must leave nothing behind.
    if short_speakers:
        demo_id = store.add_short_speakers(short_speakers, **demo)
    return demo_id, result, stats


def embedder_ok(seconds: float) -> tuple[bool, str]:
    """Re-export the audio duration gate for convenience."""
    from core.audio import enough_speech

    return enough_speech(seconds)
