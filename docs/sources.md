# Подключение журналов

Все примеры рассчитаны на `python setup.py live`. За пределами локального компьютера используйте TLS и закрытую сеть. Не отправляйте реальные секреты. Сначала протестируйте синтетические записи.

Для [пилота с TLS](pilot.md) замените HTTP-адрес в примерах на https://localhost:3443 и передайте curl параметр `--cacert tls/fullchain.pem`. Внутренний адрес Collector остаётся прежним.

## Файлы на хосте Docker

1. Создайте папку `input` рядом с compose.yaml. В `.env` можно задать `LOG_DIR=./input` и `LOG_SERVICE=orders`. Монтируйте только выделенную папку, без домашних каталогов и системных журналов. UID 10001 должен иметь права чтения.
2. Запустите `docker compose --profile files up -d`. Включатся [OpenTelemetry Collector Contrib с filelog](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.123.0/receiver/filelogreceiver) и подготовка тома. Чтобы профиль включался постоянно, задайте `COMPOSE_PROFILES=live,files` в .env.
3. Для проверки выполните в каталоге проекта

```sh
python -c "from pathlib import Path; Path('input/check.log').open('a', encoding='utf8').write('ERROR connection timeout while opening a database session for test request_id=smoke123\n')"
docker compose --profile files logs --tail 10 collector
```

В журнале ищите `smoke123`. Проверяйте поступление через несколько секунд. При отсутствии данных проверьте права, время снимка и статус очереди. Небольшой файл может ожидать накопления 64 байт для идентификации. Файлы с одинаковым началом могут ошибочно совпасть.

Сборщик читает одну строку UTF-8 как событие, только `*.log` на верхнем уровне. Начинает с начала, хранит позицию и дисковую очередь в томе positions. Первая загрузка старого файла может повторно внести исторические ошибки с текущим временем. В режиме plain text исходная дата не разбирается, используется время наблюдения. Многострочные трассы и JSON требуют парсера на источнике. Длинные строки могут разбиваться. В первых 128 символах ищется уровень, иначе используется INFO. Для разных сервисов настройте отдельные receivers с собственными путями и resource service.name.

## HTTP JSON

Приложение или агент отправляет один объект или массив из 1–1000 объектов. Рабочий пример из корня установки использует стандартную библиотеку Python и локальный файл настроек.

```python
from pathlib import Path
import json
from urllib.request import Request, urlopen

config = dict(line.split("=", 1) for line in Path(".env").read_text().splitlines()
              if "=" in line and not line.startswith("#"))
event = {
    "service": "orders",
    "level": "ERROR",
    "message": "Database connection timeout",
    "metadata": {"trace_id": "abc123"}
}
req = Request("http://127.0.0.1:" + config["WEB_PORT"] + "/api/v1/logs",
              data=json.dumps(event).encode(),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer " + config["INGEST_TOKEN"]})
with urlopen(req, timeout=10) as response:
    print(response.status)
```

Вынесенному агенту передавайте только INGEST_TOKEN через хранилище секретов. Не копируйте ему весь .env. Время timestamp опционально, передавайте ISO 8601 с часовым поясом. Уровни INFO, WARN, ERROR, CRITICAL. Допустимы 1–60 букв ASCII, цифр и символов . _ - в service. Сообщение до 4096 символов. metadata содержит до 24 строковых пар.

## Существующий OpenTelemetry Collector

Для [экспортёра OTLP HTTP](https://github.com/open-telemetry/opentelemetry-collector/tree/v0.123.0/exporter/otlphttpexporter) добавьте следующий фрагмент, затем включите `otlphttp/logvision` в exporters вашего logs pipeline. Задайте адрес вашего защищённого прокси и ключ через переменную окружения.

```yaml
exporters:
  otlphttp/logvision:
    logs_endpoint: https://logs.example.org/v1/logs
    encoding: json
    compression: none
    headers:
      Authorization: "Bearer ${env:INGEST_TOKEN}"
```

Реализовано подмножество [OTLP](https://opentelemetry.io/docs/specs/otlp/). Только несжатый JSON, body.stringValue, не более 2 МиБ и 1000 записей. Нет gRPC, protobuf, приёма метрик и span. Имена service.name нормализуются до 60 символов, по умолчанию unknown. Сохраняются host.name и traceId, остальные произвольные атрибуты отбрасываются. Время берётся из timeUnixNano, затем observedTimeUnixNano, затем из часов сервера. Номера severity 1–12, 13–16, 17–20 и 21–24 соответствуют четырём уровням по возрастанию.

| Ответ | Действие отправителя |
|---|---|
| 200 OTLP или 202 JSON | Пакет принят в очередь. Не повторять |
| 401 | Проверить токен |
| 400, 413, 415, 422 | Исправить формат или размер. Ошибка одной записи отклоняет весь пакет |
| 429 | Снизить частоту и повторить с задержкой и случайным разбросом |
| 503 или сеть недоступна | Учесть Retry-After и повторить с задержкой. При неопределённом исходе возможны дубли |

Отправитель должен контролировать ошибки экспорта. Переполнение очереди, сбой между чтением и выгрузкой и постоянные ошибки формата могут привести к потерям. Не используйте LogVision как единственный архив.

Не меняйте fingerprint_size на рабочей установке без плана повторной загрузки. Изменение идентификатора файла может привести к повторной обработке старых строк.
