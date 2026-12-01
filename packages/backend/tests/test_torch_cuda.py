"""Opt-in end-to-end test with the published weights and a real CUDA device."""

import os
import sys

import pytest
from fastapi.testclient import TestClient

from server.config import get_korean_ner_settings, get_settings
from server.main import app


@pytest.mark.skipif(os.getenv("PII_TEST_CUDA") != "1", reason="requires CUDA and model weights")
def test_torch_fp16_redaction_without_onnx(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPF_DEVICE", "cuda")
    monkeypatch.setenv("PII_INFERENCE_BACKEND", "torch")
    monkeypatch.setenv("KNER_PRELOAD", "1")
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    get_settings.cache_clear()
    get_korean_ner_settings.cache_clear()
    try:
        with TestClient(app) as client:
            assert client.get("/health").json()["providers"] == ["PyTorch CUDA FP16"]
            assert client.post("/warmup").json()["korean_ner_loaded"] is True
            response = client.post(
                "/redact", json={"text": "Email alice@example.com about the meeting."}
            )
            assert response.status_code == 200
            assert response.json()["redacted_text"] == "Email [OPF:PRIVATE_EMAIL] about the meeting."
    finally:
        get_settings.cache_clear()
        get_korean_ner_settings.cache_clear()
