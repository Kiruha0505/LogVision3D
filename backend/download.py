"""Загрузка закреплённой ревизии SBERT при первой сборке."""

import hashlib
import time
import urllib.request
from pathlib import Path

REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
BASE = f"https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/{REVISION}/"
DIR = Path(__file__).parent / "model"
HASHES = {
    "tokenizer.json": "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
    "onnx/model_quint8_avx2.onnx": "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
}


def download(name):
    target = DIR / Path(name).name
    if (
        target.is_file()
        and hashlib.sha256(target.read_bytes()).hexdigest() == HASHES[name]
    ):
        return
    for attempt in range(4):
        try:
            print("Downloading", name, flush=True)
            with urllib.request.urlopen(
                BASE + name + "?download=true", timeout=90
            ) as response:
                data = response.read()
                if hashlib.sha256(data).hexdigest() != HASHES[name]:
                    raise ValueError("SBERT checksum mismatch")
                print(len(data), hashlib.sha256(data).hexdigest(), flush=True)
                target.write_bytes(data)
                return
        except Exception as exc:
            if attempt == 3:
                raise
            print(type(exc).__name__, flush=True)
            time.sleep(2**attempt)


if __name__ == "__main__":
    DIR.mkdir(exist_ok=True)
    for file in ("tokenizer.json", "onnx/model_quint8_avx2.onnx"):
        download(file)
