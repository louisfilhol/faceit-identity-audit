# SPDX-License-Identifier: AGPL-3.0-only
"""The localhost server must refuse requests forged by hostile web pages."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.main import app
from web.security import LocalRequestsOnlyMiddleware, parse_extra_hosts


def make_client(extra_hosts: str = "") -> TestClient:
    """Return a client for a tiny app behind the same middleware."""
    small_app = FastAPI()
    small_app.add_middleware(
        LocalRequestsOnlyMiddleware, extra_hosts=parse_extra_hosts(extra_hosts)
    )

    @small_app.api_route("/thing", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def thing() -> dict:
        return {"ok": True}

    return TestClient(small_app, base_url="http://127.0.0.1:8000")


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "127.0.0.1:8000",
        "localhost",
        "localhost:5173",
        "LOCALHOST:8000",
        "[::1]",
        "[::1]:8000",
    ],
)
def test_local_hosts_are_accepted(host: str) -> None:
    assert make_client().get("/thing", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "evil.example:8000",
        "localhost.evil.example",
        "127.0.0.1.evil.example",
        "evil.example@localhost",
        "localhost@evil.example",
        "localhost/evil.example",
        "localhost:port",
        "[::1",
        "0.0.0.0:8000",
        "192.168.1.10:8000",
        "",
    ],
)
def test_other_hosts_are_rejected(host: str) -> None:
    response = make_client().get("/thing", headers={"Host": host})
    assert response.status_code == 400
    assert "Host not allowed" in response.json()["detail"]


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="curl sends neither header"),
        pytest.param({"Origin": "http://127.0.0.1:8000"}, id="served dashboard"),
        pytest.param(
            {"Host": "localhost:5173", "Origin": "http://localhost:5173"},
            id="vite dev server keeps the browser Host",
        ),
        pytest.param({"Host": "[::1]:8000", "Origin": "http://[::1]:8000"}, id="ipv6"),
        pytest.param({"Sec-Fetch-Site": "same-origin"}, id="same origin, no Origin"),
        pytest.param({"Sec-Fetch-Site": "none"}, id="started by the user"),
    ],
)
def test_trusted_writes_are_accepted(headers: dict[str, str]) -> None:
    assert make_client().post("/thing", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({"Origin": "http://evil.example"}, id="foreign site"),
        pytest.param({"Origin": "null"}, id="sandboxed page"),
        pytest.param({"Origin": ""}, id="empty origin"),
        pytest.param({"Origin": "http://["}, id="malformed origin"),
        pytest.param({"Origin": "http://127.0.0.1:3000"}, id="other local app"),
        pytest.param({"Origin": "http://localhost:8000"}, id="other local name"),
        pytest.param(
            {"Origin": "http://evil.example", "Sec-Fetch-Site": "same-origin"},
            id="Origin wins over Sec-Fetch-Site",
        ),
        pytest.param({"Sec-Fetch-Site": "cross-site"}, id="cross-site, no Origin"),
        pytest.param({"Sec-Fetch-Site": "same-site"}, id="same-site, no Origin"),
    ],
)
def test_foreign_writes_are_rejected(headers: dict[str, str]) -> None:
    response = make_client().post("/thing", headers=headers)
    assert response.status_code == 403
    assert response.json() == {"detail": "Cross-origin request refused."}


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_every_writing_method_is_checked(method: str) -> None:
    client = make_client()
    foreign = {"Origin": "http://evil.example"}
    assert client.request(method, "/thing", headers=foreign).status_code == 403
    assert client.request(method, "/thing").status_code == 200


def test_foreign_reads_are_left_to_the_browser() -> None:
    # Without CORS headers the browser already hides the answer from the page.
    response = make_client().get("/thing", headers={"Origin": "http://evil.example"})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_extra_hosts_are_an_explicit_opt_in() -> None:
    client = make_client(" MyBox.lan , [fd00::1],")
    for host in ("mybox.lan:8000", "[fd00::1]:8000", "localhost:8000"):
        assert client.get("/thing", headers={"Host": host}).status_code == 200
    assert client.get("/thing", headers={"Host": "evil.example"}).status_code == 400

    own = {"Host": "mybox.lan:8000", "Origin": "http://mybox.lan:8000"}
    assert client.post("/thing", headers=own).status_code == 200
    foreign = {"Host": "mybox.lan:8000", "Origin": "http://evil.example"}
    assert client.post("/thing", headers=foreign).status_code == 403


def test_real_app_is_protected() -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    assert client.get("/api/health").status_code == 200

    rebound = client.get("/api/friends/config", headers={"Host": "evil.example"})
    assert rebound.status_code == 400
    assert "discord_webhook" not in rebound.text

    forged = client.post(
        "/api/friends/check", headers={"Origin": "http://evil.example"}
    )
    assert forged.status_code == 403
