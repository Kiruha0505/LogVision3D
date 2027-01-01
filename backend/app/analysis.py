"""Кластеризация уникальных шаблонов. Частота учитывается при оценке инцидента."""

import os
import re
import time
from pathlib import Path

import numpy as np
from sklearn.cluster import HDBSCAN
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.manifold import TSNE
from sklearn.metrics import adjusted_rand_score, silhouette_score


def inference_threads(cpu_max=Path("/sys/fs/cgroup/cpu.max")):
    """Respect CPU affinity and the cgroup v2 quota, up to four CPU threads."""
    limit = min(4, os.process_cpu_count() or 1)
    try:
        quota, period = cpu_max.read_text(encoding="ascii").split()
        if quota != "max":
            limit = min(limit, max(1, int(quota) // int(period)))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    return limit


class Encoder:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Padding, Tokenizer, Truncation

        directory = Path(__file__).resolve().parents[1] / "model"
        tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        tokenizer.truncation = Truncation(max_length=128)
        tokenizer.padding = Padding(pad_id=1, pad_token="<pad>")
        self.tokenizer = tokenizer.compile()
        options = ort.SessionOptions()
        options.intra_op_num_threads = inference_threads()
        self.model = ort.InferenceSession(
            str(directory / "model_quint8_avx2.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )

    def encode(self, texts):
        output = []
        for offset in range(0, len(texts), 32):
            records = self.tokenizer.encode_batch(texts[offset : offset + 32])
            inputs = {
                k: np.array([getattr(t, attr) for t in records], dtype=np.int64)
                for k, attr in (
                    ("input_ids", "ids"),
                    ("attention_mask", "attention_mask"),
                    ("token_type_ids", "type_ids"),
                )
            }
            hidden = self.model.run(
                None, {i.name: inputs[i.name] for i in self.model.get_inputs()}
            )[0]
            # Mean pooling без padding и нормализация для косинусного сходства.
            vectors = (hidden * inputs["attention_mask"][:, :, None]).sum(axis=1)
            vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-10)
            output.extend(vectors)
        return np.array(output, dtype=np.float32).reshape(-1, 384)


def layout(vectors, perplexity=6):
    n = len(vectors)
    if n < 5:
        return np.eye(4, 3)[:n]
    xyz = TSNE(
        n_components=3,
        init="pca",
        learning_rate=5,
        early_exaggeration=2,
        perplexity=min(perplexity, (n - 1) / 3),
        max_iter=650,
        random_state=42,
        method="exact" if n < 150 else "barnes_hut",
    ).fit_transform(vectors)
    xyz -= xyz.mean(axis=0)
    return xyz / max(float(np.max(np.linalg.norm(xyz, axis=1))), 0.001)


def classify(vectors, projected=False, cluster_size=4, similarity=0.44):
    if len(vectors) < cluster_size:
        return np.full(len(vectors), -1, dtype=int)
    labels = HDBSCAN(
        min_cluster_size=cluster_size,
        min_samples=3,
        allow_single_cluster=len(vectors) < 8,
        metric="euclidean",
        copy=True,
    ).fit_predict(vectors)
    if not projected:
        # Не принуждаем непохожие сообщения образовывать общий кластер.
        similarities = vectors @ vectors.T
        np.fill_diagonal(similarities, -1)
        labels[similarities.max(axis=1) < similarity] = -1
    return labels


def evaluate(labels, vectors, duration, truth=None):
    keep = labels >= 0
    count = len(set(labels[keep]))
    score = None
    if 1 < count < int(keep.sum()):
        score = round(
            float(silhouette_score(vectors[keep], labels[keep], metric="cosine")), 3
        )
    return {
        "clusters": count,
        "noise": int((~keep).sum()),
        "silhouette": score,
        "ms": round(duration * 1000, 2),
        "ari": round(adjusted_rand_score(truth, labels), 3)
        if truth is not None
        else None,
    }


def compare(vectors, truth=None, *, cluster_size=4, similarity=0.44, perplexity=6):
    begin = time.perf_counter()
    semantic = classify(vectors, cluster_size=cluster_size, similarity=similarity)
    first = time.perf_counter()
    xyz = layout(vectors,perplexity)
    second = time.perf_counter()
    projected = classify(xyz, True,cluster_size)
    end = time.perf_counter()
    return (
        xyz,
        {"semantic": semantic, "projected": projected},
        {
            "semantic": evaluate(semantic, vectors, first - begin, truth),
            "projected": evaluate(projected, vectors, end - second, truth),
            "projection_ms": round((second - first) * 1000, 2),
            "templates": len(vectors),
        },
    )


# Правила описывают уже найденные группы. Они не участвуют в выборе кластера.
RULES = [
    (
        r"no space left on device|disk (?:is )?full|enospc|нет места на устройстве|недостаточно места на диске",
        "Недостаточно места на диске",
        "Проверьте свободное место и доступные inode на томе сервиса. Сравните рост журналов и данных.",
    ),
    (
        r"could not resolve host|name or service not known|dns (?:lookup|resolution|name resolution) failed|dns server did not resolve|сервер dns не наш[её]л|не найдено в dns|enotfound|ошибка разрешения имени|не удалось разрешить имя",
        "Ошибка DNS",
        "Проверьте имя узла и ответ DNS из окружения сервиса. Сравните с адресом в конфигурации.",
    ),
    (
        r"certificate (?:has )?expired|certificate_expired|ист[её]к срок действия сертификата|сертификат просрочен",
        "Истёк срок сертификата",
        "Сверьте время на узлах и сроки действия сертификатов всей цепочки на проблемном адресе.",
    ),
    (
        r"deadlock (?:detected|found)|обнаружена взаимная блокировка",
        "Взаимная блокировка транзакций",
        "Найдите пару конфликтующих транзакций в журнале СУБД. Сравните порядок захвата блокировок.",
    ),
    (
        r"pool.{0,30}(?:exhaust|full)|исчерпан.{0,25}пул|no free connections",
        "Исчерпан пул соединений",
        "Сравните число занятых соединений с лимитом пула. Проверьте длительные запросы и возврат соединений в пул.",
    ),
    (
        r"connection refused|отказ подключения|отказано в подключении|econnrefused",
        "Отказ в подключении",
        "Проверьте адрес и порт зависимости, доступность процесса и его перезапуски в начале интервала.",
    ),
    (
        r"(?:redis|cache|к[еэ]ш).{0,35}(?:timeout|timed out|задерж|медлен)|тайм.?аут.{0,25}redis",
        "Тайм-аут кеша",
        "Сравните длительность операций с тайм-аутом клиента. Для Redis проверьте очередь и медленные команды.",
    ),
    (
        r"upstream.{0,25}(?:timed out|timeout)|сервис не ответил вовремя|gateway timeout|http 504",
        "Тайм-аут сервиса",
        "Откройте трассировку и сравните время ожидания шлюза с длительностью запроса к зависимому сервису.",
    ),
    (
        r"invalid session|неверн.{0,15}токен|сесси.{0,15}истек|session expired",
        "Недействительный сеанс",
        "Проверьте срок действия сеанса и время на серверах. Сравните с последней ротацией ключей.",
    ),
    (
        r"transaction failed|транзакц.{0,12}отклон",
        "Сбой транзакции",
        "Сверьте статус операции по идентификатору запроса и проверьте причину отказа перед повтором.",
    ),
    (
        r"unable to read cache|к[еэ]ш не отвечает|cache read failed",
        "Ошибка чтения кеша",
        "Проверьте доступность кеша из затронутого сервиса и сравните ошибки чтения с ошибками записи.",
    ),
    (
        r"postgres|подключени.{0,20}(?:бд|базе)|database|connection pool",
        "Соединения с БД",
        "Проверьте занятые соединения с БД и долгие транзакции. Сравните размер пула с лимитом подключений.",
    ),
    (
        r"payment|плат[её]ж|оплат|банк",
        "Сбой платежей",
        "Проверьте время ответа платёжного шлюза и статусы транзакций перед повторным списанием.",
    ),
    (
        r"jwt|login|авторизац",
        "Ошибки авторизации",
        "Проверьте срок действия JWT, настройки проверки подписи и синхронизацию часов.",
    ),
    (
        r"redis|cache|к[еэ]ш",
        "Ошибки кеша",
        "Сравните ошибки кеша по сервисам. Если используется Redis, проверьте время ответов и медленные команды.",
    ),
    (
        r"out of memory|memory (?:exhausted|limit exceeded|leak)|heap (?:space|memory)|oomkill|(?:нехватка|недостаточно|лимит|утечка) памяти|память.{0,20}заканчивается|исчерпан.{0,15}памят",
        "Нехватка памяти",
        "Проверьте динамику потребления памяти и паузы сборщика мусора. Для проверки утечки сравните снимки кучи.",
    ),
    (
        (r"too many (?:api )?requests|rate limit|http 429|перегруз|лимит.{0,15}запрос"
        r"|слишком много запросов|api.{0,30}(?:overload|throttl)"),
        "Перегрузка API",
        "Сопоставьте частоту запросов и лимиты API. Проверьте долю ответов HTTP 429.",
    ),
    (
        r"smtp|mail|почт",
        "Доставка писем",
        "Проверьте очередь отправки, доступность SMTP и долю повторных попыток.",
    ),
    (
        r"warehouse|склад|остатк",
        "Остатки на складе",
        "Сверьте остатки и резервы между сервисами заказов и склада.",
    ),
]


def describe(texts):
    cleaned = [
        re.sub(r"(?i)\b(?:shard|replica|pod|partition|node|instance)[ :=_-]+\d+\b", " ", text)
        for text in texts
    ]
    try:
        tf = TfidfVectorizer(stop_words="english", token_pattern=r"(?u)\b\w{3,}\b")
        weights = np.asarray(tf.fit_transform(cleaned).mean(axis=0)).ravel()
        terms = tf.get_feature_names_out()
        words = [
            {"word": str(terms[i]), "weight": round(float(weights[i]), 3)}
            for i in weights.argsort()[::-1][:12]
        ]
    except ValueError:
        words = []
    matches = [
        sum(bool(re.search(pat, text, re.IGNORECASE)) for text in texts)
        for pat, _, _ in RULES
    ]
    matched = max(matches)
    specific = matched > len(texts) / 2
    if specific:
        _, title, hint = RULES[int(np.argmax(matches))]
    else:
        title = " · ".join(w["word"] for w in words[:3]) or "Неопознанная группа"
        hint = "Сравните первые события группы, проверьте общие зависимости и трассировки запросов."
    return {
        "title": title,
        "hint": hint,
        "words": words,
        "explanation": {
            "method": "rule" if specific else "keywords",
            "matched": matched if specific else 0,
            "templates": len(texts),
        },
    }


if __name__ == "__main__":
    from .generator import RARE, TOPICS

    pairs = [(text, i) for i, t in enumerate(TOPICS.values()) for text in t[3]]
    pairs.extend((text, -1) for text in RARE)
    x = Encoder().encode([t for t, _ in pairs])
    _, results, scores = compare(x, [i for _, i in pairs])
    print(scores)
    for k, labels in results.items():
        print(k, [labels[i : i + 8].tolist() for i in range(0, len(pairs), 8)])
