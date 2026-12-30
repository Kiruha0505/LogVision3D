# LogVision 3D quick start

LogVision 3D is available under the [MIT License](../LICENSE). Only collect and process logs you are authorized to access. Read the [responsible use notice](../DISCLAIMER.md#responsible-use) before connecting real systems.

Run on a trusted host with Docker Compose v2, Linux containers, Python 3.10+ and an x86-64 CPU with AVX2. Initial builds download a [multilingual MiniLM model](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2). Inference runs locally. The UI is in Russian.

Allow about four minutes for a first build on a comparable machine. In one Windows Docker Desktop run, an uncached build took 3 min 25 s and startup took 24 s with database images already available. Downloads can take longer.

**Multiple installations.** Check `docker compose ls -a` before starting another copy. Separate folders alone do not isolate Compose projects. After setup and before the first `docker compose up`, set a unique `COMPOSE_PROJECT_NAME` and free `WEB_PORT` in the new .env. With TLS set a free `TLS_PORT` too. Keep existing project names unchanged.

```sh
git clone https://github.com/Kiruha0505/LogVision3D.git
cd LogVision3D
python setup.py demo
docker compose up -d --build --wait
```

Visit http://127.0.0.1:3100 and register. Select a sphere to inspect the group, then check the original events. P1 is the highest priority.

For real data, use a separate clone and a free WEB_PORT. Replace demo with live during setup. Keep .env private. Public registration is disabled. Open the sign-in page and enter the one-time owner code from `.local/first-admin.txt` within 24 hours. Choose a password of 15–128 characters, then delete the file. On an empty upgraded installation run `docker compose exec backend python -m app.owner` to issue a fresh code. Use Управление → Пользователи for staff invitations (24 hours) and password recovery (15 minutes). A server operator can issue an administrator reset code with `docker compose exec backend python -m app.owner --reset LOGIN`. [Account guide in Russian](accounts.md). Mount only a dedicated directory of sanitized UTF-8 logs at ./input. Run `docker compose --profile files up -d` to read *.log files from the beginning. Set LOG_SERVICE before launch. The journal includes INFO while the cluster map excludes it.

**Live smoke test.** On an isolated test installation run `python tools/send_sample.py` or `python tools/send_sample.py --tls` for the local HTTPS pilot. Each run adds [24 synthetic errors](../examples/live.json). After HTTP 202 and the next refresh, open Журнал → Фильтры → Сервис. Expect eight events each for sample-identity, sample-storage and sample-mailer. Clear the filter to inspect the map.

Send uncompressed OTLP/HTTP JSON with string bodies to /v1/logs or native JSON to /api/v1/logs. Both use Bearer authentication in Live. Issue a revocable key for each agent and restrict it to its services. After migration, set `ALLOW_SHARED_INGEST=0` to disable the shared key. Limit metadata with `INGEST_METADATA_FIELDS`. See [examples](sources.md). One installation shares logs among all users. Keep it private, use TLS for remote access and redact secrets before collection. No exactly-once delivery guarantee. [Security notes](../SECURITY.md). [Local TLS pilot](pilot.md) and [load test results](load.md) in Russian.
