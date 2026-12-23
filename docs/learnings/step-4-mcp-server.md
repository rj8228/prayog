# MCP server

**Built:** a read-only MCP server with 13 tools over the exchange, ledger, journal and Prometheus
([ADR 0024](../adr/0024-read-only-mcp-server.md), [runbook 17](../runbook/17-mcp-server.md)).

## Concepts

- [ ] **Model Context Protocol.** A client (Claude, an IDE, our own agent) asks a server what tools it has, gets a name,
  description and JSON Schema for each, and calls them. The model only ever sees that text, so the description is the
  interface.
- [ ] **Tools are not endpoints.** An endpoint serves a program that will parse it; a tool serves a model that pays for
  every character and is weak at arithmetic. Hence rupee strings, timestamps, and buckets instead of 20,000 frames.
- [ ] **Enforce below, hint above.** `readOnlyHint` tells a client what to expect. The hook on the HTTP client makes it
  true, even for a tool written wrongly later.
- [ ] **Prompt injection.** Any text another person controls (a bot's name on the leaderboard) reaches the model next to
  your instructions. Cleaning helps; limiting what the tools can do is what bounds the damage.
- [ ] **Two clocks.** Orders use simulated time, metrics use real time. At 300x an incident at "10:42" is a different
  moment on each.
- [ ] **Stale is not current.** When a service dies, its last metric stays in the window. Reporting it as the latest
  value hides exactly the outage you are looking for.

## Explain-back questions

To be answered by Raj; the answers go here afterwards.

1. Why check for writes in the HTTP client rather than simply not writing any trading tools?
2. Why do prices leave the server as strings such as `"1495.50"`, when the rest of Prayog insists on integer paise?
3. `get_exchange_status` reads the ledger first and the exchange second. What would go wrong the other way round?
4. With Kafka stopped, "ledger behind exchange" reads 0. Why, and which signal shows the problem instead?
5. The server's ops login could halt the market. What stops it today, and what would you change before hosting it?
