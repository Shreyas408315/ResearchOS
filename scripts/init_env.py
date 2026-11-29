"""Create local Compose settings once, using cryptographically random credentials."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parent.parent
template = (root / ".env.example").read_text(encoding="utf-8")
for key in ("POSTGRES_PASSWORD", "JWT_SECRET"):
    template = template.replace(f"{key}=\n", f"{key}={secrets.token_hex(32)}\n")
try:
    with (root / ".env").open("x", encoding="utf-8") as out:
        out.write(template)
except FileExistsError:
    print("Existing .env preserved.")
else:
    print("Created .env with local database and signing secrets.")
