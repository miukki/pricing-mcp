# pricing-mcp

An MCP server that answers electricity price questions from [prices.csv](prices.csv) (made-up sample data).

- Tools: `get_price`, `price_summary`
- Resource: `pricing://regions`

## Requirements: uv

This project uses [uv](https://docs.astral.sh/uv/) to manage Python and dependencies. Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`, and the Python version is set in `.python-version`.

Install uv (macOS/Linux):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then, from the project folder, `uv run` creates the `.venv` and installs everything on first use, so there is no separate `pip install` step. To add a dependency, use `uv add <package>`.

## Run the server

The server uses Streamable HTTP at `http://localhost:8000/mcp`. Start it and leave it running:

```bash
uv run mcp run server.py --transport streamable-http
```

## Connect Claude Code

In a second terminal:

```bash
claude mcp add --transport http pricing http://localhost:8000/mcp
claude mcp get pricing   # should show Connected
```

If `pricing` already exists, remove it first:

```bash
claude mcp remove pricing -s local
```

Then start `claude` and ask, for example, "What was the VIC1 spot price on 3 December 2026?"

## Inspect

With the server running:

```bash
npx @modelcontextprotocol/inspector --transport http --server-url http://localhost:8000/mcp
```

In the Inspector, set Transport to Streamable HTTP, set the URL to `http://localhost:8000/mcp`, then click Connect.

## Per-user authorisation

Every request needs `Authorization: Bearer <token>`. Tokens map to users in `users.json` (SHA-256 hashes only, git-ignored), and `ACCESS` in `server.py` says which regions each user may read. Calls for other regions return `Not authorised`, and requests without a valid token get a 401.

```bash
uv run python add_user.py analyst-vic   # prints the token once; the user must exist in ACCESS
claude mcp add --transport http pricing http://localhost:8000/mcp --header "Authorization: Bearer <token>"
```

Restart the server after changing `users.json` or `ACCESS`. Tool-call log lines now include `user=`.
