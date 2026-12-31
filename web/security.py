# SPDX-License-Identifier: AGPL-3.0-only
"""Protect the localhost server from hostile web pages.

The API has no login: it trusts whoever can reach it. Binding to 127.0.0.1
keeps other machines out, but any page open in the user's browser can still
send requests to it. Two checks close that gap:

* Host check (DNS rebinding): a hostile domain can point its DNS record at
  127.0.0.1 so the browser treats this server as part of that site and lets
  the page read the answers. The Host header still carries the hostile name.
* Origin check (CSRF): any site can submit a POST to http://127.0.0.1:8000
  without reading the answer. Browsers attach the sending page's origin.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
EXTRA_HOSTS_VARIABLE = "EXTRA_ALLOWED_HOSTS"


def parse_extra_hosts(raw: str) -> frozenset[str]:
    """Read a comma-separated list of extra host names (no port)."""
    names = (name.strip().lower().strip("[]") for name in raw.split(","))
    return frozenset(name for name in names if name)


def _hostname(netloc: str) -> str | None:
    """Return the host name of 'host[:port]', or None if it is malformed."""
    try:
        parts = urlsplit(f"//{netloc}")
        _ = parts.port  # raises ValueError when the port is not a number
    except ValueError:
        return None
    # Reject anything around the host, such as "user@localhost" or "localhost/x".
    if parts.netloc != netloc or "@" in netloc:
        return None
    return parts.hostname


def _is_same_origin(headers: Headers) -> bool:
    """Tell whether a state-changing request comes from our own pages."""
    origin = headers.get("origin")
    if origin is not None:
        # Compare with Host, port included, so a page served by another
        # localhost application is foreign too. The Vite dev server forwards
        # the browser's Host unchanged, so its requests match as well.
        _scheme, _, netloc = origin.partition("://")
        return netloc.lower() == headers["host"].lower()
    # "none" means the user started the request. Clients that are not
    # browsers, such as curl, send neither header.
    return headers.get("sec-fetch-site", "none") in {"same-origin", "none"}


class LocalRequestsOnlyMiddleware:
    """Refuse unexpected Host headers and cross-origin writes."""

    def __init__(self, app: ASGIApp, extra_hosts: frozenset[str] = frozenset()) -> None:
        self.app = app
        self.allowed_hosts = LOCAL_HOSTS | extra_hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        if _hostname(headers.get("host", "")) not in self.allowed_hosts:
            response = JSONResponse(
                {
                    "detail": "Host not allowed. To serve another host name, "
                    f"list it in {EXTRA_HOSTS_VARIABLE} (see SECURITY.md)."
                },
                status_code=400,
            )
        elif scope["method"] not in SAFE_METHODS and not _is_same_origin(headers):
            response = JSONResponse(
                {"detail": "Cross-origin request refused."}, status_code=403
            )
        else:
            await self.app(scope, receive, send)
            return
        await response(scope, receive, send)
