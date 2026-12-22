"""Add or replace a user in users.json and print their bearer token (shown once).

The user must also exist in ACCESS in server.py, which decides which regions they can read.
Usage: uv run python add_user.py <user>
"""

import hashlib
import json
import secrets
import sys
from pathlib import Path

USERS_FILE = Path(__file__).parent / "users.json"

if len(sys.argv) != 2:
    sys.exit(__doc__)
name = sys.argv[1]
token = secrets.token_urlsafe(32)
users = json.loads(USERS_FILE.read_text()) if USERS_FILE.exists() else {}
users[name] = hashlib.sha256(token.encode()).hexdigest()
USERS_FILE.write_text(json.dumps(users, indent=2) + "\n")
print(f"{name}\ntoken: {token}")
