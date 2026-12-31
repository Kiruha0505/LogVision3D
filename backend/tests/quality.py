"""Offline bilingual regression set. Labels are only used for scoring."""

from itertools import combinations
import json

from app.analysis import Encoder, compare, describe
from app.generator import RARE, TOPICS

EXTRA = [
    [
        "No space left on device writing journal",
        "Нет места на устройстве для записи журнала",
        "Disk full while saving a file",
        "Недостаточно места на диске при сохранении файла",
        "Cannot write to disk because it is full",
        "Свободное место на диске закончилось",
        "Disk is full, write rejected",
        "Не удалось записать файл, диск заполнен",
    ],
    [
        "DNS lookup failed for upstream host",
        "Ошибка разрешения имени сервиса",
        "Could not resolve host address",
        "Не удалось разрешить имя узла",
        "DNS server did not resolve hostname",
        "Сервер DNS не нашёл адрес хоста",
        "DNS name resolution failed",
        "Имя сервера не найдено в DNS",
    ],
    [
        "TLS certificate has expired",
        "Истёк срок действия сертификата TLS",
        "Server certificate expired yesterday",
        "Сертификат просрочен на сервере",
        "Expired TLS certificate rejected",
        "Срок действия сертификата истек",
        "Certificate expired during TLS handshake",
        "Соединение TLS отклонено из-за просроченного сертификата",
    ],
    [
        "Transaction rolled back after deadlock detected",
        "Обнаружена взаимная блокировка транзакций",
        "Database deadlock found during update",
        "Взаимная блокировка при обновлении таблицы",
        "Deadlock detected on two database transactions",
        "Транзакция отменена из-за взаимной блокировки",
        "Deadlock found when trying to get lock",
        "Обнаружена взаимная блокировка при захвате строки",
    ],
]


def pair_metrics(truth, predicted):
    # Unrelated outliers never count as a matching pair.
    correct = grouped = relevant = 0
    for i, j in combinations(range(len(truth)), 2):
        same = truth[i] >= 0 and truth[i] == truth[j]
        together = predicted[i] >= 0 and predicted[i] == predicted[j]
        correct += int(same and together)
        grouped += int(together)
        relevant += int(same)
    return {
        "precision": round(correct / grouped, 3) if grouped else None,
        "recall": round(correct / relevant, 3) if relevant else None,
    }


def run(model, topics, other):
    examples = [(s, i) for i, strings in enumerate(topics) for s in strings]
    examples.extend((s, -1) for s in other)
    texts, truth = zip(*examples)
    _, results, scores = compare(model.encode(list(texts)), truth)
    report = {}
    for mode, labels in results.items():
        groups = [
            describe([t for t, label in zip(texts, labels) if label == cluster])
            for cluster in sorted(set(labels) - {-1})
        ]
        report[mode] = {
            "ari": scores[mode]["ari"],
            **pair_metrics(truth, labels),
            "noise": scores[mode]["noise"],
            "titles": [g["title"] for g in groups],
        }
    return report


if __name__ == "__main__":
    model = Encoder()
    print(
        json.dumps(
            {
                "demo": run(model, [v[3] for v in TOPICS.values()], RARE),
                "extra": run(model, EXTRA, []),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
