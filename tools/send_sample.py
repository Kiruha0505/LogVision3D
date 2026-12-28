"""Send one synthetic batch to the local Live deployment in this checkout."""

import argparse
import http.client
import json
import ssl
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tls", action="store_true", help="Use the local TLS pilot")
    args = parser.parse_args()
    env = ROOT / ".env"
    if not env.is_file():
        raise SystemExit("Нет .env. Сначала настройте Live по README.")
    config = dict(
        line.split("=", 1)
        for line in env.read_text(encoding="utf-8-sig").splitlines()
        if "=" in line and not line.startswith("#")
    )
    token = config.get("INGEST_TOKEN")
    if config.get("LOGVISION_MODE") != "live" or not token:
        raise SystemExit("Нужна установка Live с INGEST_TOKEN.")
    # Resolve Compose's binding, including port overrides. Never send the key off host.
    port = subprocess.run(
        ["docker", "compose", "port", "frontend", "443" if args.tls else "80"],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=20,
    )
    host, _, number = port.stdout.strip().rpartition(":")
    if port.returncode or host != "127.0.0.1" or not number.isdecimal():
        raise SystemExit(
            "Не найден локальный порт. Проверьте docker compose ps и флаг --tls."
        )
    if args.tls:
        context = ssl.create_default_context(cafile=str(ROOT / "tls/fullchain.pem"))
        client = http.client.HTTPSConnection(
            host, int(number), timeout=15, context=context
        )
    else:
        client = http.client.HTTPConnection(host, int(number), timeout=15)
    batch = (ROOT / "examples/live.json").read_bytes()
    try:
        client.request(
            "POST",
            "/api/v1/logs",
            body=batch,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + token,
            },
        )
        response = client.getresponse()
        if response.status != 202:
            raise SystemExit(
                f"HTTP {response.status}. Проверьте .env и docs/sources.md."
            )
        count = json.load(response)["accepted"]
        if count != len(json.loads(batch)):
            raise SystemExit("Сервер подтвердил неполный пакет.")
        print(
            f"HTTP 202 · Принято событий: {count}. Откройте Журнал и выберите sample-storage."
        )
    finally:
        client.close()


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        http.client.HTTPException,
        subprocess.TimeoutExpired,
        ValueError,
        KeyError,
    ) as error:
        raise SystemExit(
            f"Ошибка {type(error).__name__}. Проверьте Docker, готовность API и настройки TLS."
        ) from None
