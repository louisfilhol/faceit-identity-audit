# SPDX-License-Identifier: AGPL-3.0-only
"""REST API for voice-identity-linker (link accounts by voice).

The heavy ML imports (torch / speechbrain) are loaded lazily so the friends
part of the UI still works even if the voice dependencies are not installed.
"""

from __future__ import annotations

import copy
import hashlib
import logging
import queue
import re
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

log = logging.getLogger(__name__)

NOT_INSTALLED = (  # said here too, for when the voice modules cannot be imported
    "The app isn't fully installed. Run ./setup.sh again, then restart the app."
)
UNEXPECTED_ERROR = (
    "Something went wrong in the app. Try again. If it still fails, restart the app."
)


class PlainErrorRoute(APIRoute):
    """Describe an invalid request in one sentence, like every other error."""

    def get_route_handler(self) -> Callable:
        handle = super().get_route_handler()

        async def handle_with_plain_errors(request: Request) -> Response:
            try:
                return await handle(request)
            except RequestValidationError as e:
                fields = {".".join(map(str, item["loc"][1:])) for item in e.errors()}
                raise HTTPException(
                    422, f"Missing or invalid value: {', '.join(sorted(fields))}."
                ) from e
            except HTTPException:
                raise
            except Exception as e:
                log.exception("%s %s failed", request.method, request.url.path)
                raise HTTPException(500, UNEXPECTED_ERROR) from e

        return handle_with_plain_errors


router = APIRouter(route_class=PlainErrorRoute)

_state = {"loaded": False, "error": None, "ns": None}


# Ingest is intentionally serialized: the speech model is CPU/RAM-heavy. The
# queue keeps the HTTP request short while later uploads wait their turn.
_ingest_jobs: dict[str, dict] = {}
_ingest_queue: queue.Queue[tuple[str, Path]] = queue.Queue()
_ingest_lock = threading.Lock()
_MAX_JOB_HISTORY = 100
_JOB_RETENTION_HOURS = 24.0


def _job_snapshot(job_id: str) -> dict | None:
    with _ingest_lock:
        _prune_jobs_locked()
        job = copy.deepcopy(_ingest_jobs.get(job_id))
    if job:
        del job["demo_path"]  # internal
    return job


def _set_job_progress(job_id: str, event: dict) -> None:
    with _ingest_lock:
        job = _ingest_jobs.get(job_id)
        if job is None:
            return
        progress = job["progress"]
        for key in ("phase", "current", "total", "percent", "players", "message"):
            if key in event:
                progress[key] = copy.deepcopy(event[key])
        if event.get("demo_id") is not None:
            job["demo_id"] = event["demo_id"]


def _prune_jobs_locked() -> None:
    """Discard expired terminal metadata and enforce the history cap."""
    now = time.time()
    cutoff = now - max(0.0, _JOB_RETENTION_HOURS) * 3600
    for old_id, job in list(_ingest_jobs.items()):
        finished = job.get("finished")
        if job["status"] in {"completed", "failed"} and finished and finished < cutoff:
            del _ingest_jobs[old_id]

    terminal = sorted(
        (
            (job.get("finished") or job["created"], old_id)
            for old_id, job in _ingest_jobs.items()
            if job["status"] in {"completed", "failed"}
        ),
        reverse=True,
    )
    for _finished, old_id in terminal[max(0, _MAX_JOB_HISTORY) :]:
        del _ingest_jobs[old_id]


def _run_ingest_job(job_id: str, demo_path: Path) -> None:
    with _ingest_lock:
        job = _ingest_jobs.get(job_id)
        if job is None:
            return
        job["status"] = "running"
        job["started"] = time.time()

    ns = None
    try:
        ns = _load()
        demo_id, _result, stats = ns["ingest_demo"](
            demo_path,
            web_upload=True,
            name=job["filename"],
            progress_fn=lambda event: _set_job_progress(job_id, event),
        )
        with _ingest_lock:
            job = _ingest_jobs[job_id]
            job["status"] = "completed"
            job["finished"] = time.time()
            job["demo_id"] = demo_id
            job["result"] = {"demo_id": demo_id, "players": stats}
            job["progress"].update(
                {
                    "phase": "completed",
                    "current": job["progress"]["total"],
                    "percent": 100,
                    "message": "Analysis complete",
                }
            )
            _prune_jobs_locked()
    except Exception as e:  # noqa: BLE001
        log.exception("ingest job %s failed", job_id)
        explained = ns is not None and isinstance(e, ns["setup_check"].UserError)
        message = str(e) if explained else UNEXPECTED_ERROR
        with _ingest_lock:
            job = _ingest_jobs.get(job_id)
            if job is not None:
                job["status"] = "failed"
                job["finished"] = time.time()
                job["error"] = message
                job["progress"].update({"phase": "failed", "message": message})
                owns_upload = job.get("owns_upload", False)
                _prune_jobs_locked()
            else:
                owns_upload = False
        if owns_upload:
            try:
                if ns is not None and ns["config"].DELETE_FAILED_UPLOADS:
                    demo_path.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                log.exception("failed to delete the upload of ingest job %s", job_id)


def _ingest_worker() -> None:
    while True:
        job_id, demo_path = _ingest_queue.get()
        try:
            _run_ingest_job(job_id, demo_path)
        finally:
            _ingest_queue.task_done()


threading.Thread(target=_ingest_worker, name="voice-ingest-worker", daemon=True).start()


def is_available() -> bool:
    """True if the voice core can actually be imported.

    Performs the load (cached) so the health check reflects reality instead of
    the lazy-load flag, which stays False until a voice endpoint is hit.
    """
    if _state["ns"] is not None:
        return True
    if _state["error"]:
        return False
    try:
        _load()
    except HTTPException:
        return False
    return True


def problem() -> str | None:
    """Say why voice analysis cannot work on this machine, or None if it can."""
    try:
        return _load()["setup_check"].voice_problem()
    except HTTPException as e:
        return e.detail


def _load():
    if _state["ns"] is not None:
        return _state["ns"]
    if _state["error"]:
        raise HTTPException(500, NOT_INSTALLED)
    try:
        import config  # noqa: F401
        from core import compare, linking, setup_check, storage, store  # noqa: F401
        from core.pipeline import ingest_demo  # noqa: F401
    except Exception as e:  # noqa: BLE001
        _state["error"] = str(e)
        log.exception("failed to load voice module")
        raise HTTPException(500, NOT_INSTALLED)
    _state["loaded"] = True
    _state["ns"] = {
        "config": config,
        "compare": compare,
        "linking": linking,
        "setup_check": setup_check,
        "store": store,
        "storage": storage,
        "ingest_demo": ingest_demo,
    }
    return _state["ns"]


# --- request models ---------------------------------------------------------

DemoId = Annotated[int, Field(ge=1, le=2**63 - 1)]  # what an SQLite id can hold
SteamId = Annotated[str, Field(pattern=r"^7656[0-9]{13}$")]


class SpeakerChoice(BaseModel):
    demo_id: DemoId
    steamid: SteamId


class CompareReq(BaseModel):
    a: SpeakerChoice
    b: SpeakerChoice


class ClosestReq(SpeakerChoice):
    other_demo_id: DemoId


class VerifyReq(BaseModel):
    steamid_a: str
    steamid_b: str
    threshold: float | None = None


class MatchReq(BaseModel):
    steamid: str
    k: int = 10
    threshold: float | None = None


class ClusterReq(BaseModel):
    threshold: float | None = None


# --- ingest -----------------------------------------------------------------


def _cleanup_stale_upload_parts(config) -> None:
    # Never treat a concurrent/in-progress upload as stale, even if terminal
    # metadata retention is configured to zero.
    cutoff = time.time() - max(1.0, config.INGEST_JOB_RETENTION_HOURS) * 3600
    for part in config.DEMOS_DIR.glob(".upload-*.part"):
        try:
            if part.stat().st_mtime < cutoff:
                part.unlink(missing_ok=True)
        except OSError:
            log.warning("could not inspect/remove stale upload %s", part)


def cleanup_orphaned_uploads() -> None:
    """Remove crash-left upload parts at process startup, before requests run."""
    try:
        import config
        from core import storage

        config.ensure_dirs()
        for part in config.DEMOS_DIR.glob(".upload-*.part"):
            part.unlink(missing_ok=True)
        for part in config.DEMOS_DIR.glob(".*.decompressing"):
            part.unlink(missing_ok=True)
        storage.remove_abandoned_workdirs(config.WAV_DIR)
    except Exception:  # noqa: BLE001
        log.exception("failed to clean orphaned upload parts")


def _capacity_error(ns, incoming_bytes: int = 0) -> None:
    try:
        ns["storage"].require_free_space(
            ns["config"].DEMOS_DIR,
            ns["config"].MIN_FREE_DISK_BYTES,
            incoming_bytes,
        )
    except ns["storage"].InsufficientStorageError as e:
        raise HTTPException(507, str(e)) from e


def _too_large(limit: int) -> HTTPException:
    size = f"{limit / 1024**3:.1f}".removesuffix(".0")
    return HTTPException(
        413, f"This file is too large: the limit is {size} GB. Choose a smaller demo."
    )


async def _save_upload(
    file: UploadFile,
    name: str,
    job_id: str,
    ns: dict,
) -> tuple[Path, int, bool]:
    """Stream, bound, hash, and atomically deduplicate one uploaded demo."""
    temporary = ns["config"].DEMOS_DIR / f".upload-{job_id}.part"
    digest = hashlib.sha256()
    written = 0
    try:
        with temporary.open("xb") as handle:
            while chunk := await file.read(1 << 20):
                written += len(chunk)
                if written > ns["config"].MAX_UPLOAD_BYTES:
                    raise _too_large(ns["config"].MAX_UPLOAD_BYTES)
                _capacity_error(ns, len(chunk))
                handle.write(chunk)
                digest.update(chunk)
        if written == 0:
            raise HTTPException(
                400, "This file is empty. Download the demo again, then retry."
            )
        destination, deduplicated = ns["storage"].commit_content_addressed_upload(
            temporary,
            ns["config"].DEMOS_DIR,
            digest.hexdigest(),
            name,
        )
        return destination, written, deduplicated
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _refuse_before_upload(request: Request, ns: dict) -> None:
    """Refuse what is known to fail, without waiting for the whole file."""
    setup_problem = problem()
    if setup_problem:
        log.error("ingest refused, missing: %s", ns["setup_check"].missing_parts())
        raise HTTPException(503, setup_problem)
    ns["config"].ensure_dirs()
    _cleanup_stale_upload_parts(ns["config"])
    # Multipart framing is not part of the file. Leave a small allowance; the
    # exact file limit is always enforced while streaming.
    declared_size = request.headers.get("content-length", "")
    request_bytes = int(declared_size) if declared_size.isdecimal() else 0
    if request_bytes > ns["config"].MAX_UPLOAD_BYTES + (2 << 20):
        raise _too_large(ns["config"].MAX_UPLOAD_BYTES)
    _capacity_error(ns, min(request_bytes, ns["config"].MAX_UPLOAD_BYTES))


@router.post("/ingest")
async def ingest(request: Request):
    """Accept a demo (form field "file") and analyse it in the background."""
    ns = _load()
    global _MAX_JOB_HISTORY, _JOB_RETENTION_HOURS
    _MAX_JOB_HISTORY = ns["config"].INGEST_JOB_HISTORY_LIMIT
    _JOB_RETENTION_HOURS = ns["config"].INGEST_JOB_RETENTION_HOURS
    # The form is read here and not declared as a parameter: FastAPI would
    # receive the whole file before running the first line of this function.
    _refuse_before_upload(request, ns)
    job_id = uuid.uuid4().hex
    async with request.form() as form:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(422, "No file was received. Choose a demo to upload.")
        name = Path(file.filename or "").name
        # FACEIT serves demos compressed (.dem.zst / .dem.gz); ensure_dem
        # decompresses them during ingest.
        if not name.lower().endswith((".dem", ".dem.zst", ".dem.gz")):
            raise HTTPException(
                400,
                "This file type is not supported. Choose a CS2 demo: its name ends "
                "with .dem, .dem.gz or .dem.zst.",
            )
        dest, upload_bytes, deduplicated = await _save_upload(file, name, job_id, ns)

    with _ingest_lock:
        _prune_jobs_locked()
        if deduplicated:
            # A finished job is not reused: a player may have opted out or back
            # in since. Ingesting again skips the voices already stored.
            for existing_id, existing in _ingest_jobs.items():
                if existing.get("demo_path") == str(dest) and existing["status"] in {
                    "queued",
                    "running",
                }:
                    return JSONResponse(
                        status_code=202,
                        content={
                            "job_id": existing_id,
                            "status": existing["status"],
                            "deduplicated": True,
                            "status_url": f"/api/voice/ingest/{existing_id}",
                        },
                    )
        _ingest_jobs[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "filename": name,
            "demo_path": str(dest),
            "upload_bytes": upload_bytes,
            "deduplicated": deduplicated,
            "owns_upload": not deduplicated,
            "created": time.time(),
            "started": None,
            "finished": None,
            "demo_id": None,
            "result": None,
            "error": None,
            "progress": {
                "phase": "queued",
                "current": 0,
                "total": 0,
                "percent": 0,
                "players": [],
                "message": "Waiting to start…",
            },
        }

    _ingest_queue.put((job_id, dest))
    return JSONResponse(
        status_code=202,
        content={
            "job_id": job_id,
            "status": "queued",
            "deduplicated": deduplicated,
            "status_url": f"/api/voice/ingest/{job_id}",
        },
    )


@router.get("/ingest/{job_id}")
def ingest_status(job_id: str):
    job = _job_snapshot(job_id)
    if job is None:
        raise HTTPException(
            404, "This upload is no longer known to the app. Upload the demo again."
        )
    return job


# --- players ----------------------------------------------------------------


@router.get("/players")
def players():
    ns = _load()
    out = []
    for p in ns["store"].all_players():
        embs = ns["store"].embeddings_for(p.steamid)
        out.append(
            {
                "steamid": p.steamid,
                "nickname": p.nickname,
                "clip_count": len(embs),
                "audio_sec": sum(e.audio_sec for e in embs),
            }
        )
    return out


# --- opt-out ----------------------------------------------------------------


@contextmanager
def _opted_out_as_403(ns: dict) -> Iterator[None]:
    try:
        yield
    except ns["store"].OptedOutError as e:
        raise HTTPException(403, f"{e}, so nothing is stored about them.") from e


@router.get("/opt-outs")
def opt_outs():
    ns = _load()
    return [
        {"steamid": steamid, "opted_out_at": since}
        for steamid, since in ns["store"].opted_out_players()
    ]


@router.put("/opt-outs/{steamid}")
def opt_out(steamid: str):
    """Delete a player's voiceprints and data, and skip them in later ingests."""
    ns = _load()
    try:
        deleted = ns["store"].opt_out(steamid)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"steamid": steamid, "deleted_voiceprints": deleted}


@router.delete("/opt-outs/{steamid}")
def opt_in(steamid: str):
    """Remove a player from the exclusion list. Deleted data is not restored."""
    ns = _load()
    if not ns["store"].opt_in(steamid):
        raise HTTPException(404, "This player is not on the opt-out list.")
    return {"steamid": steamid}


# --- compare two players ----------------------------------------------------


@contextmanager
def _refusals_as_http_errors(ns: dict) -> Iterator[None]:
    try:
        yield
    except ns["store"].OptedOutError as e:
        raise HTTPException(
            403, "This player asked not to be analysed, so nothing is stored."
        ) from e
    except ns["compare"].UnknownSpeakerError as e:
        raise HTTPException(404, str(e)) from e
    except ns["compare"].CannotCompareError as e:
        raise HTTPException(422, str(e)) from e


def _speaker_json(speaker) -> dict:
    return {
        "steamid": speaker.steamid,
        "nickname": speaker.nickname,
        "speech_sec": round(speaker.speech_sec, 1),
        "has_clip": speaker.has_clip,
    }


@router.get("/demos")
def demos():
    return [
        {
            "demo_id": demo.id,
            "name": demo.name,
            "created_at": f"{demo.created_at.isoformat()}Z",
            "speaker_count": speaker_count,
        }
        for demo, speaker_count in _load()["store"].all_demos()
    ]


@router.get("/demos/{demo_id}/speakers")
def demo_speakers(demo_id: DemoId):
    """List everyone who talked in a demo, longest first."""
    store = _load()["store"]
    demo = store.get_demo(demo_id)
    if demo is None:
        raise HTTPException(404, "This demo does not exist.")
    return {
        "demo_id": demo.id,
        "name": demo.name,
        "speakers": [
            {**_speaker_json(speaker), "usable": speaker.usable}
            for speaker in store.speakers_in_demo(demo_id)
        ],
    }


@router.post("/compare")
def compare(req: CompareReq):
    """Tell whether two players, chosen in two demos, have the same voice."""
    ns = _load()
    ref = ns["compare"].SpeakerRef
    with _refusals_as_http_errors(ns):
        result = ns["compare"].compare_players(
            ref(req.a.demo_id, req.a.steamid), ref(req.b.demo_id, req.b.steamid)
        )

    def side(speaker, recordings: int) -> dict:
        demo = ns["store"].get_demo(speaker.demo_id)
        return {
            "demo_id": speaker.demo_id,
            "demo_name": demo.name if demo else None,
            **_speaker_json(speaker),
            "recordings": recordings,
        }

    return {
        "a": side(result.a, result.recordings_a),
        "b": side(result.b, result.recordings_b),
        "verdict": result.verdict,
        "confidence": result.confidence,
        "position": result.position,
        "score": round(result.score, 3),
        "warnings": result.warnings,
        "details": {
            "pair_scores": [round(score, 3) for score in result.pair_scores],
            "agreement": round(result.agreement, 2),
            "compared_speech_sec": round(result.compared_speech_sec, 1),
            "different_below": result.limits.different_below,
            "same_from": result.limits.same_from,
            "preprocessing": result.preprocessing,
        },
    }


@router.post("/closest")
def closest(req: ClosestReq):
    """Rank the players of another demo by how close their voice is."""
    ns = _load()
    chosen = ns["compare"].SpeakerRef(req.demo_id, req.steamid)
    with _refusals_as_http_errors(ns):
        results = ns["compare"].closest_players(chosen, req.other_demo_id)
    return {
        "results": [
            {
                **_speaker_json(result.b),
                "verdict": result.verdict,
                "position": result.position,
                "score": round(result.score, 3),
            }
            for result in results
        ]
    }


@router.get("/clips/{demo_id}/{steamid}")
def clip(demo_id: DemoId, steamid: SteamId, request: Request):
    """Play a short recording. It comes from the database, never from a path."""
    audio = _load()["store"].get_clip(demo_id, steamid)
    if audio is None:
        raise HTTPException(404, "There is no recording to play for this player.")
    # no-store: a browser must not keep the voice of someone who opts out.
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    # Browsers ask for a byte range to move inside the clip; Safari always does.
    wanted = re.fullmatch(
        r"bytes=([0-9]{1,9})-([0-9]{0,9})", request.headers.get("range", "")
    )
    if wanted:
        start = int(wanted[1])
        end = min(int(wanted[2] or len(audio)), len(audio) - 1)
        if start <= end:
            headers["Content-Range"] = f"bytes {start}-{end}/{len(audio)}"
            return Response(audio[start : end + 1], 206, headers, "audio/mpeg")
    return Response(audio, headers=headers, media_type="audio/mpeg")


# --- linking ----------------------------------------------------------------


@router.post("/verify")
def verify(req: VerifyReq):
    ns = _load()
    with _opted_out_as_403(ns):
        res = ns["linking"].is_same_person(
            req.steamid_a, req.steamid_b, threshold=req.threshold
        )
    if res is None:
        raise HTTPException(
            404,
            "One of these players has no stored voice. Upload a demo where they talk.",
        )
    pa = ns["store"].get_player(req.steamid_a)
    pb = ns["store"].get_player(req.steamid_b)
    evidence = asdict(res)
    evidence.pop("a_steamid", None)
    evidence.pop("b_steamid", None)
    return {
        "a": {"steamid": req.steamid_a, "nickname": pa.nickname if pa else None},
        "b": {"steamid": req.steamid_b, "nickname": pb.nickname if pb else None},
        **evidence,
    }


@router.post("/match")
def match(req: MatchReq):
    ns = _load()
    with _opted_out_as_403(ns):
        results = ns["linking"].compare_with_matches(
            req.steamid, k=req.k, threshold=req.threshold
        )
    threshold = (
        ns["config"].DEFAULT_THRESHOLD if req.threshold is None else req.threshold
    )
    matches = []
    for result, evidence in results:
        matches.append(
            {
                "steamid": result.steamid,
                "nickname": result.nickname,
                "score": result.score,
                "clip_count": result.clip_count,
                "audio_sec": result.audio_sec,
                "verdict": evidence.verdict,
                "median_score": evidence.score,
                "agreement": evidence.agreement,
                "same_pair_fraction": evidence.same_pair_fraction,
                "evidence_quality": evidence.evidence_quality,
                "reasons": evidence.reasons,
            }
        )
    return {
        "threshold": threshold,
        "matches": matches,
    }


@router.get("/demo/{demo_id}/cluster")
def demo_cluster(demo_id: int, threshold: float | None = None):
    ns = _load()
    groups = ns["linking"].cluster_demo(demo_id, threshold=threshold)
    named = []
    for g in groups:
        row = []
        for sid in g:
            p = ns["store"].get_player(sid)
            row.append({"steamid": sid, "nickname": p.nickname if p else None})
        named.append(row)
    return {"demo_id": demo_id, "groups": named}
