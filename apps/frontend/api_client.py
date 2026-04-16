from __future__ import annotations

import os
from dataclasses import dataclass

import requests


@dataclass(frozen=True)
class ChatResult:
    reply: str
    model: str


def _backend_url() -> str:
    return os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")


def list_patients() -> list[dict]:
    url = f"{_backend_url()}/patients"
    resp = requests.get(url, timeout=10)
    resp.raise_for_status()
    return resp.json()


def send_chat_message(
    message: str,
    patient_id: str | None = None,
    history: list[dict] | None = None,
) -> ChatResult:
    url = f"{_backend_url()}/chat"
    resp = requests.post(
        url,
        json={"message": message, "patient_id": patient_id, "history": history or []},
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    return ChatResult(reply=data.get("reply", ""), model=data.get("model", ""))
