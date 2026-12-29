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

# VoxHakka Space app.py 的 gr.Examples 官方示範配對（依優先順序）。
OFFICIAL_EXAMPLES: dict[str, tuple[str, ...]] = {
    "sixian": ("戴君儒", "江芮敏"),
    "hailu": ("戴君儒",),
    "dapu": ("宋涵葳",),
    "raoping": ("江芮敏",),
    "zhaoan": ("洪藝晅",),
    "nansixian": ("江芮敏",),
}

# 依模型 speaker_mapping 的地區擴充；南四縣沿用苗栗（模型無屏東語者）。
# 四縣額外納入桃園，其餘新竹語者留給海陸，僅保留官方示範的戴君儒。
DIALECT_REGIONS: dict[str, tuple[str, ...]] = {
    "sixian": ("苗栗", "桃園"),
    "hailu": ("新竹",),
    "dapu": ("東勢",),
    "raoping": ("苗栗",),
    "zhaoan": ("雲林",),
    "nansixian": ("苗栗",),
}


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")


def _attribution(model: str, speaker: str, label: str) -> str:
    return f"VoxHakka／FormoSpeech {model}（{speaker}，{label}）"


def _parse_detail(detail: str) -> tuple[str, str]:
    """把 'Zhu / 男 / 苗栗' 拆成 (性別, 地區)。"""
    parts = [part.strip() for part in detail.split("/")]
    gender = parts[1] if len(parts) > 1 else ""
    region = parts[2] if len(parts) > 2 else ""
    return gender, region


def _speaker_entry(name: str, detail: str, recommended: bool = False) -> dict[str, Any]:
    gender, region = _parse_detail(detail)
    return {
        "id": name,
        "label": name,
        "detail": detail,
        "gender": gender,
        "region": region,
        "recommended": recommended,
    }


def _allowed_speakers(
    dialect: str,
    all_speakers: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """官方示範優先，再補上同地區語者。"""
    official = OFFICIAL_EXAMPLES.get(dialect, ())
    regions = DIALECT_REGIONS.get(dialect, ())
    by_id = {item["id"]: item for item in all_speakers}
    chosen_ids: list[str] = [name for name in official if name in by_id]
    for item in all_speakers:
        if item["id"] not in chosen_ids and item.get("region") in regions:
            chosen_ids.append(item["id"])
    return [
        _speaker_entry(name, by_id[name].get("detail", ""), recommended=name in official)
        for name in chosen_ids
    ]


def _enum_values(endpoint: dict[str, Any], key: str) -> list[str]:
    for parameter in endpoint.get("parameters", []):
        if parameter.get("parameter_name") == key or parameter.get("label") == key:
            schema = parameter.get("type", {})
            values = schema.get("enum") if isinstance(schema, dict) else None
            return [str(value) for value in values or []]
    return []


def _build_voices_payload(
    dialects: list[str],
    speaker_names: list[str],
    dialect_labels: dict[str, str],
    speaker_details: dict[str, str],
    model: str,
) -> dict[str, Any]:
    all_speakers = [
        _speaker_entry(name, speaker_details.get(name, "")) for name in speaker_names
    ]
    default_dialect = TTS_DIALECT if (not dialects or TTS_DIALECT in dialects) else dialects[0]
    default_speaker = TTS_SPEAKER if (not speaker_names or TTS_SPEAKER in speaker_names) else speaker_names[0]

    dialect_items: list[dict[str, Any]] = []
    for code in dialects:
        label = dialect_labels.get(code, code)
        allowed = _allowed_speakers(code, all_speakers)
        official = OFFICIAL_EXAMPLES.get(code, ())
        default_for_dialect = next(
            (name for name in official if any(item["id"] == name for item in allowed)),
            allowed[0]["id"] if allowed else default_speaker,
        )
        dialect_items.append(
            {
                "id": code,
                "label": label,
                "speaker": default_for_dialect,
                "default_speaker": default_for_dialect,
                "speakers": allowed,
                "attribution": _attribution(model, default_for_dialect, label),
                "license": LICENSE,
                "commercial_use": False,
            }
        )

    return {
        "space": TTS_SPACE,
        "model": model,
        "synced_at": _now_iso(),
        "default_dialect": default_dialect,
        "default_speaker": default_speaker,
        "license": LICENSE,
        "dialects": dialect_items,
        "speakers": all_speakers,
    }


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

    return _build_voices_payload(dialects, speakers, dialect_labels, speaker_details, model)


def _fallback_voices() -> dict[str, Any]:
    return _build_voices_payload(
        list(DIALECT_LABELS),
        [TTS_SPEAKER],
        DIALECT_LABELS,
        {TTS_SPEAKER: "Song / 女 / 東勢"},
        TTS_MODEL,
    )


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
            allowed = [str(entry["id"]) for entry in item.get("speakers", [])]
            default = str(item.get("default_speaker") or item.get("speaker") or voices["default_speaker"])
            wanted_speaker = (speaker or "").strip()
            if not allowed:
                chosen_speaker = wanted_speaker or default
            elif wanted_speaker in allowed:
                chosen_speaker = wanted_speaker
            else:
                chosen_speaker = default if default in allowed else allowed[0]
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
