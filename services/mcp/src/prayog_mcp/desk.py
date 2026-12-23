"""Everything the server may reach: the exchange, post-trade and Prometheus, read-only."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from prayog_sdk import BusyError, PrayogClient, PrayogError, RateLimitedError, Settings
from prayog_sdk.auth import AuthError


class ReadOnlyViolation(RuntimeError):
    """Something tried to send a request that could change the exchange."""


@dataclass(frozen=True)
class DeskSettings:
    """``bot`` reads its own account; ``ops`` reads service status and the journal. A login without
    a secret is absent, and so are the tools that need it."""

    bot: Settings = field(default_factory=Settings)
    ops_client_id: str = "prayog-ops-tool"
    ops_client_secret: str = ""
    prometheus_url: str = "http://localhost:9090"

    @staticmethod
    def from_env() -> "DeskSettings":
        return DeskSettings(
            bot=Settings.from_env(),
            ops_client_id=os.environ.get("PRAYOG_OPS_CLIENT_ID", DeskSettings.ops_client_id),
            ops_client_secret=os.environ.get("PRAYOG_OPS_TOOL_SECRET", ""),
            prometheus_url=os.environ.get("PRAYOG_PROMETHEUS_URL", DeskSettings.prometheus_url),
        )


class Desk:
    """The clients behind the tools. They share one HTTP client that refuses to send anything but
    reads, so no tool, present or future, can place an order or halt the market by mistake."""

    def __init__(
        self, settings: DeskSettings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self._token_url = httpx.URL(f"{settings.bot.auth_url}/protocol/openid-connect/token")
        self.http = httpx.AsyncClient(
            timeout=settings.bot.timeout_seconds,
            transport=transport,
            event_hooks={"request": [self._only_reads]},
        )
        self.bot = PrayogClient(settings.bot, http=self.http)
        self.ops = PrayogClient(
            replace(
                settings.bot,
                client_id=settings.ops_client_id,
                client_secret=settings.ops_client_secret,
            ),
            http=self.http,
        )

    @property
    def has_bot(self) -> bool:
        return bool(self.settings.bot.client_secret)

    @property
    def has_ops(self) -> bool:
        return bool(self.settings.ops_client_secret)

    async def close(self) -> None:
        await self.http.aclose()

    async def _only_reads(self, request: httpx.Request) -> None:
        signing_in = request.method == "POST" and request.url == self._token_url
        if request.method != "GET" and not signing_in:
            raise ReadOnlyViolation(f"refused {request.method} {request.url.path}")

    async def prometheus(self, path: str, params: dict[str, Any]) -> Any:
        """The ``data`` of a Prometheus HTTP API answer."""
        try:
            response = await self.http.get(f"{self.settings.prometheus_url}{path}", params=params)
        except httpx.TransportError as e:
            raise ToolError(
                f"Prometheus is not answering at {self.settings.prometheus_url}. It runs only with "
                'the obs profile: make up PROFILES="infra app obs"'
            ) from e
        try:
            body = response.json()
        except ValueError:
            body = {}
        if body.get("status") != "success":
            raise ToolError(
                f"Prometheus refused the query: {body.get('error', response.status_code)}"
            )
        return body["data"]


@asynccontextmanager
async def explained() -> AsyncIterator[None]:
    """Turns expected failures into messages an assistant can act on. Anything else is a bug, and
    the MCP SDK hides its details from the client."""
    try:
        yield
    except RateLimitedError as e:
        raise ToolError("Rate limited by the exchange. Wait a second and retry.") from e
    except BusyError as e:  # the exchange is overloaded, or post-trade is down: the body says which
        raise ToolError(f"Temporarily unavailable: {e.message}") from e
    except PrayogError as e:
        if e.status in (401, 403):
            raise ToolError(f"This login may not read that (HTTP {e.status}).") from e
        raise ToolError(f"The exchange answered {e.status} {e.error}: {e.message}") from e
    except AuthError as e:
        raise ToolError(
            "Keycloak refused the client id or secret. Check .env, then run make users."
        ) from e
    except httpx.TimeoutException as e:
        raise ToolError("The exchange took too long to answer. Try a smaller request.") from e
    except httpx.TransportError as e:
        raise ToolError("The Prayog stack is not reachable. Start it with make up.") from e
