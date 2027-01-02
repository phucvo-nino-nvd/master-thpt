from __future__ import annotations

from io import BytesIO
from uuid import uuid4
from fastapi import HTTPException, UploadFile

import os
import requests
import struct
import wave


STT_URL = "https://api.idg.vnpt.vn/stt-service/v1/grpc/standard"
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_AUDIO_SECONDS = 5 * 60


def transcribe(audio: UploadFile) -> str:
    if audio.size is not None and audio.size > MAX_AUDIO_BYTES:
        raise HTTPException(413, "File ghi âm vượt quá 10 MB.")

    data = audio.file.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "File ghi âm vượt quá 10 MB.")
    try:
        with wave.open(BytesIO(data)) as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                raise HTTPException(415, "Cần file WAV mono PCM 16-bit.")
            frames = wav.getnframes()
            if frames > MAX_AUDIO_SECONDS * wav.getframerate():
                raise HTTPException(422, "Đoạn ghi âm tối đa 5 phút.")
            pcm = wav.readframes(frames)
            if not frames or len(pcm) != frames * 2:
                raise HTTPException(422, "File ghi âm trống hoặc bị thiếu dữ liệu.")
            # Rebuild the WAV so optional metadata and trailing bytes stay local.
            clean = BytesIO()
            with wave.open(clean, "wb") as output:
                output.setparams(wav.getparams())
                output.writeframes(pcm)
            data = clean.getvalue()
    except (wave.Error, EOFError, struct.error, RuntimeError):
        raise HTTPException(415, "Cần file WAV mono PCM 16-bit.") from None

    token_id = os.getenv("VNPT_STT_TOKEN_ID", "").strip()
    token_key = os.getenv("VNPT_STT_TOKEN_KEY", "").strip()
    token = os.getenv("VNPT_STT_ACCESS_TOKEN", "").strip().removeprefix("Bearer ").strip()
    if not (token_id and token_key and token):
        raise HTTPException(503, "Chưa cấu hình VNPT STT.")

    try:
        response = requests.post(
            STT_URL,
            headers={"Token-id": token_id, "Token-key": token_key, "Authorization": f"Bearer {token}"},
            files={"audioFile": ("audio.wav", data, "audio/wav")},
            data={"clientSession": str(uuid4())},
            timeout=(5, 105),
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise ValueError
        body = response.json()
        if body["message"] != "IDG-00000000":
            raise ValueError
        results = body["object"]["results"]
        if not isinstance(results, list):
            raise ValueError
        parts = [result["alternatives"][0]["transcript"] for result in results]
        transcript = " ".join(part.strip() for part in parts if part.strip())
    except requests.Timeout:
        raise HTTPException(504, "VNPT STT phản hồi quá lâu. Em thử lại nhé.") from None
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise HTTPException(502, "Chưa chuyển được giọng nói thành văn bản.") from None

    if not transcript:
        raise HTTPException(422, "Chưa nghe rõ lời nói. Em thử ghi âm lại nhé.", headers={"X-STT-Result": "no-speech"})
    return transcript
