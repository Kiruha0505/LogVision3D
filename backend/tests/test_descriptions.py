import pytest
from app.analysis import describe


@pytest.mark.parametrize(
    "line, expected",
    [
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
