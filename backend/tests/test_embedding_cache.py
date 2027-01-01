from app.worker import embedding_prefix


def test_cache_namespace_tracks_model_and_inference_stack(tmp_path):
    model = tmp_path / "model_quint8_avx2.onnx"
    tokenizer = tmp_path / "tokenizer.json"
    model.write_bytes(b"model")
    tokenizer.write_bytes(b"tokenizer")
    version = embedding_prefix(tmp_path, "1.32.0", "1.0.1")
    assert version == embedding_prefix(tmp_path, "1.32.0", "1.0.1")
    assert version != embedding_prefix(tmp_path, "1.23.2", "1.0.1")
    assert version != embedding_prefix(tmp_path, "1.32.0", "0.22.1")
    model.write_bytes(b"changed")
    assert version != embedding_prefix(tmp_path, "1.32.0", "1.0.1")
    model.write_bytes(b"model")
    tokenizer.write_bytes(b"changed")
    assert version != embedding_prefix(tmp_path, "1.32.0", "1.0.1")
