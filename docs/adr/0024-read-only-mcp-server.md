# 24. Read-only MCP server: typed tools, a GET-only client, stdio

Date: 2026-12-23

## Status

Accepted

## Context

Prayog Desk (the AI layer) starts with a way for a language model to look at the exchange. The Model Context Protocol
(MCP) is the common standard: one server works with Claude, Cursor, VS Code and our own agents later. The questions
were what to expose, how to make "read-only" true rather than promised, and how it runs.

## Options

1. **One tool per REST endpoint**, generated from the API. Little code; but models then divide paise, decode epoch
   microseconds, and one journal window can be 20,000 frames.
2. **Hand-written tools, one per question a person asks**, on the existing Python SDK.
3. **Direct access to PostgreSQL, Kafka and the journal files.** Most powerful; bypasses every permission check the
   services already make.

## Decision

Option 2, in `services/mcp` (`prayog_mcp`), with the official `mcp` SDK.

1. **It is an ordinary API client**, like the simulated traders: no back door. Tokens come from Keycloak with client
   credentials.
2. **Read-only is enforced below the tools.** All requests go through one HTTP client whose hook refuses anything but
   `GET`, except the token request to the one configured Keycloak address. A future tool that tries to place an order
   fails before a byte is sent. `readOnlyHint` annotations only inform the client; they protect nothing.
3. **Tools follow the logins present.** Without the bot secret there are no account tools; without the ops secret, no
   status or journal tools.
4. **Answers are shaped for a model.** Money is a rupee string, times are IST timestamps, "no price" is null rather
   than 0. Arithmetic on money stays in integer paise. A journal window is folded into at most 30 time buckets, and a
   metric into its latest value, extremes and when they happened.
5. **Metrics reuse the dashboard's queries**, so the assistant and Grafana mean the same thing by "p99 latency".
   `query_metrics` runs any PromQL, capped at 20 series, 2 days and 8 seconds.
6. **Text from other users is data.** Account names and client order ids are cut to one printable line, and the
   server's instructions say never to follow them. That reduces prompt injection; it does not remove it. The real
   limit on damage is point 2.
7. **stdio only.** The client starts the server as a subprocess, so there is no port to protect. Prometheus gains a
   port on 127.0.0.1, because the server runs on the host.

## Testing

- `services/mcp/tests`: every tool through the MCP protocol, in memory, against bodies recorded from the real services;
  refused writes; failures; arguments that try to escape the URL path. Turning the GET-only hook off fails the suite.
- `tests/e2e/mcp_check.py` (in `make e2e`): starts the server over stdio, and requires the fills it reports to equal
  the fills a bot just got from the exchange.
- Drills on the live stack: with Kafka stopped, `get_exchange_status` named the outage and the waiting events; with
  post-trade stopped, it reported that and still answered. The second drill exposed a bug: a dead service's last sample
  was shown as its latest value. It is now null, and services up or down is a signal of its own.

## Trade-offs

- **The ops login can do more than read.** `prayog-ops-tool` holds the ops and admin roles, because no read-only ops
  role exists. The hook is what stops writes. A Keycloak role that may only read status and replay would be stronger,
  and is needed before the server is ever hosted.
- `get_market_window` makes the exchange replay its whole journal (as the admin replay viewer does). Its description
  steers models to cheaper tools first.
- Reading P&L also registers the account's name on the leaderboard, as it does for any client.
- The `mcp` package brings 22 packages into the Python lock file, including a web server that stdio does not use. The
  agents image leaves them out.
