# 17. MCP server

Lets an AI assistant look at the live market, your bot account and the system's health
([ADR 0024](../adr/0024-read-only-mcp-server.md)). It only reads: it cannot trade or change the market.

Start the stack first: `make up`, or `make up PROFILES="infra app obs"` to include metrics. The assistant starts the
server itself; you never run it by hand. Replace `/path/to/prayog` with the folder of your clone.

| Task | How | Expect |
|---|---|---|
| Connect Claude Code | `claude mcp add prayog -- uv run --directory /path/to/prayog prayog-mcp` | `claude mcp list` shows `prayog` connected |
| Connect Claude Desktop | Settings, Developer, Edit Config: add the block below, then restart the app | `prayog` in the tools list |
| Look at another account of the bot | Add `"env": {"PRAYOG_ACCOUNT": "first-bot"}` to the block | "What is my P&L?" answers for that account |
| Check it end to end | `uv run python tests/e2e/mcp_check.py` | All `ok`, one line per tool with its time and size |
| Run its tests | `uv run pytest -q services/mcp/tests` | All pass; no stack needed |

```json
{
  "mcpServers": {
    "prayog": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/prayog", "prayog-mcp"]
    }
  }
}
```

If Claude Desktop cannot find `uv`, use its full path (`which uv`).

## Things to ask

- "How is the market doing, and which symbol has the widest spread?"
- "Why was my last order rejected?"
- "What happened in INFY over the last ten minutes?"
- "Is the exchange healthy? If not, when did it start?" Then stop Kafka (`dc stop kafka`) and ask again.

## Tools

| Tool | Answers | Needs |
|---|---|---|
| `get_market_overview` | Session, simulated time, every symbol's prices | |
| `get_order_book`, `get_recent_trades` | One symbol, now | |
| `get_leaderboard` | Top accounts by net profit | |
| `get_my_pnl`, `get_my_open_orders`, `get_my_order_history`, `get_my_fills` | The bot's account | `PRAYOG_BOT_DEMO_SECRET` |
| `get_order_journey` | One order's life, from the journal | `PRAYOG_BOT_DEMO_SECRET` |
| `get_exchange_status` | What is wrong right now | `PRAYOG_OPS_TOOL_SECRET` |
| `get_market_window` | One symbol's last minutes, rebuilt from the journal | `PRAYOG_OPS_TOOL_SECRET` |
| `get_health_signals`, `query_metrics` | Key signals or any PromQL, over a period | Profile `obs` |

The secrets are read from `.env`. A tool whose secret is missing does not appear.

## When it does not work

| Symptom | Cause |
|---|---|
| "The Prayog stack is not reachable" | The stack is down: `make up` |
| "Prometheus is not answering" | Started without the `obs` profile |
| "Keycloak refused the client id or secret" | `.env` changed after the first start: `make users`, or see [Identity and tokens](04-identity-and-tokens.md) |
| Account or status tools are missing | No `.env` in that folder: check `--directory` |
