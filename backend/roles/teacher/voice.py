from __future__ import annotations

from urllib.parse import urlsplit
from fastapi import HTTPException

import requests

from common.utils import vnpt_headers


TTS_URL = "https://api.idg.vnpt.vn/tts-service/v2/grpc"
AUDIO_HOSTS = {"ic-smartvoice.vnpt.vn", "idg-obs.vnpt.vn"}


def synthesize(text: str) -> str:
    headers = vnpt_headers("TTS")
    if not headers:
        raise HTTPException(503, "Chưa cấu hình VNPT TTS.")

    try:
        response = requests.post(
            TTS_URL,
            headers=headers,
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
