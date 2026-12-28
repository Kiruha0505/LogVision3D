"""Generate disposable benchmark settings, always separate from the primary .env."""
import os
import secrets
from pathlib import Path

folder = Path(__file__).resolve().parents[1] / ".local"
folder.mkdir(mode=0o700, exist_ok=True)
os.umask(0o077)
with (folder / "load.env").open("x", encoding="ascii") as f:
    print("LOGVISION_MODE=live\nTLS_PORT=39443\nCOMPOSE_PROJECT_NAME=lvprofiling", file=f)
    for k in ("CH_PASSWORD", "PG_PASSWORD", "REDIS_PASSWORD", "INGEST_TOKEN"):
        print(k + "=" + secrets.token_hex(32), file=f)
