from __future__ import annotations

from pathlib import Path
from dotenv import load_dotenv
from langchain_openrouter import ChatOpenRouter

import json
import os
import unicodedata
import yaml


BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR.parent / ".env")
CONFIG = yaml.safe_load((BACKEND_DIR / "config.yaml").read_text(encoding="utf-8"))

if CONFIG["providers"]["chat"] not in ("openrouter", "smartbot"):
    raise ValueError("config.yaml: providers.chat must be openrouter or smartbot")
if CONFIG["providers"]["ocr"] not in ("datalab", "smartreader"):
    raise ValueError("config.yaml: providers.ocr must be datalab or smartreader")

tracing = CONFIG["langsmith"]["tracing"] is True and bool(os.getenv("LANGSMITH_API_KEY", "").strip())
os.environ["LANGSMITH_TRACING"] = os.environ["LANGSMITH_TRACING_V2"] = str(tracing).lower()
os.environ["LANGSMITH_ENDPOINT"] = CONFIG["langsmith"]["endpoint"]
os.environ["LANGSMITH_PROJECT"] = CONFIG["langsmith"]["project"]

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = CONFIG["openrouter"]["base_url"].rstrip("/")


def vnpt_headers(service: str) -> dict[str, str]:
    token_id = os.getenv(f"VNPT_{service}_TOKEN_ID", "").strip()
    token_key = os.getenv(f"VNPT_{service}_TOKEN_KEY", "").strip()
    token = os.getenv(f"VNPT_{service}_ACCESS_TOKEN", "").strip().removeprefix("Bearer ").strip()
    if not (token_id and token_key and token):
        return {}
    return {"Token-id": token_id, "Token-key": token_key, "Authorization": f"Bearer {token}"}


def normalized(text: str) -> str:
    lowered = text.casefold().replace("đ", "d")

    return "".join(
        char
        for char in unicodedata.normalize("NFD", lowered)
        if not unicodedata.combining(char)
    )


def load_json(path: Path):
    """Load a JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: object) -> None:
    """Write formatted UTF-8 JSON, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def chat_model(model: str, *, ignore_providers: tuple[str, ...] = (), **kwargs) -> ChatOpenRouter:
    """Build an OpenRouter chat model. Call lazily, never at import time."""
    if not OPENROUTER_API_KEY or not OPENROUTER_BASE_URL:
        raise RuntimeError("OPENROUTER_API_KEY and openrouter.base_url are required")

    return ChatOpenRouter(
        model=model,
        api_key=OPENROUTER_API_KEY,
        base_url=OPENROUTER_BASE_URL,
        temperature=0,
        max_retries=0,
        openrouter_provider={"require_parameters": True, "ignore": [*CONFIG["openrouter"]["ignore_providers"], *ignore_providers]},
        **kwargs,
    )
