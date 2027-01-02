from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from uuid import UUID
from fastapi.testclient import TestClient

import pytest
import requests
import wave

from api import router
from roles.learner import voice


STT = "/api/voice/stt"
TTS = "/api/voice/tts"


@pytest.fixture
def client(database_paths, monkeypatch):
    monkeypatch.setitem(router.app.dependency_overrides, router.clerk_guard, lambda: SimpleNamespace(decoded={"sub": "me"}))
    monkeypatch.setenv("VNPT_STT_ACCESS_TOKEN", "Bearer test")
    monkeypatch.setenv("VNPT_STT_TOKEN_ID", "id")
    monkeypatch.setenv("VNPT_STT_TOKEN_KEY", "key")
    monkeypatch.setenv("VNPT_TTS_ACCESS_TOKEN", "tts-test")
    monkeypatch.setenv("VNPT_TTS_TOKEN_ID", "tts-id")
    monkeypatch.setenv("VNPT_TTS_TOKEN_KEY", "tts-key")
    monkeypatch.setattr(requests, "post", lambda *a, **kw: pytest.fail("Unexpected VNPT request"))
    with TestClient(router.app) as http:
        yield http


def recording(seconds=1):
    data = BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(b"\x00\x00" * 16000 * seconds)
    return data.getvalue()


@pytest.mark.parametrize("seconds", [1, 31, 300])
def test_stt_returns_first_alternative_of_each_segment(client, monkeypatch, seconds):
    audio = recording(seconds)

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


def test_stt_sends_only_pcm_without_wav_metadata_or_trailing_bytes(client, monkeypatch):
    audio = recording()
    metadata = b"LIST\x0c\x00\x00\x00INFOtestdata"
    size = (len(audio) - 8 + len(metadata)).to_bytes(4, "little")
    upload = audio[:4] + size + audio[8:36] + metadata + audio[36:] + b"extra"

    def post(url, **kwargs):
        assert kwargs["files"] == {"audioFile": ("audio.wav", audio, "audio/wav")}
        return SimpleNamespace(status_code=200, json=lambda: {"message": "IDG-00000000", "object": {"results": []}})

    monkeypatch.setattr(voice.requests, "post", post)
    response = client.post(STT, files={"audio": ("original.wav", upload)})
    assert response.headers["X-STT-Result"] == "no-speech"


def test_stt_rejects_invalid_recordings_before_upload(client, monkeypatch):
    assert client.post(STT, files={"audio": ("x.wav", b"invalid")}).status_code == 415
    response = client.post(STT, files={"audio": recording(301)})
    assert response.status_code == 422
    assert "5 phút" in response.json()["detail"]
    assert "X-STT-Result" not in response.headers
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
    if status == 422:
        assert response.headers["X-STT-Result"] == "no-speech"
    assert "upstream-secret" not in response.text


def test_voice_requires_login(client, monkeypatch):
    monkeypatch.delitem(router.app.dependency_overrides, router.clerk_guard)
    assert client.post(STT, files={"audio": recording()}).status_code in (401, 403)
    assert client.post(TTS, json={"text": "Chào em."}).status_code in (401, 403)


def test_tts_returns_audio_url(client, monkeypatch):
    link = "https://ic-smartvoice.vnpt.vn/audio/teacher.mp3"

    def post(url, **kwargs):
        assert url == "https://api.idg.vnpt.vn/tts-service/v2/grpc"
        assert kwargs["headers"] == {"Token-id": "tts-id", "Token-key": "tts-key", "Authorization": "Bearer tts-test"}
        assert kwargs["json"] == {"text": "Em nhớ đổi dấu nhé.", "text_split": False, "audio_format": "mp3"}
        assert not kwargs["allow_redirects"] and kwargs["timeout"]
        result = {"code": "success", "playlist": [{"audio_link": link}]}
        return SimpleNamespace(status_code=200, json=lambda: {"message": "IDG-00000000", "object": result})

    monkeypatch.setattr(requests, "post", post)
    response = client.post(TTS, json={"text": " Em nhớ đổi dấu nhé. "})
    assert response.status_code == 200
    assert response.json() == {"audio_url": link}


def test_tts_validates_before_synthesis(client, monkeypatch):
    for text in ("", " \n ", "x" * 5001):
        assert client.post(TTS, json={"text": text}).status_code == 422
    monkeypatch.delenv("VNPT_TTS_TOKEN_KEY")
    assert client.post(TTS, json={"text": "x" * 5000}).status_code == 503


@pytest.mark.parametrize("result,status", [
    ({"code": "error", "detail": "upstream-secret"}, 502),
    ({"code": "success", "playlist": []}, 502),
    ({"code": "success", "playlist": [{"audio_link": "https://ic-smartvoice.vnpt.vn.evil.test/upstream-secret"}]}, 502),
    (None, 504),
])
def test_tts_upstream_errors_are_safe(client, monkeypatch, result, status):
    def post(*args, **kwargs):
        if result is None:
            raise requests.Timeout("upstream-secret")
        return SimpleNamespace(status_code=200, json=lambda: {"message": "IDG-00000000", "object": result})

    monkeypatch.setattr(requests, "post", post)
    response = client.post(TTS, json={"text": "Chào em."})
    assert response.status_code == status
    assert "upstream-secret" not in response.text
