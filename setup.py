"""Create installation-specific settings without printing credentials."""

import argparse
import hashlib
import os
import secrets
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["demo", "live"])
args = parser.parse_args()
name = "lvcommunity" + args.mode
env = Path(__file__).with_name(".env")
folder = env.parent / ".local"
path = folder / "first-admin.txt"
if args.mode == "live" and path.exists():
    raise SystemExit(
        "Existing first-admin.txt: use a clean directory for a new installation."
    )
with os.fdopen(os.open(env, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
    print("COMPOSE_PROJECT_NAME=" + name, file=f)
    print("LOGVISION_MODE=" + args.mode, file=f)
    print("COMPOSE_PROFILES=" + args.mode, file=f)
    print("WEB_PORT=3100", file=f)
    for k in ["PG_PASSWORD", "REDIS_PASSWORD", "CH_PASSWORD", "INGEST_TOKEN"]:
        print(k + "=" + secrets.token_hex(32), file=f)
    if args.mode == "live":
        print("INGEST_METADATA_FIELDS=trace_id", file=f)
        folder.mkdir(mode=0o700, exist_ok=True)
        code = secrets.token_urlsafe(32)
        with os.fdopen(
            os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
        ) as out:
            print(code, file=out)
        print("FIRST_ADMIN_SHA256=" + hashlib.sha256(code.encode()).hexdigest(), file=f)
        print("FIRST_ADMIN_UNTIL=" + str(int(time.time()) + 86400), file=f)
        print(
            "First administrator code in .local/first-admin.txt (24 hours). Delete after use."
        )
print("Created .env. Keep it private. Run docker compose up -d --build")
