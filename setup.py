"""Create installation-specific settings without printing credentials."""
import argparse
import os
import secrets
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["demo", "live"])
args = parser.parse_args()
name = "lvcommunity" + args.mode
env = Path(__file__).with_name(".env")
with os.fdopen(os.open(env, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
    print("COMPOSE_PROJECT_NAME=" + name, file=f)
    print("LOGVISION_MODE=" + args.mode, file=f)
    print("COMPOSE_PROFILES=" + args.mode, file=f)
    print("WEB_PORT=3100", file=f)
    for k in ["PG_PASSWORD", "REDIS_PASSWORD", "CH_PASSWORD", "INGEST_TOKEN"]:
        print(k + "=" + secrets.token_hex(32), file=f)
print("Created .env. Keep it private. Run docker compose up -d --build")
