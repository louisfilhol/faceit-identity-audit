# SPDX-License-Identifier: AGPL-3.0-only
"""REST API for ban cases: which new account does a banned player use now?

The logic lives in friends-monitor/ban_cases.py. Error messages are full
sentences because the dashboard shows them as they are.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import ban_cases as bc
import faceit_friends as fm
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from web.routers import friends

router = APIRouter()


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    conn = fm.db_connect()
    try:
        yield conn
    finally:
        conn.close()


def _case_or_404(conn: sqlite3.Connection, case_id: int) -> dict:
    case = bc.get_case(conn, case_id)
    if case is None:
        raise HTTPException(404, "This case does not exist. It may have been deleted.")
    return case


# --------------------------------------------------------------------------- #
# Player lookup
# --------------------------------------------------------------------------- #


def _look_up(query: str) -> dict:
    """Return a FACEIT user payload, or fail with a readable message."""
    try:
        return fm.lookup_payload(query)
    except fm.ApiError as e:
        if e.status in (400, 404):
            raise HTTPException(
                404,
                f"No FACEIT player found for '{query.strip()}'. Check the spelling: "
                "capital letters matter.",
            )
        raise HTTPException(
            502, "FACEIT did not answer. Try again in a few minutes."
        ) from e


def _valid_guid(guid: str) -> str:
    if not fm.UUID_RE.fullmatch(guid):
        raise HTTPException(422, f"'{guid}' is not a FACEIT player ID.")
    return guid.lower()


@router.get("/lookup")
def lookup(q: str):
    if not q.strip():
        raise HTTPException(400, "Enter a FACEIT nickname or profile link.")
    return fm.player_profile(_look_up(q))


@router.get("/lookup/{guid}/friends")
def lookup_friends(guid: str):
    try:
        found = fm.fetch_all_friends(_valid_guid(guid))
    except fm.ApiError as e:
        raise HTTPException(404 if e.status == 404 else 502, fm.explain_error(e))
    return {
        "friends": [
            {
                "guid": friend["id"],
                "nickname": friend.get("nickname"),
                "avatar": friend.get("avatar") or None,
            }
            for friend in found
        ]
    }


# --------------------------------------------------------------------------- #
# Cases
# --------------------------------------------------------------------------- #


class NewCaseReq(BaseModel):
    banned_guid: str
    since: str
    watched_guids: list[str]


class CaseUpdateReq(BaseModel):
    since: str | None = None
    watched_guids: list[str] | None = None


class SuspectReq(BaseModel):
    dismissed: bool


def _valid_since(value: str) -> str:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, "Enter the ban date as year-month-day.")
    # One day of margin: it may already be tomorrow where the user lives.
    if day > datetime.now(UTC).date() + timedelta(days=1):
        raise HTTPException(422, "The ban date cannot be in the future.")
    return day.isoformat()


def _valid_watched(guids: list[str], banned_guid: str) -> list[str]:
    unique = list(dict.fromkeys(_valid_guid(guid) for guid in guids))
    if not 1 <= len(unique) <= bc.MAX_WATCHED:
        raise HTTPException(422, f"Choose 1 to {bc.MAX_WATCHED} players to watch.")
    if banned_guid in unique:
        raise HTTPException(
            422, "Watch friends of the banned player, not the banned player."
        )
    return unique


def _look_up_unknown(conn: sqlite3.Connection, guids: list[str]) -> list[dict]:
    """Profiles of the players we have no nickname for yet."""
    known = {
        row[0]
        for row in conn.execute("SELECT guid FROM player WHERE nickname IS NOT NULL")
    }
    profiles = []
    for guid in guids:
        if guid in known:
            continue
        if profiles:
            fm.time.sleep(bc.LOOKUP_DELAY_S)
        profiles.append(fm.player_profile(_look_up(guid)))
    return profiles


def _old_friends(payload: dict) -> tuple[set[str], list[dict]]:
    """The banned player's friends: their IDs, and the entries with nicknames.

    If the friend list cannot be read, the profile still holds the IDs. If that
    is empty too, the friends are unknown and the case works without them.
    """
    try:
        found = fm.fetch_all_friends(payload["id"])
    except fm.ApiError as e:
        fm.log.warning("Friend list of the banned player not readable: %s", e)
        found = []
    ids = {friend["id"] for friend in found} or set(payload.get("friends") or [])
    return ids, found


@router.get("/cases")
def list_cases():
    if not fm.DB_PATH.exists():
        return []
    with _database() as conn:
        return bc.list_cases(conn)


@router.post("/cases")
def create_case(req: NewCaseReq):
    banned_guid = _valid_guid(req.banned_guid)
    since = _valid_since(req.since)
    watched = _valid_watched(req.watched_guids, banned_guid)

    payload = _look_up(banned_guid)
    old_friends, entries = _old_friends(payload)
    with _database() as conn:
        with conn:
            bc.save_player(conn, fm.player_profile(payload))
            for friend in entries:
                if friend["id"] in watched:
                    player = {"guid": friend["id"], "nickname": friend.get("nickname")}
                    bc.save_player(conn, player, looked_up=False)
        profiles = _look_up_unknown(conn, watched)
        with conn:
            for profile in profiles:
                bc.save_player(conn, profile)
        case_id = bc.create_case(conn, banned_guid, since, watched, old_friends)
        return _case_or_404(conn, case_id)


@router.get("/cases/{case_id}")
def get_case(case_id: int):
    with _database() as conn:
        return _case_or_404(conn, case_id)


@router.patch("/cases/{case_id}")
def update_case(case_id: int, req: CaseUpdateReq):
    with _database() as conn:
        case = _case_or_404(conn, case_id)
        since = watched = None
        if req.since is not None:
            since = _valid_since(req.since)
        if req.watched_guids is not None:
            watched = _valid_watched(req.watched_guids, case["banned"]["guid"])
            profiles = _look_up_unknown(conn, watched)
            with conn:
                for profile in profiles:
                    bc.save_player(conn, profile)
        bc.update_case(conn, case_id, since, watched)
        return _case_or_404(conn, case_id)


@router.delete("/cases/{case_id}", status_code=204)
def delete_case(case_id: int) -> None:
    with _database() as conn:
        _case_or_404(conn, case_id)
        bc.delete_case(conn, case_id)


@router.post("/cases/{case_id}/check")
def check_case(case_id: int):
    with _database() as conn:
        _case_or_404(conn, case_id)
    friends.run_case_check(case_id)
    with _database() as conn:
        return _case_or_404(conn, case_id)


@router.put("/cases/{case_id}/suspects/{guid}")
def update_suspect(case_id: int, guid: str, req: SuspectReq):
    with _database() as conn:
        case = _case_or_404(conn, case_id)
        if guid not in {suspect["guid"] for suspect in case["suspects"]}:
            raise HTTPException(404, "This player is not a suspect in this case.")
        bc.set_dismissed(conn, case_id, guid, req.dismissed)
        return _case_or_404(conn, case_id)
