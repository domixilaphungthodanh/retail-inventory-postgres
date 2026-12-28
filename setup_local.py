"""Create local Compose configuration once."""
from pathlib import Path
from secrets import token_urlsafe

path = Path(__file__).with_name(".env")
try:
    with path.open("x", encoding="utf-8") as stream:
        stream.write(f"PG_PASSWORD={token_urlsafe(24)}\nPG_PORT=55432\n")
except FileExistsError:
    print("Existing .env kept")
else:
    print("Created local .env")
