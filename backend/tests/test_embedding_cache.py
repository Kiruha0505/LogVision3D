from app.worker import embedding_prefix


def test_cache_namespace_tracks_model_and_inference_stack(tmp_path):
    model = tmp_path / "model_quint8_avx2.onnx"
    tokenizer = tmp_path / "tokenizer.json"
    model.write_bytes(b"model")
    tokenizer.write_bytes(b"tokenizer")
    version = embedding_prefix(tmp_path, "1.24.4", "1.0.1")
    assert version == embedding_prefix(tmp_path, "1.24.4", "1.0.1")
    assert version != embedding_prefix(tmp_path, "1.23.2", "1.0.1")
    assert version != embedding_prefix(tmp_path, "1.24.4", "0.22.1")
    model.write_bytes(b"changed")
    assert version != embedding_prefix(tmp_path, "1.24.4", "1.0.1")
    model.write_bytes(b"model")
    tokenizer.write_bytes(b"changed")
    assert version != embedding_prefix(tmp_path, "1.24.4", "1.0.1")


def test_inference_threads(tmp_path, monkeypatch):
    from app.analysis import inference_threads

    path = tmp_path / "cpu.max"
    monkeypatch.setattr("os.process_cpu_count", lambda: 16)
    assert inference_threads(path) == 4
    for setting, expected in (("max 100000", 4), ("200000 100000", 2),
                              ("50000 100000", 1), ("bad", 4), ("400000 100000", 4)):
        path.write_text(setting)
        assert inference_threads(path) == expected
    monkeypatch.setattr("os.process_cpu_count", lambda: 1)
    assert inference_threads(path) == 1
