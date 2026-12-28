"""Воспроизводимые потоки. Эталон темы нужен только для тестов качества."""

import os
import random
import time
from datetime import UTC, datetime
from uuid import uuid4

import httpx

# Название, сервисы, основная тяжесть, пары русских и английских формулировок.
TOPICS = {
    "database": (
        "Недоступность PostgreSQL",
        ["database", "order", "inventory"],
        "CRITICAL",
        [
            "PostgreSQL connection pool exhausted",
            "Исчерпан пул соединений PostgreSQL",
            "No free connections in PostgreSQL pool",
            "Нет доступных подключений к базе PostgreSQL",
            "PostgreSQL database connection limit reached",
            "Достигнут лимит подключений к PostgreSQL",
            "PostgreSQL refused database connection: too many clients",
            "База PostgreSQL отклонила подключение: слишком много клиентов",
        ],
    ),
    "payment": (
        "Сбой платежей",
        ["payment", "order"],
        "CRITICAL",
        [
            "Payment gateway timed out while charging card",
            "Таймаут платёжного шлюза при списании средств с карты",
            "Card payment failed: gateway did not respond",
            "Платёж по карте не выполнен: шлюз не отвечает",
            "Payment processor unavailable for card transactions",
            "Сервис оплаты банковской картой недоступен",
            "Cannot process card payment, bank gateway timeout",
            "Оплата картой отклонена по таймауту банковского шлюза",
        ],
    ),
    "auth": (
        "Отказ авторизации",
        ["auth", "gateway"],
        "ERROR",
        [
            "Authentication failed: JWT signature invalid",
            "Ошибка авторизации: неверная подпись JWT",
            "Login rejected due to invalid JWT token",
            "Вход отклонён из-за недействительного токена JWT",
            "JWT token signature verification failed",
            "Не удалось проверить подпись токена JWT",
            "Access denied: invalid JWT signature",
            "Доступ запрещён: неверная подпись JWT",
        ],
    ),
    "cache": (
        "Задержки Redis",
        ["redis", "inventory"],
        "WARN",
        [
            "Redis cache timeout on GET",
            "Таймаут чтения из кеша Redis",
            "Slow Redis cache lookup",
            "Медленный поиск в кеше Redis",
            "Redis cache read exceeded latency budget",
            "Превышено время ответа кеша Redis",
            "Redis cache operation timed out",
            "Истекло время операции с кешем Redis",
        ],
    ),
    "memory": (
        "Утечка памяти",
        ["inventory", "order"],
        "ERROR",
        [
            "Heap memory usage exceeds allocation limit",
            "Превышен лимит памяти в куче",
            "Heap memory leak detected",
            "Обнаружена утечка памяти в куче",
            "Out of memory: heap allocation failed",
            "Недостаточно памяти для выделения места в куче",
            "Heap memory almost exhausted",
            "Свободная память в куче заканчивается",
        ],
    ),
    "overload": (
        "Перегрузка API",
        ["gateway"],
        "WARN",
        [
            "API request rate limit exceeded",
            "Превышен лимит запросов к API",
            "Too many API requests per second",
            "Слишком много запросов к API в секунду",
            "API gateway overload: throttling requests",
            "Перегрузка API: ограничение частоты запросов",
            "API requests rejected due to overload",
            "Запросы к API отклонены из-за перегрузки",
        ],
    ),
    "mail": (
        "Сбой доставки писем",
        ["notification"],
        "WARN",
        [
            "SMTP server rejected email delivery",
            "SMTP сервер отклонил отправку письма",
            "Failed to send email through SMTP",
            "Ошибка отправки почты через SMTP",
            "SMTP mail delivery delayed",
            "Задержка доставки почты SMTP",
            "Email queued for SMTP delivery retry",
            "Повторная отправка письма через SMTP",
        ],
    ),
    "stock": (
        "Расхождение остатков",
        ["inventory", "order"],
        "ERROR",
        [
            "Warehouse inventory quantity mismatch",
            "Расхождение остатков товара на складе",
            "Not enough stock in warehouse",
            "Недостаточно товара на складе",
            "Warehouse stock reservation failed",
            "Не удалось зарезервировать товар на складе",
            "Inconsistent warehouse stock balance",
            "Несоответствие количества товара на складе",
        ],
    ),
}
SCENARIOS = {k: v[0] for k, v in TOPICS.items()} | {
    "normal": "Фоновый поток",
    "cascade": "Каскадный отказ",
    "recovery": "Восстановление",
}
RARE = [
    "TLS certificate expired for upstream",
    "Ошибка контрольной суммы архива",
    "DNS resolution failed for host",
    "Обнаружен сдвиг системных часов",
    "PDF renderer missing font",
    "Неверная кодировка файла CSV",
    "Kafka partition leader changed",
    "Не удалось загрузить конфигурацию",
    "Unexpected end of compressed stream",
]
BASELINE = ["auth", "cache", "overload", "mail", "stock"]
RNG = random.Random(42)


def event(topic, ts, incident=False, *, source=None, trace_id=None):
    if topic == "rare":
        message, service, level = RNG.choice(RARE), "gateway", "ERROR"
    else:
        _, services, severity, phrases = TOPICS[topic]
        service = RNG.choice(services + services[:1] * 4)
        message = RNG.choice(phrases)
        level = RNG.choices([severity, "ERROR", "WARN", "INFO"], [65, 20, 10, 5])[0]
        if incident and RNG.random() < 0.48:
            level = "CRITICAL"
    service = source or service
    return {
        "timestamp": datetime.fromtimestamp(ts, UTC).isoformat(),
        "message": f"{message} | request_id={uuid4().hex}",
        "service": service,
        "level": level,
        "metadata": {
            "host": f"{service}-{RNG.randint(1, 3):02d}",
            "trace_id": trace_id or uuid4().hex,
            "stack": f"at {service}.handler.process(handler.py:82)\nat {service}.client.execute(client.py:41)"
            if level in ("CRITICAL", "ERROR")
            else "",
        },
    }


def batch(mode, start, now, count=10):
    rows = []
    if mode == "cascade" and count >= 2 and now - start >= 10:
        trace = uuid4().hex
        path = [("database", "database"), ("payment", "payment")]
        if now - start >= 20 and count >= 3:
            path.append(("overload", "gateway"))
        for index, (topic, source) in enumerate(path):
            ts = now - (len(path) - 1 - index) * 0.075
            rows.append(event(topic, ts, True, source=source, trace_id=trace))
    for _ in range(count - len(rows)):
        topic = RNG.choice(BASELINE)
        incident = mode in TOPICS or mode == "cascade"
        if mode == "recovery":
            topic = RNG.choice(["cache", "mail"])
        if incident and RNG.random() < 0.78:
            topic = (
                mode
                if mode != "cascade"
                else RNG.choice(
                    ["database", "payment", "overload", "memory"][
                        : min(4, 1 + int(max(0, now - start) / 10))
                    ]
                )
            )
        elif RNG.random() < 0.016:
            topic = "rare"
        row = event(topic, now, incident and topic not in BASELINE or topic == mode)
        if mode == "recovery":
            row.update(
                level="INFO",
                message=RNG.choice(
                    ["Service health check passed", "Сервис восстановлен"]
                ),
            )
        rows.append(row)
    return rows


def run():
    from . import storage as db
    url = os.getenv("API_URL", "http://localhost:8000") + "/api/v1"
    with httpx.Client(timeout=15) as client:
        while True:
            try:
                state = client.get(url + "/demo").raise_for_status().json()
                client.headers["x-generator-key"]=db.bus.get("generator:key") or ""
                db.bus.set("generator:alive","1",ex=30)
                if not state["paused"]:
                    now = time.time()
                    if state["empty"]:
                        # Заполняем предыдущие 15 минут, чтобы сразу была видна динамика.
                        seed = []
                        for i in range(90):
                            ts = now - (90 - i) * 10
                            seed += batch(
                                "cascade" if i >= 76 else "normal",
                                now - 140,
                                ts,
                                8 if i < 76 else 24,
                            )
                        client.post(url + "/logs", json=seed).raise_for_status()
                    rows = batch(state["mode"], state["since"], now, state["rate"])
                    client.post(url + "/logs", json=rows).raise_for_status()
            except (httpx.HTTPError, db.redis.RedisError) as error:
                print("API unavailable", error, flush=True)
                time.sleep(3)
            time.sleep(1)


if __name__ == "__main__":
    run()
