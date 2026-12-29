from __future__ import annotations

import datetime as dt
import json
from typing import Any

from ..config import DATA_DIR, TTS_DIALECT, TTS_MODEL, TTS_SPEAKER, TTS_SPACE

VOICES_FILE = DATA_DIR / "voices.json"
LICENSE = "CC BY-NC 4.0"

# 模型 /when_model_selected 回傳的中文標籤；Space 連不上時作為備援。
DIALECT_LABELS = {
    "sixian": "四縣",
    "hailu": "海陸",
    "dapu": "大埔",
    "raoping": "饒平",
    "zhaoan": "詔安",
    "nansixian": "南四縣",
}


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")


def _attribution(model: str, speaker: str, label: str) -> str:
    return f"VoxHakka／FormoSpeech {model}（{speaker}，{label}）"


def _enum_values(endpoint: dict[str, Any], key: str) -> list[str]:
    for parameter in endpoint.get("parameters", []):
        if parameter.get("parameter_name") == key or parameter.get("label") == key:
            schema = parameter.get("type", {})
            values = schema.get("enum") if isinstance(schema, dict) else None
            return [str(value) for value in values or []]
    return []


def list_model_voices() -> dict[str, Any]:
    """直接向 VoxHakka Space 查詢模型提供的所有腔調與語者。"""
    from gradio_client import Client

    client = Client(TTS_SPACE, verbose=False)
    api = client.view_api(return_format="dict")
    endpoint = api.get("named_endpoints", {}).get("/text_to_speech", {})
    dialects = _enum_values(endpoint, "dialect")
    speakers = _enum_values(endpoint, "speaker")
    models = _enum_values(endpoint, "model_id")
    model = TTS_MODEL if TTS_MODEL in models else (models[0] if models else TTS_MODEL)

    dialect_labels = dict(DIALECT_LABELS)
    speaker_details: dict[str, str] = {}
    try:
        speaker_update, dialect_update, _ = client.predict(model, api_name="/when_model_selected")
        for choice in (dialect_update or {}).get("choices") or []:
            if isinstance(choice, (list, tuple)) and len(choice) == 2:
                dialect_labels[str(choice[1])] = str(choice[0])
        for choice in (speaker_update or {}).get("choices") or []:
            if isinstance(choice, (list, tuple)) and len(choice) == 2:
                speaker_details[str(choice[1])] = str(choice[0])
    except Exception:
        # 查詢標籤失敗時仍以 /text_to_speech 的列舉為準。
        pass

    default_speaker = TTS_SPEAKER if (not speakers or TTS_SPEAKER in speakers) else (speakers[0] if speakers else TTS_SPEAKER)
    default_dialect = TTS_DIALECT if (not dialects or TTS_DIALECT in dialects) else (dialects[0] if dialects else TTS_DIALECT)

    return {
        "space": TTS_SPACE,
        "model": model,
        "synced_at": _now_iso(),
        "default_dialect": default_dialect,
        "default_speaker": default_speaker,
        "license": LICENSE,
        "dialects": [
            {
                "id": code,
                "label": dialect_labels.get(code, code),
                "speaker": default_speaker,
                "attribution": _attribution(model, default_speaker, dialect_labels.get(code, code)),
                "license": LICENSE,
                "commercial_use": False,
            }
            for code in dialects
        ],
        "speakers": [
            {
                "id": name,
                "label": name,
                "detail": speaker_details.get(name, ""),
            }
            for name in speakers
        ],
    }


def _fallback_voices() -> dict[str, Any]:
    speakers = [TTS_SPEAKER]
    return {
        "space": TTS_SPACE,
        "model": TTS_MODEL,
        "synced_at": None,
        "default_dialect": TTS_DIALECT,
        "default_speaker": TTS_SPEAKER,
        "license": LICENSE,
        "dialects": [
            {
                "id": code,
                "label": label,
                "speaker": TTS_SPEAKER,
                "attribution": _attribution(TTS_MODEL, TTS_SPEAKER, label),
                "license": LICENSE,
                "commercial_use": False,
            }
            for code, label in DIALECT_LABELS.items()
        ],
        "speakers": [{"id": name, "label": name, "detail": ""} for name in speakers],
    }


def save_voices(payload: dict[str, Any]) -> None:
    VOICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    VOICES_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_voices() -> dict[str, Any]:
    if VOICES_FILE.exists():
        return json.loads(VOICES_FILE.read_text(encoding="utf-8"))
    try:
        payload = list_model_voices()
        save_voices(payload)
        return payload
    except Exception:
        return _fallback_voices()


def resolve_voice(dialect: str | None = None, speaker: str | None = None) -> dict[str, str]:
    voices = load_voices()
    wanted_dialect = (dialect or voices["default_dialect"]).strip()
    for item in voices.get("dialects", []):
        if item["id"] == wanted_dialect:
            chosen_speaker = (speaker or item.get("speaker") or voices["default_speaker"]).strip()
            label = item["label"]
            model = voices.get("model", TTS_MODEL)
            return {
                "dialect": wanted_dialect,
                "label": label,
                "speaker": chosen_speaker,
                "attribution": _attribution(model, chosen_speaker, label),
                "license": voices.get("license", LICENSE),
            }
    raise ValueError(f"不支援的客語腔調：{wanted_dialect}")
