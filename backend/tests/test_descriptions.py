import pytest
from app.analysis import describe


@pytest.mark.parametrize(
    "line, expected",
    [
        ("No space left on device", "Недостаточно места на диске"),
        ("Недостаточно места на диске", "Недостаточно места на диске"),
        ("Could not resolve host", "Ошибка DNS"),
        ("Ошибка разрешения имени сервиса", "Ошибка DNS"),
        ("Certificate has expired", "Истёк срок сертификата"),
        ("Сертификат просрочен", "Истёк срок сертификата"),
        ("Deadlock detected", "Взаимная блокировка транзакций"),
        ("Обнаружена взаимная блокировка", "Взаимная блокировка транзакций"),
        ("Database pool exhausted", "Исчерпан пул соединений"),
        ("Connection refused by upstream", "Отказ в подключении"),
        ("Сервис не ответил вовремя", "Тайм-аут сервиса"),
        ("Кеш не отвечает", "Ошибка чтения кеша"),
        ("Too many API requests per second", "Перегрузка API"),
        ("Слишком много запросов к API в секунду", "Перегрузка API"),
        ("Invalid session", "Недействительный сеанс"),
        ("Redis timeout", "Тайм-аут кеша"),
        ("Транзакция отклонена", "Сбой транзакции"),
    ],
)
def test_titles(line, expected):
    result = describe([line + " shard-" + str(i) for i in range(8)])
    assert result["title"] == expected
    assert result["explanation"] == {"method": "rule", "matched": 8, "templates": 8}


def test_unknown_and_mixed():
    result = describe(["API status nominal shard-08", "Connection refused shard-7"])
    assert result["explanation"]["method"] == "keywords"
    assert "shard" not in result["title"].lower()
    assert describe(["???"])["title"] == "Неопознанная группа"


def test_dns_failures_need_explicit_symptoms():
    assert describe(["DNS name resolution failed", "Сервер DNS не нашёл узел"])["title"] == "Ошибка DNS"
    for status in ("DNS server started", "memory usage stable"):
        assert describe([status])["explanation"]["method"] == "keywords"
