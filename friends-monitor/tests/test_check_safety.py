# SPDX-License-Identifier: AGPL-3.0-only
"""A check must never store or announce something FACEIT did not say."""

from __future__ import annotations

import http.client
import io
import json
import sqlite3
import sys
from pathlib import Path

import pytest

FRIENDS_DIR = Path(__file__).resolve().parents[1]
if str(FRIENDS_DIR) not in sys.path:
    sys.path.insert(0, str(FRIENDS_DIR))

import faceit_friends as fm  # noqa: E402

GUID_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ALPHA = {"id": "friend-a", "nickname": "Alpha"}
BRAVO = {"id": "friend-b", "nickname": "Bravo"}
WEBHOOK = "https://discord.invalid/hook"


def page(friends: object, **extra: object) -> dict:
    return {"payload": {"friends": friends, "has_more": False, **extra}}


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Use temporary files, no waiting, and no network."""

    def no_network(*_args: object, **_kwargs: object) -> None:
        pytest.fail("a test tried to use the network")

    monkeypatch.setattr(fm, "DB_PATH", tmp_path / "faceit.db")
    monkeypatch.setattr(fm, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(fm.urllib.request, "urlopen", no_network)
    monkeypatch.setattr(fm.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(fm.log, "handlers", [])


@pytest.fixture
def conn():
    connection = fm.db_connect()
    yield connection
    connection.close()


@pytest.fixture
def alerts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sent: list[str] = []

    def fake_send(webhook: str, content: str, username: str | None = None) -> bool:
        sent.append(content)
        return True

    monkeypatch.setattr(fm, "send_discord", fake_send)
    return sent


def answer_with(monkeypatch: pytest.MonkeyPatch, *pages: dict) -> None:
    """Make FACEIT answer with these JSON bodies, one per request."""
    remaining = iter(pages)
    monkeypatch.setattr(fm, "_http_get_json", lambda _url: next(remaining))


def check(conn: sqlite3.Connection, guid: str = GUID_A) -> tuple[int, int]:
    account = {"guid": guid, "label": "test"}
    changes = fm.process_account(conn, account, WEBHOOK, "", alert_on_seed=False)
    conn.commit()
    return changes


def stored(guid: str = GUID_A) -> tuple[list[str], list[tuple[str, str]]]:
    """Read friends and events through a second connection (committed data)."""
    other = sqlite3.connect(fm.DB_PATH)
    try:
        friends = other.execute(
            "SELECT friend_id FROM snapshot WHERE account_id = ? ORDER BY friend_id",
            (guid,),
        ).fetchall()
        events = other.execute(
            "SELECT kind, friend_id FROM event ORDER BY kind, friend_id"
        ).fetchall()
    finally:
        other.close()
    return [row[0] for row in friends], events


# --------------------------------------------------------------------------- #
# Incomplete answers
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({}, id="no payload"),
        pytest.param({"payload": None}, id="null payload"),
        pytest.param({"payload": []}, id="payload is a list"),
        pytest.param({"payload": {}}, id="no friends field"),
        pytest.param(page(None), id="null friends"),
        pytest.param(page([ALPHA], has_more=True), id="more pages but no cursor"),
        pytest.param(
            page([ALPHA], has_more=True, next_cursor=""), id="more pages, empty cursor"
        ),
    ],
)
def test_incomplete_answer_leaves_the_snapshot_untouched(
    answer: dict,
    conn: sqlite3.Connection,
    alerts: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer_with(monkeypatch, page([ALPHA, BRAVO]), answer)
    check(conn)

    with pytest.raises(fm.ApiError):
        check(conn)

    assert stored() == (["friend-a", "friend-b"], [])
    assert len(alerts) == 1
    assert "fetch failed" in alerts[0]


def test_reaching_the_page_limit_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    endless = page([ALPHA], has_more=True, next_cursor="next")
    monkeypatch.setattr(fm, "_http_get_json", lambda _url: endless)
    with pytest.raises(fm.ApiError, match="more than"):
        fm.fetch_all_friends(GUID_A)


def test_last_allowed_page_is_still_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fm, "MAX_PAGES", 2)
    answer_with(
        monkeypatch,
        page([ALPHA], has_more=True, next_cursor="next"),
        page([ALPHA, BRAVO]),
    )
    assert fm.fetch_all_friends(GUID_A) == [ALPHA, BRAVO]


def test_losing_every_friend_is_a_real_change(
    conn: sqlite3.Connection, alerts: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    answer_with(monkeypatch, page([ALPHA]), page([]))
    check(conn)
    assert check(conn) == (0, 1)
    assert stored() == ([], [("removed", "friend-a")])


class FakeResponse(io.BytesIO):
    status = 200


@pytest.mark.parametrize("body", [b"<html>checking your browser</html>", b"[]"])
def test_a_200_that_is_not_a_json_object_is_an_api_error(
    body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        fm.urllib.request, "urlopen", lambda *_a, **_k: FakeResponse(body)
    )
    with pytest.raises(fm.ApiError):
        fm.fetch_all_friends(GUID_A)


def test_a_truncated_download_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    class Truncated(FakeResponse):
        def read(self, *_args: object) -> bytes:
            raise http.client.IncompleteRead(b"{")

    answers = iter([Truncated(), FakeResponse(json.dumps(page([ALPHA])).encode())])
    monkeypatch.setattr(fm.urllib.request, "urlopen", lambda *_a, **_k: next(answers))
    assert fm.fetch_all_friends(GUID_A) == [ALPHA]
