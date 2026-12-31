# SPDX-License-Identifier: AGPL-3.0-only
"""Ban cases: find the new account of a banned player.

A case watches some friends of a banned player. An account that several of them
add after the ban is a suspect: a lead to look at, never proof.

Suspects are not stored. They are computed from the friend snapshots, so they
always match the latest check. Only what cannot be recomputed is saved: the
case itself, the banned player's old friends, dismissed suspects and what
Discord was already told.
"""

from __future__ import annotations

import sqlite3
import time
from datetime import UTC, datetime, timedelta

import faceit_friends as fm

MAX_WATCHED = 30
# Creation dates need one request per account. Suspects left out by the limit
# are looked up during the next check, results are kept in the player table.
MAX_LOOKUPS_PER_CHECK = 20
LOOKUP_DELAY_S = 0.5
LOOKUP_RETRY_AFTER = timedelta(days=1)

# --------------------------------------------------------------------------- #
# Saving cases
# --------------------------------------------------------------------------- #


def save_player(
    conn: sqlite3.Connection, player: dict, *, looked_up: bool = True
) -> None:
    """Store a profile without losing a value that is missing this time."""
    conn.execute(
        """
        INSERT INTO player (guid, nickname, avatar, steamid, created_at, looked_up_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(guid) DO UPDATE SET
            nickname = COALESCE(excluded.nickname, player.nickname),
            avatar = COALESCE(excluded.avatar, player.avatar),
            steamid = COALESCE(excluded.steamid, player.steamid),
            created_at = COALESCE(excluded.created_at, player.created_at),
            looked_up_at = COALESCE(excluded.looked_up_at, player.looked_up_at)
        """,
        (
            player["guid"],
            player.get("nickname"),
            player.get("avatar"),
            player.get("steamid"),
            player.get("created_at"),
            fm._now_iso() if looked_up else None,
        ),
    )


def _set_watched(conn: sqlite3.Connection, case_id: int, guids: list[str]) -> None:
    conn.execute("DELETE FROM case_watched WHERE case_id = ?", (case_id,))
    conn.executemany(
        "INSERT INTO case_watched (case_id, account_id) VALUES (?, ?)",
        [(case_id, guid) for guid in guids],
    )


def create_case(
    conn: sqlite3.Connection,
    banned_id: str,
    since: str,
    watched: list[str],
    old_friends: set[str],
) -> int:
    """Save a new case. The players must already be in the player table."""
    with conn:
        case_id = conn.execute(
            "INSERT INTO ban_case (banned_id, since) VALUES (?, ?)", (banned_id, since)
        ).lastrowid
        _set_watched(conn, case_id, watched)
        conn.executemany(
            "INSERT INTO case_old_friend (case_id, friend_id) VALUES (?, ?)",
            [(case_id, friend_id) for friend_id in old_friends],
        )
    return case_id


def update_case(
    conn: sqlite3.Connection,
    case_id: int,
    since: str | None = None,
    watched: list[str] | None = None,
) -> None:
    with conn:
        if since is not None:
            conn.execute("UPDATE ban_case SET since = ? WHERE id = ?", (since, case_id))
        if watched is not None:
            _set_watched(conn, case_id, watched)


def delete_case(conn: sqlite3.Connection, case_id: int) -> bool:
    with conn:
        for table in ("case_watched", "case_old_friend", "case_suspect"):
            conn.execute(f"DELETE FROM {table} WHERE case_id = ?", (case_id,))
        deleted = conn.execute("DELETE FROM ban_case WHERE id = ?", (case_id,))
    return deleted.rowcount > 0


def set_dismissed(
    conn: sqlite3.Connection, case_id: int, friend_id: str, dismissed: bool
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO case_suspect (case_id, friend_id, dismissed) VALUES (?, ?, ?) "
            "ON CONFLICT(case_id, friend_id) DO UPDATE SET "
            "dismissed = excluded.dismissed",
            (case_id, friend_id, int(dismissed)),
        )


def case_ids(conn: sqlite3.Connection) -> list[int]:
    return [row[0] for row in conn.execute("SELECT id FROM ban_case ORDER BY id")]


def watched_accounts(
    conn: sqlite3.Connection, case_id: int | None = None
) -> list[dict]:
    """Accounts to check for one case, or for every case, each listed once."""
    rows = conn.execute(
        """
        SELECT DISTINCT w.account_id, p.nickname
          FROM case_watched AS w
          LEFT JOIN player AS p ON p.guid = w.account_id
         WHERE ? IS NULL OR w.case_id = ?
         ORDER BY w.account_id
        """,
        (case_id, case_id),
    )
    return [{"guid": guid, "label": nickname or guid} for guid, nickname in rows]


# --------------------------------------------------------------------------- #
# Suspects
# --------------------------------------------------------------------------- #


def _possible_accounts(conn: sqlite3.Connection, case_id: int) -> list[dict]:
    """Every account the watched people may have added since the ban.

    Leaves out the banned player, their old friends, the watched people, and
    friendships that we know are older than the ban.
    """
    rows = conn.execute(
        """
        SELECT s.friend_id, s.nickname, s.account_id, watched_player.nickname,
               added.ts, s.first_seen
          FROM ban_case AS c
          JOIN case_watched AS w ON w.case_id = c.id
          JOIN snapshot AS s ON s.account_id = w.account_id
          LEFT JOIN player AS watched_player ON watched_player.guid = w.account_id
          LEFT JOIN (SELECT account_id, friend_id, MAX(ts) AS ts
                       FROM event
                      WHERE kind = 'added'
                      GROUP BY account_id, friend_id) AS added
            ON added.account_id = s.account_id AND added.friend_id = s.friend_id
         WHERE c.id = ?
           AND s.friend_id != c.banned_id
           AND s.friend_id NOT IN
               (SELECT account_id FROM case_watched WHERE case_id = c.id)
           AND s.friend_id NOT IN
               (SELECT friend_id FROM case_old_friend WHERE case_id = c.id)
           AND substr(COALESCE(added.ts, s.first_seen), 1, 10) >= c.since
         ORDER BY COALESCE(added.ts, s.first_seen), s.account_id
        """,
        (case_id,),
    )
    accounts: dict[str, dict] = {}
    for guid, nickname, watched_id, watched_nickname, added_at, first_seen in rows:
        account = accounts.setdefault(
            guid, {"guid": guid, "nickname": nickname, "added_by": []}
        )
        account["added_by"].append(
            {
                "guid": watched_id,
                "nickname": watched_nickname,
                "seen_at": added_at or first_seen,
                # Without an "added" event, the friendship is older than our
                # first look at this list and its real date is unknown.
                "was_there_at_first_check": added_at is None,
            }
        )
    return list(accounts.values())


def _seen_being_added(account: dict) -> int:
    """How many watched people were seen adding this account."""
    return sum(not link["was_there_at_first_check"] for link in account["added_by"])


def _looks_new(suspect: dict) -> bool:
    """Created after the ban, or seen being added by several watched people."""
    return bool(suspect["created_after_ban"]) or _seen_being_added(suspect) >= 2


def _rank(suspect: dict) -> tuple:
    """Sort key, the least likely suspect first."""
    return (
        # Friends often have other friends in common. Without a sign that the
        # account is new, sharing it says little, however many people do.
        _looks_new(suspect),
        suspect["added_by_count"],
        bool(suspect["created_after_ban"]),
        max(link["seen_at"] for link in suspect["added_by"]),
        suspect["account_created_at"] or "",
        suspect["guid"],
    )


def find_suspects(conn: sqlite3.Connection, case_id: int) -> list[dict]:
    """Suspects of a case, most likely first. Uses stored data only."""
    case = conn.execute(
        "SELECT since FROM ban_case WHERE id = ?", (case_id,)
    ).fetchone()
    if case is None:
        return []
    since = case[0]
    players = {
        guid: (avatar, steamid, created_at)
        for guid, avatar, steamid, created_at in conn.execute(
            "SELECT guid, avatar, steamid, created_at FROM player"
        )
    }
    dismissed = {
        row[0]
        for row in conn.execute(
            "SELECT friend_id FROM case_suspect WHERE case_id = ? AND dismissed",
            (case_id,),
        )
    }
    old_friends_known = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM case_old_friend WHERE case_id = ?)", (case_id,)
    ).fetchone()[0]

    suspects = []
    for account in _possible_accounts(conn, case_id):
        guid = account["guid"]
        avatar, steamid, created_at = players.get(guid, (None, None, None))
        suspect = {
            "guid": guid,
            "nickname": account["nickname"],
            "avatar": avatar,
            "steamid": steamid,
            "account_created_at": created_at,
            "created_after_ban": created_at[:10] >= since if created_at else None,
            "added_by": account["added_by"],
            "added_by_count": len(account["added_by"]),
            "dismissed": guid in dismissed,
        }
        # When the old friends are unknown, an account that was already shared
        # may simply be one of them.
        shared_by_several = suspect["added_by_count"] >= 2 and old_friends_known
        if _looks_new(suspect) or shared_by_several:
            suspects.append(suspect)
    return sorted(suspects, key=_rank, reverse=True)


def list_cases(conn: sqlite3.Connection) -> list[dict]:
    """Every case in short form, newest first."""
    rows = conn.execute(
        """
        SELECT c.id, c.since, c.last_checked, c.banned_id, p.nickname, p.avatar,
               (SELECT COUNT(*) FROM case_watched WHERE case_id = c.id)
          FROM ban_case AS c
          LEFT JOIN player AS p ON p.guid = c.banned_id
         ORDER BY c.id DESC
        """
    ).fetchall()
    return [
        {
            "id": case_id,
            "banned": {"guid": guid, "nickname": nickname, "avatar": avatar},
            "since": since,
            "watched_count": watched_count,
            "suspect_count": sum(
                not suspect["dismissed"] for suspect in find_suspects(conn, case_id)
            ),
            "last_checked": last_checked,
        }
        for case_id, since, last_checked, guid, nickname, avatar, watched_count in rows
    ]


def get_case(conn: sqlite3.Connection, case_id: int) -> dict | None:
    """One case with its watched accounts and suspects."""
    row = conn.execute(
        """
        SELECT c.since, c.last_checked, c.banned_id, p.nickname, p.avatar, p.steamid
          FROM ban_case AS c
          LEFT JOIN player AS p ON p.guid = c.banned_id
         WHERE c.id = ?
        """,
        (case_id,),
    ).fetchone()
    if row is None:
        return None
    since, last_checked, guid, nickname, avatar, steamid = row
    watched = conn.execute(
        """
        SELECT w.account_id, p.nickname, p.avatar, k.last_checked, k.error,
               CASE WHEN st.account_id IS NOT NULL THEN
                   (SELECT COUNT(*) FROM snapshot WHERE account_id = w.account_id)
               END
          FROM case_watched AS w
          LEFT JOIN player AS p ON p.guid = w.account_id
          LEFT JOIN account_check AS k ON k.account_id = w.account_id
          LEFT JOIN account_state AS st ON st.account_id = w.account_id
         WHERE w.case_id = ?
         ORDER BY p.nickname COLLATE NOCASE, w.account_id
        """,
        (case_id,),
    ).fetchall()
    return {
        "id": case_id,
        "banned": {
            "guid": guid,
            "nickname": nickname,
            "avatar": avatar,
            "steamid": steamid,
        },
        "since": since,
        "last_checked": last_checked,
        "watched": [
            {
                "guid": account[0],
                "nickname": account[1],
                "avatar": account[2],
                "friend_count": account[5],
                "last_checked": account[3],
                "error": account[4],
            }
            for account in watched
        ],
        "suspects": find_suspects(conn, case_id),
    }


# --------------------------------------------------------------------------- #
# After a check
# --------------------------------------------------------------------------- #


def _profiles_to_look_up(conn: sqlite3.Connection, case_id: int) -> list[str]:
    """Accounts whose creation date would help, the most useful first.

    An account that one person already had at the first check is not worth a
    request: there can be hundreds of them. Watched people come last, only to
    show their avatar.
    """
    plausible = [
        account
        for account in _possible_accounts(conn, case_id)
        if len(account["added_by"]) >= 2 or _seen_being_added(account)
    ]
    plausible.sort(key=lambda a: (-len(a["added_by"]), -_seen_being_added(a)))
    wanted = [account["guid"] for account in plausible]
    wanted += [account["guid"] for account in watched_accounts(conn, case_id)]

    retry_before = (datetime.now(UTC) - LOOKUP_RETRY_AFTER).isoformat()
    already_known = {
        row[0]
        for row in conn.execute(
            "SELECT guid FROM player WHERE looked_up_at IS NOT NULL "
            "AND (created_at IS NOT NULL OR looked_up_at > ?)",
            (retry_before,),
        )
    }
    return [guid for guid in wanted if guid not in already_known]


def look_up_profiles(conn: sqlite3.Connection, case_id: int) -> None:
    """Fetch missing creation dates, slowly and only a few per check."""
    guids = _profiles_to_look_up(conn, case_id)[:MAX_LOOKUPS_PER_CHECK]
    for i, guid in enumerate(guids):
        if i:
            time.sleep(LOOKUP_DELAY_S)
        try:
            profile = fm.player_profile(fm.lookup_payload(guid))
        except fm.ApiError as e:
            if e.status not in (400, 404):
                fm.log.warning("Profile lookups stopped until the next check: %s", e)
                return
            profile = {}  # deleted account: remember not to ask again today
        with conn:
            save_player(conn, {**profile, "guid": guid})


def _strength(suspect: dict) -> int:
    """Grows when one more person adds the account or it turns out to be new."""
    return 2 * suspect["added_by_count"] + bool(suspect["created_after_ban"])


def _alert_text(case: dict, suspects: list[dict]) -> str:
    """One sentence about the new or stronger suspects, most likely first."""
    best = suspects[0]
    banned = case["banned"]["nickname"] or case["banned"]["guid"]
    friends = f"{best['added_by_count']} of the {len(case['watched'])} people you watch"
    name = f"`{best['nickname'] or best['guid']}`"
    created = ", and was created after the ban" if best["created_after_ban"] else ""
    if len(suspects) == 1:
        return (
            f"🔎 Possible new account of **{banned}**: {name} is now a friend of "
            f"{friends}{created}."
        )
    return (
        f"🔎 {len(suspects)} possible new accounts of **{banned}**: the most likely, "
        f"{name}, is now a friend of {friends}{created}."
    )


def finish_check(
    conn: sqlite3.Connection, case_id: int, webhook: str, ping: str
) -> None:
    """Look up the candidates of a case, then announce what changed."""
    look_up_profiles(conn, case_id)

    # As for friend changes: save first, announce after, never announce twice.
    conn.execute("BEGIN IMMEDIATE")
    with conn:
        case = get_case(conn, case_id)
        if case is None:  # deleted during the check
            return
        if any(w["last_checked"] and not w["error"] for w in case["watched"]):
            conn.execute(
                "UPDATE ban_case SET last_checked = ? WHERE id = ?",
                (fm._now_iso(), case_id),
            )
        announced = dict(
            conn.execute(
                "SELECT friend_id, alerted_strength FROM case_suspect "
                "WHERE case_id = ?",
                (case_id,),
            ).fetchall()
        )
        stronger = [
            suspect
            for suspect in case["suspects"]
            if not suspect["dismissed"]
            and _strength(suspect) > announced.get(suspect["guid"], 0)
        ]
        conn.executemany(
            "INSERT INTO case_suspect (case_id, friend_id, alerted_strength) "
            "VALUES (?, ?, ?) ON CONFLICT(case_id, friend_id) DO UPDATE SET "
            "alerted_strength = excluded.alerted_strength",
            [(case_id, s["guid"], _strength(s)) for s in stronger],
        )

    if stronger:
        text = _alert_text(case, stronger)
        fm.log.info("[case %d] %s", case_id, text)
        if webhook and not fm.send_discord(webhook, f"{ping} {text}".strip()):
            fm.log.warning("[case %d] alert not delivered", case_id)
