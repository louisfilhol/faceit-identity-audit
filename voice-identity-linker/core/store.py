# SPDX-License-Identifier: AGPL-3.0-only
"""SQLite-backed store for demos, players, and voiceprint embeddings.

Embeddings are stored as raw float32 BLOBs (192 * 4 = 768 bytes each) and
decoded back to numpy on read. For <10k embeddings, in-memory numpy cosine
search is fast enough that we don't need FAISS/sqlite-vec — and it keeps the
install light (important given disk constraints).

Every operation opens its own short-lived connection, so threads never share
one, and every write is a single transaction. Nothing is cached in memory:
another process (the CLI next to the web server) can change the file at any time.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import config
import numpy as np

from core import storage
from core.embedder import EmbeddingOutput
from core.models import Demo, Embedding, Player, Recording, Speaker

log = logging.getLogger(__name__)

# How long an operation waits for another connection's write to finish.
BUSY_TIMEOUT_SEC = 30.0

_schema_lock = threading.Lock()
_schema_ready: set[str] = set()  # database paths already created/migrated


SCHEMA = """
CREATE TABLE IF NOT EXISTS demos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source          TEXT NOT NULL,
    path            TEXT NOT NULL,
    fingerprint     TEXT,
    name            TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS players (
    steamid   TEXT PRIMARY KEY,
    nickname  TEXT,
    notes     TEXT,
    first_seen TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS embeddings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid    TEXT NOT NULL,
    demo_id    INTEGER NOT NULL,
    vector     BLOB NOT NULL,
    clip_count INTEGER NOT NULL DEFAULT 1,
    audio_sec  REAL NOT NULL DEFAULT 0,
    preprocessing TEXT NOT NULL DEFAULT 'none',
    raw_audio_sec REAL NOT NULL DEFAULT 0,
    speech_ratio REAL NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (demo_id) REFERENCES demos(id),
    FOREIGN KEY (steamid) REFERENCES players(steamid)
);
-- Everyone who talked in a demo, including those with too little speech for a
-- voiceprint. The nickname is the one they had in that demo. The clip is a short
-- MP3: kept here and not in a file, it is stored and deleted in the same
-- transaction as the rest.
CREATE TABLE IF NOT EXISTS demo_speakers (
    demo_id    INTEGER NOT NULL,
    steamid    TEXT NOT NULL,
    nickname   TEXT,
    speech_sec REAL NOT NULL,
    clip       BLOB,
    PRIMARY KEY (demo_id, steamid),
    FOREIGN KEY (demo_id) REFERENCES demos(id),
    FOREIGN KEY (steamid) REFERENCES players(steamid)
);
CREATE TABLE IF NOT EXISTS opted_out (
    steamid    TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_emb_steamid ON embeddings(steamid);
CREATE INDEX IF NOT EXISTS idx_emb_demo ON embeddings(demo_id);
"""

# Databases from older releases also have a players.consent column and a
# consent_log table. Nothing reads them: consent = 0 was only the default value
# and does not mean that the player opted out.
_EMBEDDING_MIGRATIONS = {
    "preprocessing": "TEXT NOT NULL DEFAULT 'none'",
    "raw_audio_sec": "REAL NOT NULL DEFAULT 0",
    "speech_ratio": "REAL NOT NULL DEFAULT 1",
}


def _migrate_schema(c: sqlite3.Connection) -> None:
    """Add what is missing from databases created by older releases."""
    demo_columns = {row[1] for row in c.execute("PRAGMA table_info(demos)").fetchall()}
    if "fingerprint" not in demo_columns:
        c.execute("ALTER TABLE demos ADD COLUMN fingerprint TEXT")
    if "name" not in demo_columns:
        c.execute("ALTER TABLE demos ADD COLUMN name TEXT")
    c.execute("CREATE INDEX IF NOT EXISTS idx_demo_fingerprint ON demos(fingerprint)")
    columns = {row[1] for row in c.execute("PRAGMA table_info(embeddings)").fetchall()}
    for name, declaration in _EMBEDDING_MIGRATIONS.items():
        if name not in columns:
            c.execute(f"ALTER TABLE embeddings ADD COLUMN {name} {declaration}")
    # Demos ingested before demo_speakers existed: only voiceprints are known.
    c.execute(
        "INSERT OR IGNORE INTO demo_speakers (demo_id, steamid, nickname, speech_sec) "
        "SELECT e.demo_id, e.steamid, p.nickname, SUM(e.audio_sec) "
        "FROM embeddings e LEFT JOIN players p ON p.steamid = e.steamid "
        "GROUP BY e.demo_id, e.steamid"
    )


def _open() -> sqlite3.Connection:
    # isolation_level=None: transactions are opened explicitly, see _transaction.
    c = sqlite3.connect(
        str(config.DB_PATH), timeout=BUSY_TIMEOUT_SEC, isolation_level=None
    )
    c.row_factory = sqlite3.Row
    # Overwrite deleted rows with zeros instead of leaving them in free pages.
    c.execute("PRAGMA secure_delete = ON")
    return c


class OptedOutError(Exception):
    """The operation involves a player who asked not to be processed."""

    def __init__(self, steamid: str) -> None:
        self.steamid = steamid
        super().__init__(f"{steamid} has opted out of voice analysis")


def _ensure_schema() -> None:
    """Create or migrate the database the first time this process uses it."""
    path = str(config.DB_PATH)
    with _schema_lock:
        if path in _schema_ready and config.DB_PATH.exists():
            return
        config.ensure_dirs()
        c = _open()
        try:
            c.executescript("BEGIN IMMEDIATE;" + SCHEMA)
            _migrate_schema(c)
            c.execute("COMMIT")
        finally:
            c.close()
        _schema_ready.add(path)


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    """A connection for one operation, closed afterwards."""
    _ensure_schema()
    c = _open()
    try:
        yield c
    finally:
        c.close()


@contextmanager
def _transaction() -> Iterator[sqlite3.Connection]:
    """All-or-nothing write: closing before COMMIT rolls everything back.

    IMMEDIATE takes the write lock up front, so what the block reads cannot
    change before it writes, and waiting writers queue on the busy timeout.
    """
    with _connection() as c:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")


# --- Demos ------------------------------------------------------------------


def add_demo(
    source: str, path: str, fingerprint: str | None = None, name: str | None = None
) -> int:
    """Return the id of this demo, registering it if it is new.

    `name` is the file name to show to the user.
    """
    with _transaction() as c:
        return _find_or_add_demo(c, source, path, fingerprint, name)


def _find_or_add_demo(
    c: sqlite3.Connection,
    source: str,
    path: str,
    fingerprint: str | None,
    name: str | None,
) -> int:
    demo_id = _find_demo(c, source, path, fingerprint)
    if demo_id is None:
        cur = c.execute(
            "INSERT INTO demos (source, path, fingerprint, name) VALUES (?, ?, ?, ?)",
            (source, str(path), fingerprint, name),
        )
        return int(cur.lastrowid)
    # Demos from older releases have no name until they are ingested again.
    c.execute(
        "UPDATE demos SET name = ? WHERE id = ? AND name IS NULL", (name, demo_id)
    )
    return demo_id


def _find_demo(
    c: sqlite3.Connection, source: str, path: str, fingerprint: str | None
) -> int | None:
    if fingerprint:
        existing = c.execute(
            "SELECT id, path FROM demos WHERE fingerprint = ? ORDER BY id LIMIT 1",
            (fingerprint,),
        ).fetchone()
        if existing:
            # Retention may have removed an older generated/raw path. Point the
            # canonical DB record at the live copy without creating duplicate
            # evidence rows for the same raw demo fingerprint.
            if not Path(existing["path"]).exists() and Path(path).exists():
                c.execute(
                    "UPDATE demos SET source = ?, path = ? WHERE id = ?",
                    (source, str(path), existing["id"]),
                )
            return int(existing["id"])
    existing = c.execute(
        "SELECT id, fingerprint FROM demos WHERE path = ? ORDER BY id LIMIT 1",
        (str(path),),
    ).fetchone()
    if existing:
        if fingerprint and not existing["fingerprint"]:
            c.execute(
                "UPDATE demos SET fingerprint = ? WHERE id = ?",
                (fingerprint, existing["id"]),
            )
        return int(existing["id"])
    return None


def get_demo(demo_id: int) -> Demo | None:
    with _connection() as c:
        row = c.execute("SELECT * FROM demos WHERE id = ?", (demo_id,)).fetchone()
    return _row_to_demo(row) if row else None


def all_demos() -> list[tuple[Demo, int]]:
    """Return every demo with how many players talked in it, newest first."""
    with _connection() as c:
        rows = c.execute(
            "SELECT demos.*, (SELECT COUNT(*) FROM demo_speakers "
            "WHERE demo_id = demos.id) AS speaker_count FROM demos ORDER BY id DESC"
        ).fetchall()
    return [(_row_to_demo(row), row["speaker_count"]) for row in rows]


def _row_to_demo(row: sqlite3.Row) -> Demo:
    name = row["name"] or Path(row["path"]).name
    if re.match(r"[0-9a-f]{64}\.", name):  # an old web upload, stored by its hash
        name = f"Demo {row['id']}"
    return Demo(
        id=row["id"],
        source=row["source"],
        path=row["path"],
        created_at=datetime.fromisoformat(row["created_at"]),
        fingerprint=row["fingerprint"],
        name=name,
    )


def demo_evidence_key(demo_id: int) -> str:
    """Stable key used to avoid counting duplicate demo evidence twice."""
    with _connection() as c:
        row = c.execute(
            "SELECT fingerprint, path FROM demos WHERE id = ?", (demo_id,)
        ).fetchone()
    if not row:
        return f"missing:{demo_id}"
    return row["fingerprint"] or row["path"] or f"demo:{demo_id}"


def delete_empty_demos_for_path(path: str) -> int:
    """Remove failed-ingest records only when nobody's voice belongs to them."""
    with _transaction() as c:
        cursor = c.execute(
            "DELETE FROM demos WHERE path = ? AND NOT EXISTS "
            "(SELECT 1 FROM embeddings WHERE embeddings.demo_id = demos.id) "
            "AND NOT EXISTS "
            "(SELECT 1 FROM demo_speakers WHERE demo_speakers.demo_id = demos.id)",
            (str(path),),
        )
        return cursor.rowcount


def update_demo_path(demo_id: int, source: str, path: str) -> None:
    """Move a demo record to the preferred live/canonical retained artifact."""
    with _transaction() as c:
        c.execute(
            "UPDATE demos SET source = ?, path = ? WHERE id = ?",
            (source, str(path), demo_id),
        )


# --- Players ----------------------------------------------------------------


def upsert_player(
    steamid: str, nickname: str | None = None, notes: str | None = None
) -> None:
    """Create or update a player, keeping existing fields that are not given."""
    with _transaction() as c:
        _upsert_player(c, steamid, nickname, notes)


def _upsert_player(
    c: sqlite3.Connection,
    steamid: str,
    nickname: str | None = None,
    notes: str | None = None,
) -> None:
    _refuse_opted_out(c, steamid)
    c.execute(
        "INSERT INTO players (steamid, nickname, notes) VALUES (?, ?, ?) "
        "ON CONFLICT (steamid) DO UPDATE SET "
        "nickname = COALESCE(excluded.nickname, nickname), "
        "notes = COALESCE(excluded.notes, notes)",
        (steamid, nickname, notes),
    )


def get_player(steamid: str) -> Player | None:
    with _connection() as c:
        row = c.execute(
            "SELECT * FROM players WHERE steamid = ?", (steamid,)
        ).fetchone()
    if not row:
        return None
    return Player(
        steamid=row["steamid"],
        nickname=row["nickname"],
        notes=row["notes"],
    )


def all_players() -> list[Player]:
    with _connection() as c:
        rows = c.execute("SELECT * FROM players ORDER BY nickname").fetchall()
    return [
        Player(
            steamid=r["steamid"],
            nickname=r["nickname"],
            notes=r["notes"],
        )
        for r in rows
    ]


# --- Opt-out ----------------------------------------------------------------


def _refuse_opted_out(c: sqlite3.Connection, steamid: str) -> None:
    if c.execute("SELECT 1 FROM opted_out WHERE steamid = ?", (steamid,)).fetchone():
        raise OptedOutError(steamid)


def require_not_opted_out(*steamids: str) -> None:
    """Raise OptedOutError if one of these players has opted out."""
    with _connection() as c:
        for steamid in steamids:
            _refuse_opted_out(c, steamid)


def opt_out(steamid: str) -> int:
    """Delete everything stored about a player and refuse them from now on.

    Works for a player who was never seen. Returns how many voiceprints were
    deleted. What remains is the SteamID on the exclusion list and its date.
    """
    if not re.fullmatch(r"7656[0-9]{13}", steamid):
        raise ValueError(
            "This is not a valid SteamID64: it has 17 digits and starts with 7656."
        )
    with _transaction() as c:
        c.execute("INSERT OR IGNORE INTO opted_out (steamid) VALUES (?)", (steamid,))
        deleted = c.execute(
            "DELETE FROM embeddings WHERE steamid = ?", (steamid,)
        ).rowcount
        c.execute("DELETE FROM demo_speakers WHERE steamid = ?", (steamid,))
        c.execute("DELETE FROM players WHERE steamid = ?", (steamid,))
        if c.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'consent_log'"
        ).fetchone():
            c.execute("DELETE FROM consent_log WHERE steamid = ?", (steamid,))
    # After the commit, so an ingest that is just finishing sees the opt-out or
    # has already moved its WAVs here. An ingest still running keeps its working
    # directory, but cannot store this player and deletes it when it ends.
    storage.remove_abandoned_workdirs(config.WAV_DIR)
    storage.delete_player_wavs(config.WAV_DIR, steamid)
    return deleted


def opt_in(steamid: str) -> bool:
    """Remove a player from the exclusion list. Deleted data is not restored."""
    with _transaction() as c:
        return bool(
            c.execute("DELETE FROM opted_out WHERE steamid = ?", (steamid,)).rowcount
        )


def opted_out_players() -> list[tuple[str, str]]:
    """Return (steamid, UTC date) for everyone on the exclusion list."""
    with _connection() as c:
        rows = c.execute(
            "SELECT steamid, created_at FROM opted_out ORDER BY created_at, steamid"
        ).fetchall()
    return [(row["steamid"], row["created_at"]) for row in rows]


# --- Speakers of a demo -----------------------------------------------------

_SPEAKER_COLUMNS = (
    "demo_id, steamid, nickname, speech_sec, clip IS NOT NULL AS has_clip, "
    "EXISTS (SELECT 1 FROM embeddings e WHERE e.demo_id = demo_speakers.demo_id "
    "AND e.steamid = demo_speakers.steamid) AS usable"
)


def speakers_in_demo(demo_id: int) -> list[Speaker]:
    """Return everyone who talked in a demo, longest first."""
    with _connection() as c:
        rows = c.execute(
            f"SELECT {_SPEAKER_COLUMNS} FROM demo_speakers "
            "WHERE demo_id = ? ORDER BY speech_sec DESC, steamid",
            (demo_id,),
        ).fetchall()
    return [_row_to_speaker(row) for row in rows]


def get_speaker(demo_id: int, steamid: str) -> Speaker | None:
    with _connection() as c:
        row = c.execute(
            f"SELECT {_SPEAKER_COLUMNS} FROM demo_speakers "
            "WHERE demo_id = ? AND steamid = ?",
            (demo_id, steamid),
        ).fetchone()
    return _row_to_speaker(row) if row else None


def _row_to_speaker(row: sqlite3.Row) -> Speaker:
    return Speaker(
        demo_id=row["demo_id"],
        steamid=row["steamid"],
        nickname=row["nickname"],
        speech_sec=row["speech_sec"],
        usable=bool(row["usable"]),
        has_clip=bool(row["has_clip"]),
    )


def get_clip(demo_id: int, steamid: str) -> bytes | None:
    """Return the playable MP3 of a player in a demo, if there is one."""
    with _connection() as c:
        row = c.execute(
            "SELECT clip FROM demo_speakers WHERE demo_id = ? AND steamid = ?",
            (demo_id, steamid),
        ).fetchone()
    return row["clip"] if row else None


def add_short_speakers(
    speakers: list[tuple[str, str | None, float]],
    *,
    source: str,
    path: str,
    fingerprint: str | None = None,
    name: str | None = None,
) -> int:
    """Remember players who talked too little for a voiceprint.

    `speakers` holds (steamid, nickname, seconds of speech). Anyone who opted out
    in the meantime is left out. Returns the demo id, see add_clip.
    """
    with _transaction() as c:
        demo_id = _find_or_add_demo(c, source, path, fingerprint, name)
        for steamid, nickname, speech_sec in speakers:
            try:
                _upsert_player(c, steamid, nickname)
            except OptedOutError:
                continue
            c.execute(
                "INSERT OR IGNORE INTO demo_speakers "
                "(demo_id, steamid, nickname, speech_sec) VALUES (?, ?, ?, ?)",
                (demo_id, steamid, nickname, speech_sec),
            )
        return demo_id


# --- Embeddings -------------------------------------------------------------


def _insert_embedding(
    c: sqlite3.Connection,
    steamid: str,
    demo_id: int,
    vector: np.ndarray,
    clip_count: int = 1,
    audio_sec: float = 0.0,
    preprocessing: str = "none",
    raw_audio_sec: float = 0.0,
    speech_ratio: float = 1.0,
) -> int:
    cur = c.execute(
        "INSERT INTO embeddings "
        "(steamid, demo_id, vector, clip_count, audio_sec, preprocessing, "
        "raw_audio_sec, speech_ratio) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            steamid,
            demo_id,
            vector.astype(np.float32).tobytes(),
            clip_count,
            audio_sec,
            preprocessing,
            raw_audio_sec,
            speech_ratio,
        ),
    )
    return int(cur.lastrowid)


def add_embedding(steamid: str, demo_id: int, vector: np.ndarray, **metadata) -> int:
    """Store one embedding; `metadata` is the optional columns of the row."""
    with _transaction() as c:
        _refuse_opted_out(c, steamid)
        return _insert_embedding(c, steamid, demo_id, vector, **metadata)


def add_clip(
    steamid: str,
    embedded: EmbeddingOutput,
    *,
    source: str,
    path: str,
    fingerprint: str | None = None,
    name: str | None = None,
    nickname: str | None = None,
    playable: bytes | None = None,
) -> tuple[int, bool]:
    """Store every window of one embedded clip, or none of them.

    `playable` is the short MP3 that the user can listen to.

    Embedding is slow, so the demo or the player may have been deleted since the
    ingest registered them: another ingest of the same demo failed, or the player
    opted out and back in. Both are registered again in this transaction. Returns
    the demo id, and False if this player's voice was already stored for it.
    """
    with _transaction() as c:
        _upsert_player(c, steamid, nickname)
        demo_id = _find_or_add_demo(c, source, path, fingerprint, name)
        if c.execute(
            "SELECT 1 FROM embeddings WHERE steamid = ? AND demo_id = ?",
            (steamid, demo_id),
        ).fetchone():
            return demo_id, False
        c.execute(
            "INSERT OR REPLACE INTO demo_speakers "
            "(demo_id, steamid, nickname, speech_sec, clip) VALUES (?, ?, ?, ?, ?)",
            (demo_id, steamid, nickname, embedded.speech_seconds, playable),
        )
        for vector, chunk_sec in zip(
            embedded.chunk_vectors, embedded.chunk_seconds, strict=True
        ):
            raw_chunk_sec = (
                embedded.raw_seconds * chunk_sec / embedded.speech_seconds
                if embedded.speech_seconds
                else 0.0
            )
            _insert_embedding(
                c,
                steamid,
                demo_id,
                vector,
                audio_sec=chunk_sec,
                preprocessing=embedded.preprocessing,
                raw_audio_sec=raw_chunk_sec,
                speech_ratio=embedded.speech_ratio,
            )
        return demo_id, True


def _row_to_emb(row: sqlite3.Row) -> Embedding:
    vec = np.frombuffer(row["vector"], dtype=np.float32).copy()
    return Embedding(
        id=row["id"],
        steamid=row["steamid"],
        demo_id=row["demo_id"],
        vector=vec,
        clip_count=row["clip_count"],
        audio_sec=row["audio_sec"],
        created_at=datetime.fromisoformat(row["created_at"]),
        preprocessing=row["preprocessing"],
        raw_audio_sec=row["raw_audio_sec"],
        speech_ratio=row["speech_ratio"],
    )


def embeddings_for(steamid: str) -> list[Embedding]:
    with _connection() as c:
        rows = c.execute(
            "SELECT * FROM embeddings WHERE steamid = ? ORDER BY created_at",
            (steamid,),
        ).fetchall()
    return [_row_to_emb(r) for r in rows]


def recordings_of(steamid: str) -> list[Recording]:
    """Return one voiceprint per demo of a player, whatever its length."""
    windows: dict[str, list[Embedding]] = {}
    for emb in embeddings_for(steamid):
        windows.setdefault(demo_evidence_key(emb.demo_id), []).append(emb)
    return [
        Recording(
            demo_key=demo_key,
            vector=_mean_by_player(embs)[steamid],
            speech_sec=sum(emb.audio_sec for emb in embs),
            preprocessing={emb.preprocessing or "none" for emb in embs},
        )
        for demo_key, embs in windows.items()
    ]


def embeddings_for_demo(demo_id: int) -> list[Embedding]:
    with _connection() as c:
        rows = c.execute(
            "SELECT * FROM embeddings WHERE demo_id = ?", (demo_id,)
        ).fetchall()
    return [_row_to_emb(r) for r in rows]


def all_embeddings() -> list[Embedding]:
    with _connection() as c:
        rows = c.execute("SELECT * FROM embeddings ORDER BY created_at").fetchall()
    return [_row_to_emb(r) for r in rows]


# --- Mean voiceprints -------------------------------------------------------


def _mean_by_player(embeddings: list[Embedding]) -> dict[str, np.ndarray]:
    """Return {steamid: duration-weighted mean embedding}."""
    sums: dict[str, np.ndarray] = {}
    weights: dict[str, float] = {}
    for emb in embeddings:
        weight = max(emb.audio_sec, 0.001)
        if emb.steamid in sums:
            sums[emb.steamid] += emb.vector * weight
            weights[emb.steamid] += weight
        else:
            sums[emb.steamid] = emb.vector.copy() * weight
            weights[emb.steamid] = weight
    return {sid: sums[sid] / weights[sid] for sid in sums}


def mean_vectors() -> dict[str, np.ndarray]:
    return _mean_by_player(all_embeddings())


def mean_vector(steamid: str) -> np.ndarray | None:
    return _mean_by_player(embeddings_for(steamid)).get(steamid)
