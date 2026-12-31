from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from uuid import UUID
from fastapi.testclient import TestClient

import pytest
import wave

from api import router
from roles.learner import voice


STT = "/api/voice/stt"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(router.app.dependency_overrides, router.clerk_guard, lambda: SimpleNamespace(decoded={"sub": "me"}))
    monkeypatch.setenv("VNPT_STT_ACCESS_TOKEN", "Bearer test")
    monkeypatch.setenv("VNPT_STT_TOKEN_ID", "id")
    monkeypatch.setenv("VNPT_STT_TOKEN_KEY", "key")
    monkeypatch.setattr(voice.requests, "post", lambda *a, **kw: pytest.fail("Unexpected VNPT request"))
    with TestClient(router.app) as http:
        yield http


def recording(seconds=1):
    data = BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(b"\x00\x00" * 16000 * seconds)
    return data.getvalue()


def test_stt_returns_first_alternative_of_each_segment(client, monkeypatch):
    audio = recording()

    def post(url, **kwargs):
        assert url == "https://api.idg.vnpt.vn/stt-service/v1/grpc/standard"
        assert kwargs["headers"] == {"Token-id": "id", "Token-key": "key", "Authorization": "Bearer test"}
        assert kwargs["files"] == {"audioFile": ("audio.wav", audio, "audio/wav")}
        assert UUID(kwargs["data"]["clientSession"])
        assert not kwargs["allow_redirects"] and kwargs["timeout"]
        results = [
            {"alternatives": [{"transcript": "Em đã "}, {"transcript": "Sai"}]},
            {"alternatives": [{"transcript": " tính nhầm."}]},
        ]
        return SimpleNamespace(status_code=200, json=lambda: {"message": "IDG-00000000", "object": {"results": results}})

    monkeypatch.setattr(voice.requests, "post", post)
    response = client.post(STT, files={"audio": ("student.wav", audio)})
    assert response.status_code == 200
    assert response.json() == {"transcript": "Em đã tính nhầm."}


def test_stt_rejects_invalid_recordings_before_upload(client, monkeypatch):
    assert client.post(STT, files={"audio": ("x.wav", b"invalid")}).status_code == 415
    assert client.post(STT, files={"audio": recording(31)}).status_code == 422
    assert client.post(STT, files={"audio": recording()[:-20]}).status_code == 422
    monkeypatch.delenv("VNPT_STT_TOKEN_KEY")
    assert client.post(STT, files={"audio": recording()}).status_code == 503
    monkeypatch.setattr(voice, "MAX_AUDIO_BYTES", 20)
    assert client.post(STT, files={"audio": recording()}).status_code == 413


@pytest.mark.parametrize("payload,status", [
    ({"message": "IDG-00000000", "object": {"results": []}}, 422),
    ({"message": "IDG-00000000", "object": {}}, 502),
    ({"message": "upstream-secret"}, 502),
    (None, 504),
])
def test_stt_upstream_errors_are_safe(client, monkeypatch, payload, status):
    def post(*args, **kwargs):
        if payload is None:
            raise voice.requests.Timeout("upstream-secret")
        return SimpleNamespace(status_code=200, json=lambda: payload)

    monkeypatch.setattr(voice.requests, "post", post)
    response = client.post(STT, files={"audio": recording()})
    assert response.status_code == status
    assert "upstream-secret" not in response.text


def test_stt_requires_login(client, monkeypatch):
    monkeypatch.delitem(router.app.dependency_overrides, router.clerk_guard)
    assert client.post(STT, files={"audio": recording()}).status_code in (401, 403)
