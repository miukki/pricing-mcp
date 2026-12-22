"""Pricing MCP server: answers price questions from prices.csv only."""

import csv
import functools
import hashlib
import hmac
import json
import logging
import os
import sys
import time
from pathlib import Path
from statistics import mean

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

DATA_FILE = Path(__file__).parent / "prices.csv"
USERS_FILE = Path(os.environ.get("PRICING_USERS_FILE", Path(__file__).parent / "users.json"))
REGIONS = ["NSW1", "VIC1", "QLD1", "SA1", "TAS1"]
MAX_ROWS = 400  # cap how much data one call can pull
SERVER_URL = "http://localhost:8000"

# Who may see which regions. In production, map Entra ID groups here instead.
ACCESS = {
    "analyst-vic": {"VIC1"},
    "analyst-east": {"NSW1", "QLD1", "VIC1"},
    "desk-sa": {"SA1"},
    "admin": set(REGIONS),
}


def load_users() -> dict[str, str]:
    """Read users.json ({user: sha256 of their bearer token}). Fails closed if missing or unknown user."""
    if not USERS_FILE.exists():
        sys.exit(f"{USERS_FILE} not found. Create one with: uv run python add_user.py <user>")
    users = json.loads(USERS_FILE.read_text())
    unknown = set(users) - set(ACCESS)
    if unknown:
        sys.exit(f"users.json has users missing from ACCESS: {sorted(unknown)}")
    return users


USERS = load_users()


class StaticTokenVerifier:
    """Accept a bearer token if its SHA-256 matches a user in users.json."""

    async def verify_token(self, token: str) -> AccessToken | None:
        digest = hashlib.sha256(token.encode()).hexdigest()
        for name, token_sha256 in USERS.items():
            if hmac.compare_digest(digest, token_sha256):
                return AccessToken(token=token, client_id=name, scopes=[], subject=name)
        return None


mcp = MCPServer(
    "pricing",
    token_verifier=StaticTokenVerifier(),
    auth=AuthSettings(
        issuer_url=SERVER_URL,  # required field; unused, as we issue no OAuth tokens
        resource_server_url=f"{SERVER_URL}/mcp",
        validate_token_resource=False,
    ),
)


def current_user() -> str:
    """The user from the verified bearer token, or "anonymous"."""
    token = get_access_token()
    return token.client_id if token else "anonymous"


def allowed_regions() -> set[str]:
    return ACCESS.get(current_user(), set())  # unknown user -> no regions


def check_access(region: str) -> dict | None:
    """Return an error result if the caller may not see this region, else None."""
    if region not in allowed_regions():
        log.warning("denied user=%s region=%s", current_user(), region)
        return {
            "found": False,
            "error": "Access denied for this region. Do not estimate or try other tools; tell the user.",
        }
    return None


# Own handler so tool-call lines show next to uvicorn's request lines.
log = logging.getLogger("pricing")
log.setLevel(logging.INFO)
_handler = logging.StreamHandler(sys.stderr)  # stderr, so it never mixes with stdio protocol output
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s pricing: %(message)s"))
log.addHandler(_handler)
log.propagate = False


def logged(fn):
    """Log every tool call to stderr: tool, input, output, duration. Never log secrets."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = fn(*args, **kwargs)
        ms = (time.perf_counter() - start) * 1000
        log.info(
            "user=%s tool=%s input=%s output=%s duration=%.1fms",
            current_user(),
            fn.__name__,
            kwargs or args,
            result,
            ms,
        )
        return result

    return wrapper


def load_rows() -> list[dict]:
    """Read all price rows from the CSV."""
    with DATA_FILE.open(newline="") as f:
        return list(csv.DictReader(f))


@mcp.tool()
@logged
def get_price(region: str, date: str) -> dict:
    """Get the spot price in AUD/MWh for one region on one date (YYYY-MM-DD).

    Returns found=False when there is no data. Never estimate a missing price.
    """
    region = region.upper()
    if region not in REGIONS:
        return {"found": False, "error": f"Unknown region. Use one of {REGIONS}."}
    denied = check_access(region)
    if denied:
        return denied
    for row in load_rows():
        if row["region"] == region and row["date"] == date:
            return {
                "found": True,
                "region": region,
                "date": date,
                "price_aud_mwh": float(row["price_aud_mwh"]),
                "source": DATA_FILE.name,
            }
    return {"found": False, "region": region, "date": date, "error": "No data for this region and date."}


@mcp.tool()
@logged
def price_summary(region: str, start_date: str, end_date: str) -> dict:
    """Get min, max and average spot price (AUD/MWh) for a region between two dates, inclusive."""
    region = region.upper()
    if region not in REGIONS:
        return {"found": False, "error": f"Unknown region. Use one of {REGIONS}."}
    denied = check_access(region)
    if denied:
        return denied
    prices = [
        float(r["price_aud_mwh"])
        for r in load_rows()
        if r["region"] == region and start_date <= r["date"] <= end_date
    ]
    if not prices:
        return {"found": False, "error": "No data in this date range."}
    if len(prices) > MAX_ROWS:
        return {"found": False, "error": f"Range too large; narrow it to under {MAX_ROWS} rows."}
    return {
        "found": True,
        "region": region,
        "days": len(prices),
        "min": min(prices),
        "max": max(prices),
        "average": round(mean(prices), 2),
        "source": DATA_FILE.name,
    }


@mcp.resource("pricing://regions")
@logged
def list_regions() -> str:
    """List the regions you have access to."""
    return ", ".join(r for r in REGIONS if r in allowed_regions())


if __name__ == "__main__":
    #mcp.run()  # stdio by default
    mcp.run(transport="streamable-http")  # serves http://localhost:8000/mcp