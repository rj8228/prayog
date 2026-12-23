"""``prayog-mcp``: serves the exchange to one MCP client over stdio.

Started by the client (Claude Desktop, Claude Code, Cursor...), not by hand; see
docs/runbook/17-mcp-server.md. Secrets come from the environment or the repository's .env.
"""

import argparse
from pathlib import Path

from prayog_sdk.cli import load_dotenv

from prayog_mcp.desk import Desk, DeskSettings
from prayog_mcp.server import build_server


def main() -> None:
    parser = argparse.ArgumentParser(prog="prayog-mcp", description=__doc__)
    parser.add_argument(
        "--env-file", type=Path, default=Path(".env"), help="secrets file (default: ./.env)"
    )
    load_dotenv(parser.parse_args().env_file)
    # stdout belongs to the protocol: nothing here may print to it. The SDK logs to stderr.
    build_server(Desk(DeskSettings.from_env())).run("stdio")


if __name__ == "__main__":
    main()
