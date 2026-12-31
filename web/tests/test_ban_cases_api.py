# SPDX-License-Identifier: AGPL-3.0-only
"""HTTP tests for ban cases, with temporary files and a fake FACEIT."""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.parse
from collections import Counter
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.main import app
from web.routers import ban_cases as router
from web.routers import friends

bc, fm = router.bc, router.fm

BASE_URL = "http://127.0.0.1:8000"
WEBHOOK = "https://discord.invalid/hook"


def day(offset: int) -> str:
    return (datetime.now(UTC) + timedelta(days=offset)).date().isoformat()


SINCE = day(-10)
AFTER_BAN = f"{day(-5)}T12:00:00.000Z"
BEFORE_BAN = f"{day(-900)}T12:00:00.000Z"


def guid(number: int) -> str:
    return f"{number:08d}-0000-4000-8000-000000000000"


BANNED = guid(1)
WATCHED = [guid(n) for n in range(11, 16)]
NEW = guid(50)
MUTUAL = guid(60)
OLD_FRIEND = guid(70)


class FakeFaceit:
    """Answers the three public endpoints from plain dictionaries."""

    def __init__(self) -> None:
        self.nicknames = {BANNED: "banned", NEW: "new", MUTUAL: "mutual"}
        self.nicknames |= {OLD_FRIEND: "old", **{g: f"w{g[6:8]}" for g in WATCHED}}
        self.created = {NEW: AFTER_BAN}  # everyone else is older than the ban
        self.friends: dict[str, set[str]] = {g: {BANNED} for g in WATCHED}
        self.friends[BANNED] = {*WATCHED, OLD_FRIEND}
        self.profile_friends: dict[str, list[str]] = {}
        self.unreadable: dict[str, int] = {}  # friend lists that fail
        self.no_profile: dict[str, int] = {}  # profiles that fail
        self.requests: Counter[str] = Counter()
        self.alerts: list[str] = []

    def get(self, url: str) -> dict:
        path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
        if path.endswith("/friends"):
            player = path.split("/")[-2]
            self.requests[f"friends {player}"] += 1
            if player in self.unreadable:
                raise fm.ApiError(self.unreadable[player], "refused")
            found = [
                {"id": g, "nickname": self.nicknames.get(g, g)}
                for g in sorted(self.friends.get(player, set()))
            ]
            return {"payload": {"friends": found, "has_more": False}}

        player = path.split("/")[-1]
        if "/nicknames/" in path:
            player = {n: g for g, n in self.nicknames.items()}.get(player, player)
        self.requests[f"profile {player}"] += 1
        if player in self.no_profile:
            raise fm.ApiError(self.no_profile[player], "refused")
        if player not in self.nicknames:
            raise fm.ApiError(404, "err_nf0")
        return {"payload": self.profile(player)}

    def profile(self, player: str) -> dict:
        return {
            "id": player,
            "nickname": self.nicknames[player],
            "avatar": f"https://avatars.invalid/{player}.jpg",
            "country": "fr",
            "created_at": self.created.get(player, BEFORE_BAN),
            "games": {"cs2": {"game_id": f"7656119{player[:8]}00"}},
            "friends": self.profile_friends.get(player, []),
            "registration_status": "banned" if player == BANNED else "active",
        }

    def add_friend(self, friend: str, *watched: str) -> None:
        for account in watched:
            self.friends[account].add(friend)

    def send_discord(self, _webhook: str, content: str) -> bool:
        self.alerts.append(content)
        return True

    def profile_requests(self) -> int:
        return sum(n for key, n in self.requests.items() if key.startswith("profile"))


@pytest.fixture(autouse=True)
def faceit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeFaceit:
    def no_network(*_args: object, **_kwargs: object) -> None:
        pytest.fail("a test tried to use the network")

    monkeypatch.setattr(friends, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(friends, "_scheduler_runtime", dict(friends._scheduler_runtime))
    monkeypatch.setattr(fm, "DB_PATH", tmp_path / "faceit.db")
    monkeypatch.setattr(fm, "PER_ACCOUNT_DELAY_S", 0)
    monkeypatch.setattr(bc, "LOOKUP_DELAY_S", 0)
    monkeypatch.setattr(fm.log, "handlers", [])
    monkeypatch.setattr(fm.urllib.request, "urlopen", no_network)

    fake = FakeFaceit()
    monkeypatch.setattr(fm, "_http_get_json", fake.get)
    monkeypatch.setattr(fm, "send_discord", fake.send_discord)
    return fake


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, base_url=BASE_URL)


def save_config(**config: object) -> None:
    config = {"accounts": [], "discord_webhook": WEBHOOK, **config}
    friends.CONFIG_PATH.write_text(json.dumps(config), encoding="utf-8")


def create(client: TestClient, watched: list[str] = WATCHED, since: str = SINCE) -> str:
    """Create a case and return its URL."""
    body = {"banned_guid": BANNED, "since": since, "watched_guids": watched}
    response = client.post("/api/friends/cases", json=body)
    assert response.status_code == 200, response.text
    return f"/api/friends/cases/{response.json()['id']}"


def check(client: TestClient, url: str) -> dict:
    response = client.post(f"{url}/check")
    assert response.status_code == 200, response.text
    return response.json()


def names(case: dict) -> list[str]:
    return [suspect["nickname"] for suspect in case["suspects"]]


# --------------------------------------------------------------------------- #
# Lookup
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "query", ["banned", "https://www.faceit.com/en/players/banned", BANNED.upper()]
)
def test_lookup_finds_a_player_even_when_banned(client: TestClient, query: str) -> None:
    response = client.get("/api/friends/lookup", params={"q": query})
    assert response.status_code == 200
    assert response.json() == {
        "guid": BANNED,
        "nickname": "banned",
        "avatar": f"https://avatars.invalid/{BANNED}.jpg",
        "country": "fr",
        "steamid": "76561190000000100",
        "created_at": BEFORE_BAN,
    }


def test_lookup_leaves_unknown_values_null(
    client: TestClient, faceit: FakeFaceit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        faceit, "profile", lambda player: {"id": player, "nickname": "x", "avatar": ""}
    )
    body = client.get("/api/friends/lookup", params={"q": "banned"}).json()
    assert [body[key] for key in ("avatar", "country", "steamid", "created_at")] == [
        None
    ] * 4


def test_lookup_uses_the_steam_platform_without_cs2() -> None:
    payload = {"id": BANNED, "platforms": {"steam": {"id64": "76561190000000001"}}}
    assert fm.player_profile(payload)["steamid"] == "76561190000000001"


def test_lookup_errors_are_sentences(client: TestClient, faceit: FakeFaceit) -> None:
    unknown = client.get("/api/friends/lookup", params={"q": "Nobody"})
    assert unknown.status_code == 404
    assert "capital letters matter" in unknown.json()["detail"]
    assert client.get("/api/friends/lookup", params={"q": " "}).status_code == 400

    faceit.no_profile[BANNED] = 503
    down = client.get("/api/friends/lookup", params={"q": "banned"})
    assert down.status_code == 502
    assert "did not answer" in down.json()["detail"]


def test_lookup_friends(client: TestClient, faceit: FakeFaceit) -> None:
    url = f"/api/friends/lookup/{BANNED}/friends"
    listed = client.get(url).json()["friends"]
    assert {friend["guid"] for friend in listed} == {*WATCHED, OLD_FRIEND}
    assert listed[0] == {"guid": WATCHED[0], "nickname": "w11", "avatar": None}

    faceit.unreadable[BANNED] = 404
    assert client.get(url).status_code == 404
    faceit.unreadable[BANNED] = 503
    assert client.get(url).status_code == 502
    assert client.get("/api/friends/lookup/not-an-id/friends").status_code == 422


# --------------------------------------------------------------------------- #
# Creating and editing cases
# --------------------------------------------------------------------------- #


def test_a_new_case_is_not_checked_yet(client: TestClient, faceit: FakeFaceit) -> None:
    assert client.get("/api/friends/cases").json() == []
    assert not fm.DB_PATH.exists()

    case = client.get(create(client, WATCHED[:2])).json()
    assert case == {
        "id": 1,
        "banned": {
            "guid": BANNED,
            "nickname": "banned",
            "avatar": f"https://avatars.invalid/{BANNED}.jpg",
            "steamid": "76561190000000100",
        },
        "since": SINCE,
        "last_checked": None,
        "watched": [
            {
                "guid": account,
                "nickname": nickname,
                "avatar": None,
                "friend_count": None,
                "last_checked": None,
                "error": None,
            }
            for account, nickname in zip(WATCHED[:2], ("w11", "w12"), strict=True)
        ],
        "suspects": [],
    }
    assert client.get("/api/friends/cases").json() == [
        {
            "id": 1,
            "banned": {
                "guid": BANNED,
                "nickname": "banned",
                "avatar": f"https://avatars.invalid/{BANNED}.jpg",
            },
            "since": SINCE,
            "watched_count": 2,
            "suspect_count": 0,
            "last_checked": None,
        }
    ]
    # The nicknames came with the friend list: only the banned profile is read.
    assert faceit.profile_requests() == 1


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"since": "yesterday"}, id="not a date"),
        pytest.param({"since": day(5)}, id="future"),
        pytest.param({"watched_guids": []}, id="nobody to watch"),
        pytest.param(
            {"watched_guids": [guid(n) for n in range(100, 131)]}, id="31 accounts"
        ),
        pytest.param({"watched_guids": ["../me"]}, id="not an ID"),
        pytest.param({"watched_guids": [BANNED]}, id="the banned player"),
    ],
)
def test_invalid_cases_are_refused_with_a_sentence(
    client: TestClient, change: dict
) -> None:
    url = create(client)
    before = client.get(url).json()
    body = {"banned_guid": BANNED, "since": SINCE, "watched_guids": WATCHED, **change}
    for response in (
        client.post("/api/friends/cases", json=body),
        client.patch(url, json=change),
    ):
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], str)
    assert client.get(url).json() == before
    assert len(client.get("/api/friends/cases").json()) == 1


def test_unknown_players_are_refused(client: TestClient) -> None:
    body = {"banned_guid": guid(999), "since": SINCE, "watched_guids": WATCHED}
    assert client.post("/api/friends/cases", json=body).status_code == 404
    body = {"banned_guid": BANNED, "since": SINCE, "watched_guids": [guid(999)]}
    assert client.post("/api/friends/cases", json=body).status_code == 404
    assert client.get("/api/friends/cases").json() == []


def test_case_can_be_edited_and_deleted(client: TestClient) -> None:
    url = create(client)
    changed = client.patch(
        url, json={"since": day(-3), "watched_guids": [WATCHED[1], MUTUAL, MUTUAL]}
    ).json()
    assert changed["since"] == day(-3)
    assert [w["nickname"] for w in changed["watched"]] == ["mutual", "w12"]
    assert client.patch(url, json={}).json() == changed

    assert client.delete(url).status_code == 204
    for response in (
        client.get(url),
        client.patch(url, json={}),
        client.delete(url),
        client.post(f"{url}/check"),
        client.put(f"{url}/suspects/{NEW}", json={"dismissed": True}),
    ):
        assert response.status_code == 404


# --------------------------------------------------------------------------- #
# Suspects
# --------------------------------------------------------------------------- #


def test_account_added_by_three_of_five_after_the_case_started(
    client: TestClient, faceit: FakeFaceit
) -> None:
    save_config()
    url = create(client)
    first = check(client, url)
    assert first["suspects"] == []
    assert first["last_checked"]
    assert [w["friend_count"] for w in first["watched"]] == [1] * 5
    assert faceit.alerts == []

    faceit.add_friend(NEW, *WATCHED[:3])
    case = check(client, url)
    assert names(case) == ["new"]
    suspect = case["suspects"][0]
    assert suspect["guid"] == NEW
    assert suspect["steamid"] == "76561190000005000"
    assert suspect["account_created_at"] == AFTER_BAN
    assert suspect["created_after_ban"] is True
    assert suspect["added_by_count"] == 3
    assert [link["guid"] for link in suspect["added_by"]] == WATCHED[:3]
    assert not any(link["was_there_at_first_check"] for link in suspect["added_by"])
    assert client.get("/api/friends/cases").json()[0]["suspect_count"] == 1
    assert faceit.alerts == [
        "🔎 Possible new account of **banned**: `new` is now a friend of 3 of the 5 "
        "people you watch, and was created after the ban."
    ]


def test_account_added_before_the_first_check_is_found(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.add_friend(NEW, *WATCHED[:2])
    # Four of them also share a friend who has nothing to do with the ban.
    faceit.add_friend(MUTUAL, *WATCHED[:4])
    case = check(client, create(client))

    assert names(case) == ["new", "mutual"]
    new, mutual = case["suspects"]
    assert new["created_after_ban"] is True
    assert mutual["created_after_ban"] is False
    assert all(
        link["was_there_at_first_check"]
        for suspect in (new, mutual)
        for link in suspect["added_by"]
    )


def test_one_friend_is_enough_only_for_an_account_created_after_the_ban(
    client: TestClient, faceit: FakeFaceit
) -> None:
    url = create(client)
    check(client, url)
    faceit.add_friend(NEW, WATCHED[0])
    faceit.add_friend(MUTUAL, WATCHED[0])
    assert names(check(client, url)) == ["new"]


def test_suspects_are_ranked_by_count_then_creation_then_date(
    client: TestClient, faceit: FakeFaceit, monkeypatch: pytest.MonkeyPatch
) -> None:
    by_three, created_after, recent, older = (guid(n) for n in range(80, 84))
    faceit.nicknames |= {
        by_three: "by_three",
        created_after: "created_after",
        recent: "recent",
        older: "older",
    }
    faceit.created[created_after] = AFTER_BAN
    url = create(client)
    monkeypatch.setattr(fm, "_now_iso", lambda: f"{day(-3)}T10:00:00+00:00")
    check(client, url)
    monkeypatch.setattr(fm, "_now_iso", lambda: f"{day(-2)}T10:00:00+00:00")
    faceit.add_friend(by_three, *WATCHED[:3])
    faceit.add_friend(created_after, *WATCHED[:2])
    faceit.add_friend(older, *WATCHED[:2])
    check(client, url)
    monkeypatch.setattr(fm, "_now_iso", lambda: f"{day(-1)}T10:00:00+00:00")
    faceit.add_friend(recent, *WATCHED[:2])
    assert names(check(client, url)) == ["by_three", "created_after", "recent", "older"]


def test_old_friends_and_watched_people_are_not_suspects(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.add_friend(OLD_FRIEND, *WATCHED[:4])
    faceit.add_friend(WATCHED[0], *WATCHED[1:])
    url = create(client)
    assert check(client, url)["suspects"] == []
    faceit.add_friend(OLD_FRIEND, WATCHED[4])
    assert check(client, url)["suspects"] == []


def test_friendship_older_than_the_ban_does_not_count(
    client: TestClient, faceit: FakeFaceit, monkeypatch: pytest.MonkeyPatch
) -> None:
    faceit.add_friend(MUTUAL, *WATCHED[:3])
    url = create(client, since=day(-30))
    monkeypatch.setattr(fm, "_now_iso", lambda: f"{day(-20)}T10:00:00+00:00")
    assert names(check(client, url)) == ["mutual"]
    # We saw these friendships 20 days ago: a ban 10 days ago cannot explain them.
    assert client.patch(url, json={"since": SINCE}).json()["suspects"] == []


def test_unreadable_friends_of_the_banned_player(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.unreadable[BANNED] = 404
    faceit.add_friend(OLD_FRIEND, *WATCHED)
    faceit.add_friend(NEW, *WATCHED[:2])
    url = create(client)
    # Nobody can tell that "old" is an old friend, but it is not new either.
    assert names(check(client, url)) == ["new"]

    faceit.add_friend(MUTUAL, *WATCHED[:2])
    assert names(check(client, url)) == ["new", "mutual"]


def test_the_profile_replaces_an_unreadable_friend_list(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.unreadable[BANNED] = 503
    faceit.profile_friends[BANNED] = [OLD_FRIEND]
    faceit.add_friend(OLD_FRIEND, *WATCHED)
    faceit.add_friend(MUTUAL, *WATCHED[:2])
    assert names(check(client, create(client))) == ["mutual"]


def test_one_failing_account_keeps_its_snapshot(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.add_friend(NEW, *WATCHED[:2])
    url = create(client)
    first = check(client, url)

    faceit.unreadable[WATCHED[0]] = 503
    faceit.add_friend(NEW, WATCHED[2])
    case = check(client, url)
    failed, *others = case["watched"]
    assert "complete friend list" in failed["error"]
    assert failed["friend_count"] == 2
    assert failed["last_checked"] == first["watched"][0]["last_checked"]
    assert [w["error"] for w in others] == [None] * 4
    assert case["suspects"][0]["added_by_count"] == 3

    faceit.unreadable.clear()
    assert check(client, url)["watched"][0]["error"] is None


def test_a_check_where_everything_fails_is_not_a_check(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.unreadable = dict.fromkeys(WATCHED, 0)
    case = check(client, create(client))
    assert case["last_checked"] is None
    assert all("could not be reached" in w["error"] for w in case["watched"])
    assert [w["friend_count"] for w in case["watched"]] == [None] * 5


def test_dismissed_suspect_stays_listed_but_silent(
    client: TestClient, faceit: FakeFaceit
) -> None:
    save_config()
    faceit.add_friend(NEW, *WATCHED[:2])
    url = create(client)
    check(client, url)
    assert len(faceit.alerts) == 1

    suspect_url = f"{url}/suspects/{NEW}"
    case = client.put(suspect_url, json={"dismissed": True}).json()
    assert case["suspects"][0]["dismissed"] is True
    assert client.get("/api/friends/cases").json()[0]["suspect_count"] == 0

    faceit.add_friend(NEW, WATCHED[2])
    case = check(client, url)
    assert case["suspects"][0]["dismissed"] is True
    assert case["suspects"][0]["added_by_count"] == 3
    assert len(faceit.alerts) == 1

    case = client.put(suspect_url, json={"dismissed": False}).json()
    assert case["suspects"][0]["dismissed"] is False
    other = client.put(f"{url}/suspects/{MUTUAL}", json={"dismissed": True})
    assert other.status_code == 404


# --------------------------------------------------------------------------- #
# Profile lookups
# --------------------------------------------------------------------------- #


def test_lookups_are_capped_and_cached(
    client: TestClient, faceit: FakeFaceit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bc, "MAX_LOOKUPS_PER_CHECK", 2)
    for number in range(80, 83):
        faceit.nicknames[guid(number)] = f"shared{number}"
        faceit.add_friend(guid(number), *WATCHED[:2])
    faceit.add_friend(guid(90), WATCHED[0])  # one person only: not worth a request
    url = create(client)
    faceit.requests.clear()

    case = check(client, url)
    assert faceit.profile_requests() == 2
    unknown = [s for s in case["suspects"] if s["account_created_at"] is None]
    assert len(unknown) == 1
    assert unknown[0]["created_after_ban"] is None
    assert unknown[0]["steamid"] is None

    for _ in range(4):
        case = check(client, url)
    assert all(s["created_after_ban"] is False for s in case["suspects"])
    assert max(faceit.requests[f"profile {guid(n)}"] for n in range(80, 83)) == 1
    assert faceit.requests[f"profile {guid(90)}"] == 0
    assert all(w["avatar"] for w in case["watched"])


def test_lookups_stop_when_faceit_is_down_and_resume_later(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.add_friend(NEW, *WATCHED[:2])
    url = create(client)
    faceit.requests.clear()
    faceit.no_profile = {NEW: 503}
    case = check(client, url)
    assert case["suspects"][0]["created_after_ban"] is None
    assert faceit.profile_requests() == 1

    faceit.no_profile.clear()
    assert check(client, url)["suspects"][0]["created_after_ban"] is True


def test_a_deleted_account_is_not_asked_again_every_time(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.add_friend(NEW, *WATCHED[:2])
    faceit.no_profile = {NEW: 404}
    url = create(client)
    check(client, url)
    case = check(client, url)
    assert faceit.requests[f"profile {NEW}"] == 1
    assert case["suspects"][0]["nickname"] == "new"
    assert case["suspects"][0]["account_created_at"] is None


# --------------------------------------------------------------------------- #
# Alerts and automatic checks
# --------------------------------------------------------------------------- #


def test_alert_only_when_a_suspect_is_new_or_stronger(
    client: TestClient, faceit: FakeFaceit
) -> None:
    save_config(discord_ping="<@1>")
    faceit.add_friend(NEW, *WATCHED[:2])
    faceit.add_friend(MUTUAL, *WATCHED[:3])
    url = create(client)
    check(client, url)
    check(client, url)
    assert faceit.alerts == [
        "<@1> 🔎 2 possible new accounts of **banned**: the most likely, `new`, is now "
        "a friend of 2 of the 5 people you watch, and was created after the ban."
    ]

    # Losing a friend and getting them back is not stronger evidence.
    faceit.friends[WATCHED[0]].discard(NEW)
    check(client, url)
    faceit.add_friend(NEW, WATCHED[0])
    check(client, url)
    assert len(faceit.alerts) == 1

    faceit.add_friend(NEW, WATCHED[4])
    check(client, url)
    assert "`new` is now a friend of 3 of the 5" in faceit.alerts[1]


def test_full_check_covers_config_and_cases_once(
    client: TestClient, faceit: FakeFaceit
) -> None:
    configured = guid(90)
    faceit.friends[configured] = set()
    save_config(
        accounts=[
            {"guid": configured, "label": "mine"},
            {"guid": WATCHED[0], "label": "both"},
        ]
    )
    create(client, WATCHED[:3])
    create(client, WATCHED[1:4])
    faceit.requests.clear()
    assert client.get("/api/friends/status").json()["scheduler"]["accounts"] == 5

    results = client.post("/api/friends/check").json()["results"]
    assert [r["label"] for r in results] == ["mine", "both", "w12", "w13", "w14"]
    assert all(r["ok"] for r in results)
    lists = [n for key, n in faceit.requests.items() if key.startswith("friends")]
    assert lists == [1] * 5
    assert all(c["last_checked"] for c in client.get("/api/friends/cases").json())

    # Both cases hear about the suspect. Only the configured account also gets
    # the usual alert for each friend change.
    faceit.add_friend(NEW, *WATCHED[:3])
    client.post("/api/friends/check")
    assert [alert.split()[0] for alert in faceit.alerts] == ["🆕", "🔎", "🔎"]
    assert "**both** added 1 friend(s)" in faceit.alerts[0]


def test_case_check_still_sends_the_alert_of_a_configured_account(
    client: TestClient, faceit: FakeFaceit
) -> None:
    save_config(accounts=[{"guid": WATCHED[0], "label": "both"}])
    url = create(client)
    check(client, url)
    faceit.add_friend(MUTUAL, WATCHED[0], WATCHED[1])
    check(client, url)
    assert [alert.split()[0] for alert in faceit.alerts] == ["🆕", "🔎"]


def test_the_database_is_never_locked_during_network_calls(
    client: TestClient, faceit: FakeFaceit, monkeypatch: pytest.MonkeyPatch
) -> None:
    def assert_writable() -> None:
        other = sqlite3.connect(fm.DB_PATH, timeout=0)
        other.execute("BEGIN IMMEDIATE")
        other.rollback()
        other.close()

    def get(url: str) -> dict:
        assert_writable()
        return faceit.get(url)

    def send(webhook: str, content: str) -> bool:
        assert_writable()
        return faceit.send_discord(webhook, content)

    save_config()
    monkeypatch.setattr(fm, "_http_get_json", get)
    monkeypatch.setattr(fm, "send_discord", send)
    faceit.add_friend(NEW, *WATCHED[:2])
    faceit.unreadable[WATCHED[4]] = 503
    assert names(check(client, create(client, [*WATCHED, MUTUAL]))) == ["new"]
    assert len(faceit.alerts) == 1


def test_only_one_check_runs_at_a_time(client: TestClient) -> None:
    url = create(client)
    with friends._check_lock:
        response = client.post(f"{url}/check")
    assert response.status_code == 409
    assert "already running" in response.json()["detail"]
    assert check(client, url)["last_checked"]


def test_automatic_checks_work_with_cases_only(
    client: TestClient, faceit: FakeFaceit
) -> None:
    settings = {"enabled": True, "interval_minutes": 60}
    assert client.put("/api/friends/scheduler", json=settings).status_code == 400
    create(client, WATCHED[:2])
    assert client.put("/api/friends/scheduler", json=settings).status_code == 200
    config = json.loads(friends.CONFIG_PATH.read_text(encoding="utf-8"))
    assert config["accounts"] == []  # not the example's account

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        friends.start_scheduler()
        yield
        await friends.stop_scheduler()

    with TestClient(FastAPI(lifespan=lifespan), base_url=BASE_URL):
        deadline = time.monotonic() + 5
        while not friends._scheduler_runtime["next_run"]:
            assert time.monotonic() < deadline, "the scheduler did not run"
            time.sleep(0.01)
    assert friends._scheduler_runtime["last_result"]["ok"] == 2
    assert client.get("/api/friends/cases").json()[0]["last_checked"]


def test_overlap_shows_the_nicknames_of_watched_accounts(client: TestClient) -> None:
    check(client, create(client, WATCHED[:2]))
    accounts = client.get("/api/friends/overlap").json()["accounts"]
    assert {account["label"] for account in accounts} == {"w11", "w12"}


# --------------------------------------------------------------------------- #
# Existing databases
# --------------------------------------------------------------------------- #


def test_old_database_is_kept_and_used(client: TestClient, faceit: FakeFaceit) -> None:
    """A database of the previous version, with one account already followed."""
    watched_since = f"{day(-60)}T10:00:00+00:00"
    added_after_ban = f"{day(-4)}T10:00:00+00:00"
    old = sqlite3.connect(fm.DB_PATH)
    old.executescript(
        """
        CREATE TABLE snapshot (account_id TEXT NOT NULL, friend_id TEXT NOT NULL,
            nickname TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
            PRIMARY KEY (account_id, friend_id));
        CREATE TABLE event (ts TEXT NOT NULL, account_id TEXT NOT NULL,
            account_lbl TEXT, kind TEXT NOT NULL, friend_id TEXT, nickname TEXT);
        CREATE TABLE account_state (account_id TEXT PRIMARY KEY,
            seeded_at TEXT NOT NULL);
        PRAGMA user_version = 1;
        """
    )
    snapshot = [
        (WATCHED[0], MUTUAL, "mutual", watched_since, added_after_ban),
        (WATCHED[0], NEW, "new", added_after_ban, added_after_ban),
    ]
    event = (added_after_ban, WATCHED[0], "label", "added", NEW, "new")
    old.executemany("INSERT INTO snapshot VALUES (?, ?, ?, ?, ?)", snapshot)
    old.execute("INSERT INTO event VALUES (?, ?, ?, ?, ?, ?)", event)
    old.execute("INSERT INTO account_state VALUES (?, ?)", (WATCHED[0], watched_since))
    old.commit()
    old.close()

    url = create(client, WATCHED[:3])
    conn = sqlite3.connect(fm.DB_PATH)
    assert conn.execute("SELECT * FROM snapshot ORDER BY nickname").fetchall() == (
        snapshot
    )
    assert conn.execute("SELECT * FROM event").fetchall() == [event]
    conn.close()

    faceit.friends[WATCHED[0]] = {MUTUAL, NEW}
    faceit.add_friend(NEW, WATCHED[1])
    faceit.add_friend(MUTUAL, WATCHED[1])
    case = check(client, url)
    # "mutual" was already a friend of the first account 60 days ago, long
    # before the ban, so only one friendship is left: not enough.
    assert names(case) == ["new"]
    assert [
        (link["guid"], link["was_there_at_first_check"])
        for link in case["suspects"][0]["added_by"]
    ] == [(WATCHED[0], False), (WATCHED[1], True)]
    assert case["suspects"][0]["added_by"][0]["seen_at"] == added_after_ban
