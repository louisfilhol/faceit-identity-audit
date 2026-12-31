# SPDX-License-Identifier: AGPL-3.0-only
"""A check must never store or announce something FACEIT did not say."""

from __future__ import annotations

import http.client
import io
import json
import logging
import sqlite3
import sys
import urllib.error
from pathlib import Path

import pytest

FRIENDS_DIR = Path(__file__).resolve().parents[1]
if str(FRIENDS_DIR) not in sys.path:
    sys.path.insert(0, str(FRIENDS_DIR))

import faceit_friends as fm  # noqa: E402

GUID_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
GUID_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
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
    return fm.process_account(conn, account, WEBHOOK, "", alert_on_seed=False)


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


# --------------------------------------------------------------------------- #
# Fetch, then write, then alert
# --------------------------------------------------------------------------- #


def assert_database_is_writable() -> None:
    other = sqlite3.connect(fm.DB_PATH, timeout=0)
    try:
        other.execute("BEGIN IMMEDIATE")
        other.rollback()
    finally:
        other.close()


def test_no_write_lock_is_held_during_network_calls(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = {GUID_A: [[ALPHA], [BRAVO]], GUID_B: [[], [ALPHA]]}

    def fetch(guid: str) -> list[dict]:
        assert_database_is_writable()
        return answers[guid].pop(0)

    def send(*_args: object) -> bool:
        assert_database_is_writable()
        return True

    monkeypatch.setattr(fm, "fetch_all_friends", fetch)
    monkeypatch.setattr(fm, "send_discord", send)
    assert [check(conn, guid) for guid in (GUID_A, GUID_B)] == [(0, 0), (0, 0)]
    assert [check(conn, guid) for guid in (GUID_A, GUID_B)] == [(1, 1), (1, 0)]


def test_change_is_committed_before_the_alert(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_by_alert = []

    def send(*_args: object) -> bool:
        seen_by_alert.append(stored())
        return True

    monkeypatch.setattr(fm, "send_discord", send)
    answer_with(monkeypatch, page([]), page([ALPHA]))
    check(conn)
    check(conn)
    assert seen_by_alert == [(["friend-a"], [("added", "friend-a")])]


def test_failed_write_changes_nothing_and_sends_no_alert(
    conn: sqlite3.Connection, alerts: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    answer_with(monkeypatch, page([ALPHA]), page([BRAVO]), page([BRAVO]))
    check(conn)

    with monkeypatch.context() as broken:

        def fail(*_args: object) -> None:
            raise sqlite3.OperationalError("disk full")

        broken.setattr(fm, "record_event", fail)
        with pytest.raises(sqlite3.OperationalError):
            check(conn)
    assert stored() == (["friend-a"], [])
    assert alerts == []

    # The change is not lost: the next check finds it again.
    assert check(conn) == (1, 1)
    assert len(alerts) == 2


def test_failed_alert_keeps_the_change_and_is_not_repeated(
    conn: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    attempts = []

    def discord_is_down(*_args: object, **_kwargs: object) -> None:
        attempts.append(1)
        raise urllib.error.URLError("down")

    monkeypatch.setattr(fm.urllib.request, "urlopen", discord_is_down)
    caplog.set_level(logging.WARNING, logger="faceit")
    answer_with(monkeypatch, page([]), page([ALPHA]), page([ALPHA]))
    check(conn)

    assert check(conn) == (1, 0)
    assert stored() == (["friend-a"], [("added", "friend-a")])
    assert "will not be sent again" in caplog.text

    assert check(conn) == (0, 0)
    assert len(attempts) == 1


def test_malformed_webhook_neither_raises_nor_reaches_the_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="faceit")
    assert fm.send_discord("discord.invalid/hook/secret-token", "hello") is False
    assert "not a valid URL" in caplog.text
    assert "secret-token" not in caplog.text


# --------------------------------------------------------------------------- #
# Configuration and command line
# --------------------------------------------------------------------------- #


def save_config(**config: object) -> None:
    fm.CONFIG_PATH.write_text(json.dumps(config), encoding="utf-8")


def run_cli(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["faceit_friends.py", *args])
    return fm.main()


def test_config_without_accounts_raises_a_normal_exception() -> None:
    save_config(accounts=[])
    with pytest.raises(fm.ConfigError, match="config.json has no accounts"):
        fm.load_config()
    assert issubclass(fm.ConfigError, Exception)


def test_cli_exits_cleanly_without_accounts(monkeypatch: pytest.MonkeyPatch) -> None:
    save_config(accounts=[])
    assert run_cli(monkeypatch) == 1


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, ""),
        ({"discord_webhook": None}, ""),
        ({"discord_webhook": f" {WEBHOOK} "}, WEBHOOK),
        (json.loads(fm.CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8")), ""),
    ],
)
def test_example_webhook_counts_as_not_configured(config: dict, expected: str) -> None:
    assert fm.configured_webhook(config) == expected


def test_cli_checks_reports_failures_and_reseeds(
    monkeypatch: pytest.MonkeyPatch, alerts: list[str]
) -> None:
    save_config(
        discord_webhook=WEBHOOK,
        accounts=[{"faceit": "ExamplePlayer"}, {"guid": GUID_B, "label": "second"}],
    )
    friends = {GUID_A: [ALPHA], GUID_B: [BRAVO]}
    monkeypatch.setattr(fm, "resolve_payload", lambda _nickname: {"id": GUID_A})
    monkeypatch.setattr(fm, "fetch_all_friends", lambda guid: friends[guid])

    assert run_cli(monkeypatch) == 0
    saved = json.loads(fm.CONFIG_PATH.read_text(encoding="utf-8"))
    assert saved["accounts"][0]["guid"] == GUID_A
    assert stored(GUID_A)[0] == ["friend-a"]
    assert alerts == []

    def second_account_fails(guid: str) -> list[dict]:
        if guid == GUID_B:
            raise fm.ApiError(503, "unavailable")
        return [ALPHA, BRAVO]

    monkeypatch.setattr(fm, "fetch_all_friends", second_account_fails)
    assert run_cli(monkeypatch) == 1
    assert stored(GUID_A) == (["friend-a", "friend-b"], [("added", "friend-b")])
    assert stored(GUID_B)[0] == ["friend-b"]
    assert len(alerts) == 2

    monkeypatch.setattr(fm, "fetch_all_friends", lambda _guid: [])
    assert run_cli(monkeypatch, "--reseed") == 0
    assert stored(GUID_A) == ([], [("added", "friend-b")])
    assert len(alerts) == 2


def test_cli_skips_accounts_it_cannot_resolve(
    monkeypatch: pytest.MonkeyPatch, alerts: list[str]
) -> None:
    def unknown(_nickname: str) -> dict:
        raise fm.ApiError(404, "not found")

    save_config(discord_webhook=WEBHOOK, accounts=[{"faceit": "Nobody"}])
    monkeypatch.setattr(fm, "resolve_payload", unknown)
    assert run_cli(monkeypatch) == 1
    assert "skipped" in alerts[0]
    assert not fm.DB_PATH.exists()
