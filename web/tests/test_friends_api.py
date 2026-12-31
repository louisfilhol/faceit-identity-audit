# SPDX-License-Identifier: AGPL-3.0-only
"""HTTP tests for /api/friends/* with temporary files and a fake FACEIT."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.main import app
from web.routers import friends as router

fm = router.fm

GUID_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
GUID_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
GUID_C = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
ALPHA = {"id": "friend-a", "nickname": "Alpha"}
BRAVO = {"id": "friend-b", "nickname": "Bravo"}
WEBHOOK = "https://discord.invalid/hook"
BASE_URL = "http://127.0.0.1:8000"


class FakeFaceit:
    """Stands in for every outgoing call of the friends monitor."""

    def __init__(self) -> None:
        self.friends: dict[str, list[dict] | Exception] = {}
        self.players: dict[str, dict] = {}
        self.alerts: list[str] = []

    def fetch_all_friends(self, guid: str) -> list[dict]:
        answer = self.friends[guid]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def resolve_payload(self, nickname: str) -> dict:
        if nickname not in self.players:
            raise fm.ApiError(404, f"FACEIT user '{nickname}' not found")
        return self.players[nickname]

    def send_discord(
        self, webhook: str, content: str, username: str | None = None
    ) -> bool:
        self.alerts.append(content)
        return True


@pytest.fixture(autouse=True)
def faceit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeFaceit:
    """Redirect files to tmp_path and replace the network."""

    def no_network(*_args: object, **_kwargs: object) -> None:
        pytest.fail("a test tried to use the network")

    monkeypatch.setattr(router, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(fm, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(fm, "DB_PATH", tmp_path / "faceit.db")
    monkeypatch.setattr(fm, "PER_ACCOUNT_DELAY_S", 0)
    monkeypatch.setattr(fm.log, "handlers", [])
    monkeypatch.setattr(fm.urllib.request, "urlopen", no_network)
    monkeypatch.setattr(router, "_scheduler_runtime", dict(router._scheduler_runtime))

    fake = FakeFaceit()
    monkeypatch.setattr(fm, "fetch_all_friends", fake.fetch_all_friends)
    monkeypatch.setattr(fm, "resolve_payload", fake.resolve_payload)
    monkeypatch.setattr(fm, "send_discord", fake.send_discord)
    return fake


@pytest.fixture
def client() -> TestClient:
    # Not used as a context manager, so the background scheduler stays off.
    return TestClient(app, base_url=BASE_URL)


def save_config(**config: object) -> None:
    router.CONFIG_PATH.write_text(json.dumps(config), encoding="utf-8")


def saved_config() -> dict:
    return json.loads(router.CONFIG_PATH.read_text(encoding="utf-8"))


def watch(*guids: str, **config: object) -> None:
    accounts = [{"guid": guid, "label": f"player-{guid[0]}"} for guid in guids]
    save_config(accounts=accounts, **config)


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #


def test_config_falls_back_to_the_example(client: TestClient) -> None:
    body = client.get("/api/friends/config").json()
    assert body["_used_file"] == "config.example.json"
    assert body["scheduler"] == {"enabled": False, "interval_minutes": 5}
    assert client.get("/api/health").json()["friends_configured"] is False


def test_saved_config_is_resolved_and_read_back(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.players["exampleplayer"] = {"id": GUID_A, "nickname": "ExamplePlayer"}
    response = client.put(
        "/api/friends/config",
        json={
            "discord_webhook": WEBHOOK,
            "accounts": [
                {"faceit": "https://www.faceit.com/en/players/exampleplayer"},
                {"guid": GUID_B.upper(), "label": "second", "note": "kept"},
                {"guid": "", "faceit": "", "label": ""},
                None,
            ],
        },
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True, "used_file": "config.json", "accounts": 2}

    body = client.get("/api/friends/config").json()
    assert body["_used_file"] == "config.json"
    assert body["discord_webhook"] == WEBHOOK
    assert body["discord_ping"] == ""
    assert body["accounts"] == [
        {"faceit": "ExamplePlayer", "guid": GUID_A, "label": "ExamplePlayer"},
        {"guid": GUID_B, "label": "second", "note": "kept"},
    ]


def test_saving_accounts_keeps_the_scheduler_settings(client: TestClient) -> None:
    watch(GUID_A, scheduler={"enabled": True, "interval_minutes": 30})
    response = client.put("/api/friends/config", json={"accounts": [{"guid": GUID_B}]})
    assert response.status_code == 200
    assert saved_config()["scheduler"] == {"enabled": True, "interval_minutes": 30}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"accounts": [1]}, id="account is a number"),
        pytest.param({"accounts": ["ExamplePlayer"]}, id="account is a string"),
        pytest.param({"accounts": [{"faceit": 5}]}, id="nickname is a number"),
        pytest.param({"accounts": [{"guid": GUID_A, "label": 5}]}, id="numeric label"),
        pytest.param({"accounts": None}, id="null accounts"),
        pytest.param({"accounts": {}}, id="accounts is an object"),
        pytest.param({"accounts": [], "discord_ping": 5}, id="numeric ping"),
        pytest.param({"accounts": [], "discord_webhook": None}, id="null webhook"),
        pytest.param({}, id="no accounts"),
        pytest.param([], id="not an object"),
    ],
)
def test_invalid_config_is_a_validation_error(client: TestClient, body: object) -> None:
    watch(GUID_A)
    before = saved_config()
    assert client.put("/api/friends/config", json=body).status_code == 422
    assert saved_config() == before


@pytest.mark.parametrize(
    "scheduler",
    [
        {"interval_minutes": "soon"},
        {"interval_minutes": 0},
        {"interval_minutes": 1441},
        {"enabled": "yes"},
    ],
)
def test_invalid_scheduler_in_config_is_rejected(
    client: TestClient, scheduler: dict
) -> None:
    body = {"accounts": [], "scheduler": scheduler}
    assert client.put("/api/friends/config", json=body).status_code == 400
    assert not router.CONFIG_PATH.exists()


def test_unknown_player_fails_the_whole_save(client: TestClient) -> None:
    response = client.put(
        "/api/friends/config",
        json={"accounts": [{"guid": GUID_A}, {"faceit": "Nobody"}]},
    )
    assert response.status_code == 400
    assert "account #2 (Nobody)" in response.json()["detail"]
    assert not router.CONFIG_PATH.exists()


# --------------------------------------------------------------------------- #
# Scheduler
# --------------------------------------------------------------------------- #


def test_scheduler_needs_a_saved_config(client: TestClient) -> None:
    response = client.put("/api/friends/scheduler", json={"enabled": True})
    assert response.status_code == 400
    assert not router.CONFIG_PATH.exists()


def test_scheduler_settings_are_saved(client: TestClient) -> None:
    watch(GUID_A, discord_webhook=WEBHOOK)
    response = client.put(
        "/api/friends/scheduler", json={"enabled": True, "interval_minutes": 15}
    )
    assert response.status_code == 200
    assert response.json()["scheduler"]["interval_minutes"] == 15
    assert saved_config()["scheduler"] == {"enabled": True, "interval_minutes": 15}
    assert saved_config()["discord_webhook"] == WEBHOOK


@pytest.mark.parametrize("interval", [0, 1441, "soon"])
def test_scheduler_interval_is_validated(client: TestClient, interval: object) -> None:
    watch(GUID_A)
    body = {"enabled": True, "interval_minutes": interval}
    assert client.put("/api/friends/scheduler", json=body).status_code == 422


@pytest.fixture
def scheduled_client() -> Iterator[TestClient]:
    """Run the real scheduler, without the voice cleanup of the full app."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        router.start_scheduler()
        yield
        await router.stop_scheduler()

    small_app = FastAPI(lifespan=lifespan)
    small_app.include_router(router.router, prefix="/api/friends")
    with TestClient(small_app, base_url=BASE_URL) as running:
        yield running


def wait_for_scheduler(client: TestClient, field: str, *, is_set: bool) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        scheduler = client.get("/api/friends/status").json()["scheduler"]
        if (scheduler[field] is not None) == is_set:
            return scheduler
        time.sleep(0.01)
    pytest.fail(f"scheduler field {field!r} did not change in time")


def test_scheduler_runs_a_check_and_can_be_paused(
    faceit: FakeFaceit, scheduled_client: TestClient
) -> None:
    # SQLite can answer "database is locked" while the file is being created and
    # the status is polled at the same time. This test is not about that.
    fm.db_connect().close()
    faceit.friends = {GUID_A: [ALPHA], GUID_B: fm.ApiError(503, "unavailable")}
    accounts = [{"guid": GUID_A}, {"guid": GUID_B}]
    body = {"accounts": accounts, "scheduler": {"enabled": True}}
    assert scheduled_client.put("/api/friends/config", json=body).status_code == 200

    scheduler = wait_for_scheduler(scheduled_client, "next_run", is_set=True)
    assert scheduler["active"] is True
    assert scheduler["last_error"] is None
    assert scheduler["last_result"] == {
        "accounts": 2,
        "ok": 1,
        "failed": 1,
        "added": 0,
        "removed": 0,
    }

    scheduled_client.put("/api/friends/scheduler", json={"enabled": False})
    wait_for_scheduler(scheduled_client, "next_run", is_set=False)


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #


def test_check_seeds_then_reports_changes(
    client: TestClient, faceit: FakeFaceit
) -> None:
    watch(GUID_A, discord_webhook=WEBHOOK, discord_ping="<@1>")
    faceit.friends = {GUID_A: [ALPHA]}
    seeded = client.post("/api/friends/check")
    assert seeded.status_code == 200
    assert seeded.json() == {
        "results": [{"label": "player-a", "ok": True, "added": 0, "removed": 0}]
    }
    assert faceit.alerts == []

    faceit.friends = {GUID_A: [BRAVO]}
    changed = client.post("/api/friends/check").json()["results"][0]
    assert (changed["added"], changed["removed"]) == (1, 1)
    assert [alert.split()[0] for alert in faceit.alerts] == ["<@1>", "<@1>"]


def test_check_can_announce_the_seed(client: TestClient, faceit: FakeFaceit) -> None:
    watch(GUID_A, discord_webhook=WEBHOOK)
    faceit.friends = {GUID_A: [ALPHA]}
    client.post("/api/friends/check?force_alerts=true")
    assert "seeded with 1 friend(s)" in faceit.alerts[0]


def test_one_failing_account_does_not_stop_the_others(
    client: TestClient, faceit: FakeFaceit
) -> None:
    accounts = [{"guid": GUID_A}, {"faceit": "Nobody"}, {"guid": GUID_B}]
    save_config(accounts=accounts)
    faceit.friends = {GUID_A: fm.ApiError(503, "unavailable"), GUID_B: [ALPHA]}
    response = client.post("/api/friends/check")
    assert response.status_code == 200
    results = response.json()["results"]
    assert [result["ok"] for result in results] == [False, False, True]
    assert "HTTP 503" in results[0]["error"]
    assert "not found" in results[1]["error"]


def test_check_without_any_config_is_a_clear_client_error(client: TestClient) -> None:
    response = client.post("/api/friends/check")
    assert response.status_code == 400
    assert "no accounts" in response.json()["detail"]
    assert not fm.DB_PATH.exists()


def test_check_with_an_empty_account_list_is_a_clear_client_error(
    client: TestClient,
) -> None:
    save_config(accounts=[])
    assert client.post("/api/friends/check").status_code == 400


def test_only_one_check_runs_at_a_time(client: TestClient) -> None:
    watch(GUID_A)
    with router._check_lock:
        assert client.post("/api/friends/check").status_code == 409


# --------------------------------------------------------------------------- #
# Status, events and snapshots
# --------------------------------------------------------------------------- #


def test_status_without_config_does_not_claim_a_webhook(client: TestClient) -> None:
    body = client.get("/api/friends/status").json()
    assert body["used_file"] == "config.example.json"
    assert body["has_webhook"] is False
    assert body["db_exists"] is False
    assert body["scheduler"]["configured"] is False
    assert not fm.DB_PATH.exists()


def test_status_ignores_the_placeholder_copied_by_setup(client: TestClient) -> None:
    # setup.sh copies config.example.json to config.json.
    router.CONFIG_PATH.write_text(fm.CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8"))
    body = client.get("/api/friends/status").json()
    assert body["used_file"] == "config.json"
    assert body["has_webhook"] is False


def test_status_counts_saved_data(client: TestClient, faceit: FakeFaceit) -> None:
    watch(GUID_A, GUID_B, discord_webhook=WEBHOOK)
    faceit.friends = {GUID_A: [], GUID_B: []}
    client.post("/api/friends/check")
    faceit.friends = {GUID_A: [ALPHA], GUID_B: []}
    client.post("/api/friends/check")

    body = client.get("/api/friends/status").json()
    assert body["has_webhook"] is True
    assert body["accounts"] == 2
    assert body["event_count"] == 1
    assert body["snapshot_accounts"] == 2


def test_history_is_empty_before_the_first_check(client: TestClient) -> None:
    assert client.get("/api/friends/events").json() == {"events": []}
    assert client.get("/api/friends/snapshots").json() == {"snapshots": []}
    assert client.get("/api/friends/overlap").json() == {"accounts": [], "pairs": []}
    assert not fm.DB_PATH.exists()


def test_events_and_snapshots_can_be_filtered(
    client: TestClient, faceit: FakeFaceit
) -> None:
    watch(GUID_A, GUID_B)
    faceit.friends = {GUID_A: [], GUID_B: []}
    client.post("/api/friends/check")
    faceit.friends = {GUID_A: [ALPHA, BRAVO], GUID_B: [ALPHA]}
    client.post("/api/friends/check")

    assert len(client.get("/api/friends/events").json()["events"]) == 3
    assert len(client.get("/api/friends/events?limit=1").json()["events"]) == 1
    filtered = client.get("/api/friends/events?account_lbl=player-b").json()["events"]
    assert [(e["kind"], e["friend_id"], e["nickname"]) for e in filtered] == [
        ("added", "friend-a", "Alpha")
    ]
    assert client.get("/api/friends/events?limit=many").status_code == 422

    assert len(client.get("/api/friends/snapshots").json()["snapshots"]) == 3
    one = client.get(f"/api/friends/snapshots?account_id={GUID_A}").json()["snapshots"]
    assert [row["nickname"] for row in one] == ["Alpha", "Bravo"]


# --------------------------------------------------------------------------- #
# Overlap
# --------------------------------------------------------------------------- #


def test_overlap_summary_and_detail(client: TestClient, faceit: FakeFaceit) -> None:
    watch(GUID_A, GUID_B)
    faceit.friends = {GUID_A: [ALPHA, BRAVO], GUID_B: [ALPHA]}
    client.post("/api/friends/check")

    summary = client.get("/api/friends/overlap").json()
    assert [account["label"] for account in summary["accounts"]] == [
        "player-a",
        "player-b",
    ]
    assert summary["pairs"][0]["common"] == 1
    assert summary["pairs"][0]["jaccard"] == 0.5

    detail = client.get(f"/api/friends/overlap/{GUID_A}/{GUID_B}").json()
    assert detail["a"]["label"] == "player-a"
    assert detail["common_count"] == 1
    assert detail["common_friends"][0]["nickname"] == "Alpha"
    assert detail["timeline"][-1]["overlap"] == 1


def test_overlap_detail_errors(client: TestClient, faceit: FakeFaceit) -> None:
    url = f"/api/friends/overlap/{GUID_A}"
    assert client.get(f"{url}/{GUID_A}").status_code == 400
    assert client.get(f"{url}/{GUID_B}").status_code == 404

    watch(GUID_A)
    faceit.friends = {GUID_A: []}
    client.post("/api/friends/check")
    response = client.get(f"{url}/{GUID_C}")
    assert response.status_code == 404
    assert GUID_C in response.json()["detail"]


# --------------------------------------------------------------------------- #
# Player lookup
# --------------------------------------------------------------------------- #


def test_resolve_accepts_nickname_url_and_guid(
    client: TestClient, faceit: FakeFaceit
) -> None:
    faceit.players["Example"] = {"id": GUID_A, "nickname": "Example", "country": "fr"}
    for query in ("Example", "https://www.faceit.com/en/players/Example"):
        body = client.get("/api/friends/resolve", params={"q": query}).json()
        assert (body["guid"], body["country"], body["resolved"]) == (GUID_A, "fr", True)

    body = client.get("/api/friends/resolve", params={"q": GUID_B}).json()
    assert (body["guid"], body["resolved"]) == (GUID_B, False)


@pytest.mark.parametrize(("upstream", "expected"), [(404, 404), (400, 400), (503, 502)])
def test_resolve_translates_faceit_errors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, upstream: int, expected: int
) -> None:
    def fail(_nickname: str) -> dict:
        raise fm.ApiError(upstream, "no")

    monkeypatch.setattr(fm, "resolve_payload", fail)
    response = client.get("/api/friends/resolve", params={"q": "Example"})
    assert response.status_code == expected


def test_resolve_needs_a_query(client: TestClient) -> None:
    assert client.get("/api/friends/resolve").status_code == 422
    assert client.get("/api/friends/resolve", params={"q": " "}).status_code == 400
