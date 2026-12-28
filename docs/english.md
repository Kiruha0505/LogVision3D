# LogVision 3D quick start

LogVision 3D is available under the [MIT License](../LICENSE). Only collect and process logs you are authorized to access. Read the [responsible use notice](../DISCLAIMER.md#responsible-use) before connecting real systems.

Run on a trusted host with Docker Compose v2, Linux containers, Python 3.10+ and an x86-64 CPU with AVX2. Initial builds download a [multilingual MiniLM model](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2). Inference runs locally. The UI is in Russian.

```sh
git clone https://github.com/Kiruha0505/LogVision3D.git
cd LogVision3D
python setup.py demo
docker compose up -d --build
```

Visit http://127.0.0.1:3100 and register. Select a sphere to inspect the group, then check the original events. P1 is the highest priority.

For real data, use a separate clone and a free WEB_PORT. Replace demo with live during setup. Keep .env private. Registration is disabled. Run `docker compose exec backend python -m app.create_admin` to set credentials. Mount only a dedicated directory of sanitized UTF-8 logs at ./input. Run `docker compose --profile files up -d` to read *.log files from the beginning. Set LOG_SERVICE before launch. The journal includes INFO while the cluster map excludes it.

Send uncompressed OTLP/HTTP JSON with string bodies to /v1/logs or native JSON to /api/v1/logs. Both require Authorization Bearer INGEST_TOKEN in live mode. See [examples](sources.md). One installation shares logs among all users. Keep it private, use TLS for remote access and redact secrets before collection. No exactly-once delivery guarantee. [Security notes](../SECURITY.md). [Local TLS pilot](pilot.md) and [load test results](load.md) in Russian.
