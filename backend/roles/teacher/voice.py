from __future__ import annotations

from urllib.parse import urlsplit
from fastapi import HTTPException

import os
import requests


TTS_URL = "https://api.idg.vnpt.vn/tts-service/v2/grpc"
AUDIO_HOSTS = {"ic-smartvoice.vnpt.vn", "idg-obs.vnpt.vn"}


def synthesize(text: str) -> str:
    token_id = os.getenv("VNPT_TTS_TOKEN_ID", "").strip()
    token_key = os.getenv("VNPT_TTS_TOKEN_KEY", "").strip()
    token = os.getenv("VNPT_TTS_ACCESS_TOKEN", "").strip().removeprefix("Bearer ").strip()
    if not (token_id and token_key and token):
        raise HTTPException(503, "Chưa cấu hình VNPT TTS.")

    try:
        response = requests.post(
            TTS_URL,
            headers={"Token-id": token_id, "Token-key": token_key, "Authorization": f"Bearer {token}"},
            json={"text": text.strip(), "text_split": False, "audio_format": "mp3"},
            timeout=(5, 60),
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise ValueError
        body = response.json()
        if body["message"] != "IDG-00000000" or body["object"]["code"] != "success":
            raise ValueError
        track, = body["object"]["playlist"]
        link = track["audio_link"]
        url = urlsplit(link)
        if url.scheme != "https" or url.netloc not in AUDIO_HOSTS or not url.path.strip("/"):
            raise ValueError
        return link
    except requests.Timeout:
        raise HTTPException(504, "VNPT TTS phản hồi quá lâu. Em thử lại nhé.") from None
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(502, "Chưa chuyển được văn bản thành giọng nói.") from None
