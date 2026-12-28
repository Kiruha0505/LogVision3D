"""Create a short-lived localhost-only certificate. No system trust changes."""

import os
import shutil
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
folder = root / "tls"
openssl = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
os.umask(0o077)
folder.mkdir(exist_ok=True, mode=0o700)
cert, key = folder / "fullchain.pem", folder / "privkey.pem"
if cert.exists() or key.exists():
    raise SystemExit("Existing certificate or key. Do not overwrite in place.")
subprocess.run(
    [
        openssl,
        "req",
        "-x509",
        "-newkey",
        "rsa:3072",
        "-nodes",
        "-sha256",
        "-days",
        "30",
        "-subj",
        "/CN=localhost",
        "-addext",
        "subjectAltName=DNS:localhost,IP:127.0.0.1",
        "-addext",
        "basicConstraints=critical,CA:FALSE",
        "-addext",
        "extendedKeyUsage=serverAuth",
        "-keyout",
        str(key),
        "-out",
        str(cert),
    ],
    check=True,
)
subprocess.run(
    [openssl, "x509", "-in", str(cert), "-noout", "-dates", "-fingerprint", "-sha256"],
    check=True,
)
