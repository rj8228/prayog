"""MCP server check of a running stack (part of ``make e2e``). Exits 1 if any check fails.

Starts ``prayog-mcp`` the way an AI client does, as a subprocess speaking MCP over stdio, then:

1. A bot trades through the SDK, and the assistant's tools report that same trade, its order's
   journey and its P&L.
2. Every other tool answers from the live services. The metrics tools need the obs profile; without
   it they must say so rather than fail oddly.
3. Prints each tool's response time and size, since size is what an assistant pays for.
"""

import asyncio
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

from mcp import Client, StdioServerParameters, stdio_client
from prayog_sdk import PrayogClient, Settings, to_rupees
from prayog_sdk.cli import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
from kafka_check import check, results  # noqa: E402

ACCOUNT = "e2e-mcp"
METRICS = ("get_health_signals", "query_metrics")


async def main() -> None:
    settings = replace(Settings.from_env(), account=ACCOUNT)
    async with PrayogClient(settings) as bot:
        bought = await bot.buy_market("INFY", 2)
    check(bought.status == "filled", f"a bot bought at market ({bought.status})")

    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "prayog_mcp", "--env-file", str(ROOT / ".env")],
        env={**os.environ, "PRAYOG_ACCOUNT": ACCOUNT},
    )
    called = set()
    async with Client(stdio_client(server)) as client:

        async def call(tool: str, **arguments):
            called.add(tool)
            started = time.perf_counter()
            result = await client.call_tool(tool, arguments)
            elapsed = (time.perf_counter() - started) * 1000
            size = sum(len(getattr(block, "text", "")) for block in result.content)
            print(f"        {tool:<22} {elapsed:7.0f} ms {size:7,} characters")
            return result

        async def read(tool: str, **arguments):
            result = await call(tool, **arguments)
            if result.is_error:
                check(False, f"{tool}: {result.content[0].text}")
                return None
            return result.structured_content

        listed = {t.name for t in (await client.list_tools()).tools}

        fills = []
        deadline = time.monotonic() + 30  # the ledger follows the exchange
        while not fills and time.monotonic() < deadline:
            rows = (await read("get_my_fills", limit=20) or {"result": []})["result"]
            fills = [f for f in rows if f["order_id"] == bought.order_id]
            if not fills:
                await asyncio.sleep(0.5)
        check(
            {(f["trade_id"], f["price"], f["quantity"]) for f in fills}
            == {(f.trade_id, to_rupees(f.price), f.quantity) for f in bought.fills},
            "the assistant sees exactly the bot's fills",
        )
        journey = await read("get_order_journey", order_id=bought.order_id)
        check(
            bool(journey) and [s["event"] for s in journey["steps"]][:2] == ["accepted", "trade"],
            "the order's journey starts accepted, then traded",
        )
        pnl = await read("get_my_pnl")
        check(bool(pnl) and pnl["account"] == ACCOUNT and pnl["trades"] > 0, "P&L is this bot's")

        overview = await read("get_market_overview")
        check(bool(overview) and len(overview["symbols"]) == 4, "the overview lists every symbol")
        book = await read("get_order_book", symbol="INFY")
        check(bool(book and book["bids"] and book["asks"]), "the book has both sides")
        window = await read("get_market_window", symbol="INFY", minutes=5)
        check(bool(window) and window["trades"] > 0, "the journal window contains trades")
        status = await read("get_exchange_status")
        check(
            bool(status) and status["problems"] == [],
            f"status finds no problems ({status and status['problems']})",
        )
        for tool, arguments in (
            ("get_recent_trades", {"symbol": "INFY"}),
            ("get_leaderboard", {}),
            ("get_my_open_orders", {}),
            ("get_my_order_history", {}),
        ):
            check(await read(tool, **arguments) is not None, f"{tool} answers")

        for tool, arguments in (
            (METRICS[0], {}),
            (METRICS[1], {"promql": "max(prayog_kafka_lag)"}),
        ):
            result = await call(tool, **arguments)
            if result.is_error:
                check("obs profile" in result.content[0].text, f"{tool} explains it needs obs")
            else:
                check(True, f"{tool} answers")
        check(called == listed, f"every tool was called (missed: {listed - called or 'none'})")


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    asyncio.run(main())
    sys.exit(0 if all(ok for ok, _ in results) else 1)
