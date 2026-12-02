"""Build the pre-rendered voice pack used by the static broadcast player.

The pack is intentionally made of short phrases and number fragments.  The
browser stitches them together with Web Audio, so the same pack can cover any
combination of crops, markets and daily prices without calling the TTS model at
runtime.

Examples
--------
List the inventory without synthesising anything::

    python -X utf8 scripts/build_voice_pack.py --dry-run

Generate the core phrases and numbers (names are reused from the existing
``data/tts_samples`` cache)::

    python -X utf8 scripts/build_voice_pack.py --categories core,numbers

Generate every phrase that the static demo broadcast needs::

    python -X utf8 scripts/build_voice_pack.py --from-broadcast frontend/public/data/broadcast.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import sys
import wave
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.config import DATA_DIR, FRONTEND_DIR  # noqa: E402
from backend.app.providers import tts_voxhakka  # noqa: E402
from backend.app.services.textnorm import normalize_tts_text  # noqa: E402

VOICE_DIR = FRONTEND_DIR / "public" / "voice"
CLIPS_DIR = VOICE_DIR / "clips"
MANIFEST_PATH = VOICE_DIR / "manifest.json"
MANIFEST_VERSION = 1

TAIPEI = dt.timezone(dt.timedelta(hours=8))

PUNCTUATION = "，。！？、；：…「」『』【】〔〕（）()[]{}!?,.;: \t\r\n"
SOLAR_TERMS = [
    "立春", "雨水", "驚蟄", "春分", "清明", "穀雨",
    "立夏", "小滿", "芒種", "夏至", "小暑", "大暑",
    "立秋", "處暑", "白露", "秋分", "寒露", "霜降",
    "立冬", "小雪", "大雪", "冬至", "小寒", "大寒",
]
ZODIAC = ["鼠", "牛", "虎", "兔", "龍", "蛇", "馬", "羊", "猴", "雞", "狗", "豬"]

CORE_PHRASES = [
    "各位鄉親大家好",
    "今晡日係",
    "行情日期",
    "今晡日無行情",
    "以上係今晡日个行情",
    "祝大家順心",
    "農曆",
    "正",
    "初",
    "廿",
    "卅",
    "閏",
    "冬",
    "臘",
    "這日係節氣",
    "上價",
    "中價",
    "下價",
    "平均價",
    "交易量",
    "元",
    "公斤",
    "度",
    "毫米",
    "比昨晡日",
    "起",
    "落",
    "持平",
    "無資料",
    "目前無氣象資料",
    "無昨日資料",
    "漲",
    "跌",
    "點",
    "負",
    "百分之",
    "到",
    "至",
    "月",
    "號",
    "拜",
    "年",
    "歲",
    "今天",
    "明天",
    "後天",
    "今日",
    "明日",
    "昨晡日",
    "天氣",
    "氣溫",
    "降雨機率",
    "風",
    "風向",
    "請注意",
    "注意",
    "影響到",
    "列入警戒區",
    "特報",
    "警報",
    "解除",
    "陸上強風特報",
    "海上颱風警報",
    "陸上颱風警報",
    "颱風",
    "豪雨",
    "大雨",
    "低溫",
    "寒流",
    "寒害",
    "排水",
    "強風",
    "鄉親",
    "大家好",
    "以下",
    "以上",
    "報告",
    "先來報告天氣",
    "祝大家",
    "平安",
    "健康",
    "快樂",
    "行情",
    "價格",
    "中央氣象署",
    "白天",
    "晚上",
    "清晨",
    "夜晚",
    "午後",
    "機率",
    "降雨",
    "局部",
    "短暫",
    "雷",
    "陣",
    "雨",
    "霧",
    "東北風",
    "偏東風",
    "東南風",
    "南風",
    "西南風",
    "偏西風",
    "西北風",
    "北風",
]

WEATHER_PHRASES = [
    "陰時多雲",
    "晴時多雲",
    "多雲時晴",
    "多雲時陰",
    "陰時多雲短暫雨",
    "多雲短暫雨",
    "陰短暫雨",
    "多雲陣雨",
    "陰陣雨",
    "晴午後短暫雷陣雨",
    "多雲午後短暫雷陣雨",
    "局部短暫雨",
    "局部陣雨",
    "局部雷雨",
    "有雨",
    "無雨",
    "多雲",
    "晴",
    "陰",
    "短暫雨",
    "陣雨",
    "雷雨",
    "舒適",
    "寒冷",
    "炎熱",
    "涼爽",
    "潮濕",
    "乾燥",
]

TEMPLATE_KEYS = [
    "intro",
    "trade_date",
    "weather_alert",
    "weather_summary",
    "price",
    "no_price",
    "outro",
]


def _now_iso() -> str:
    return dt.datetime.now(TAIPEI).isoformat(timespec="seconds")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _clean(text: str) -> str:
    text = normalize_tts_text(str(text))
    text = text.strip(PUNCTUATION)
    return text.strip()


def split_phrases(text: str) -> list[str]:
    """Split a sentence into phrase chunks that can be rendered separately."""

    text = str(text)
    text = re.sub(r"\{[a-zA-Z_]+\}", "\n", text)
    parts = re.split(r"[，。！？!?；;：:…\n]+", text)
    result: list[str] = []
    for part in parts:
        cleaned = _clean(part)
        if cleaned:
            result.append(cleaned)
    return result


def number_phrases() -> list[str]:
    digits = list("零一二三四五六七八九")
    tens = ["一十"] + [f"{digit}十" for digit in "二三四五六七八九"]
    hundreds = [f"{digit}百" for digit in "一二三四五六七八九"]
    thousands = [f"{digit}千" for digit in "一二三四五六七八九"]
    return digits + tens + hundreds + thousands + [
        "十", "百", "千", "萬", "一萬", "點", "負", "百分之",
    ]


def name_phrases() -> list[str]:
    phrases: list[str] = []
    crops = _load_json(DATA_DIR / "crops.json")
    for crop in crops:
        for key in ("name_hakka", "name_zh"):
            value = crop.get(key)
            if value:
                phrases.append(str(value))
    markets = _load_json(DATA_DIR / "markets.json")
    for market in markets:
        if market.get("name"):
            phrases.append(str(market["name"]))
        for alias in market.get("api_names") or []:
            phrases.append(str(alias))
    phrases.extend(["東勢區", "臺中市", "豐原區", "東勢鎮", "溪湖鎮", "臺中市場", "高雄市場"])
    return phrases


def festival_phrases() -> list[str]:
    payload = _load_json(DATA_DIR / "festival_greetings.json")
    phrases: list[str] = []
    for festival in payload.get("festivals") or []:
        if festival.get("name_zh"):
            phrases.append(str(festival["name_zh"]))
        for greeting in festival.get("greetings") or []:
            text = str(greeting)
            if "{zodiac}" in text:
                for zodiac in ZODIAC:
                    phrases.append(text.replace("{zodiac}", zodiac))
            else:
                phrases.append(text)
    phrases.extend(ZODIAC)
    return phrases


def template_phrases() -> list[str]:
    templates = _load_json(DATA_DIR / "broadcast_templates.json")
    phrases: list[str] = []
    for key in TEMPLATE_KEYS:
        value = templates.get(key)
        if value:
            phrases.extend(split_phrases(value))
    return phrases


def core_phrases() -> list[str]:
    phrases = list(CORE_PHRASES) + list(SOLAR_TERMS)
    phrases.extend(["拜一", "拜二", "拜三", "拜四", "拜五", "拜六", "拜日"])
    return phrases


def collect_inventory(categories: set[str] | None = None) -> dict[str, list[str]]:
    builders: dict[str, Iterable[str]] = {
        "core": core_phrases() + template_phrases(),
        "weather": WEATHER_PHRASES,
        "names": name_phrases(),
        "numbers": number_phrases(),
        "festivals": festival_phrases(),
    }
    inventory: dict[str, list[str]] = {}
    seen: set[str] = set()
    for category, phrases in builders.items():
        if categories and category not in categories:
            continue
        items: list[str] = []
        for phrase in phrases:
            for chunk in split_phrases(phrase) or [phrase]:
                normalized = _clean(chunk)
                if not normalized or normalized in seen:
                    continue
                seen.add(normalized)
                items.append(normalized)
        inventory[category] = items
    return inventory


def all_phrases(inventory: dict[str, list[str]]) -> list[tuple[str, str]]:
    return [(category, phrase) for category, phrases in inventory.items() for phrase in phrases]


def _longest_match(text: str, keys: set[str], max_len: int, index: int) -> str | None:
    limit = min(max_len, len(text) - index)
    for length in range(limit, 0, -1):
        candidate = text[index:index + length]
        if candidate in keys:
            return candidate
    return None


def missing_chunks(text: str, keys: set[str]) -> list[str]:
    """Return runs of text that cannot be covered by the current inventory."""

    normalized = normalize_tts_text(text)
    max_len = max((len(key) for key in keys), default=1)
    missing: list[str] = []
    index = 0
    while index < len(normalized):
        char = normalized[index]
        if char in PUNCTUATION:
            index += 1
            continue
        match = _longest_match(normalized, keys, max_len, index)
        if match:
            index += len(match)
            continue
        start = index
        index += 1
        while index < len(normalized):
            if normalized[index] in PUNCTUATION:
                break
            if _longest_match(normalized, keys, max_len, index):
                break
            index += 1
        chunk = normalized[start:index].strip(PUNCTUATION)
        if chunk:
            missing.append(chunk)
    return missing


def wav_duration(path: Path) -> float | None:
    try:
        with wave.open(str(path), "rb") as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
            return round(frames / rate, 3) if rate else None
    except (OSError, wave.Error):
        return None


def load_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {
            "version": MANIFEST_VERSION,
            "items": {},
            "categories": {},
        }
    try:
        payload = _load_json(MANIFEST_PATH)
    except (OSError, ValueError):
        return {"version": MANIFEST_VERSION, "items": {}, "categories": {}}
    payload.setdefault("version", MANIFEST_VERSION)
    payload.setdefault("items", {})
    payload.setdefault("categories", {})
    return payload


def save_manifest(manifest: dict[str, Any]) -> None:
    manifest["generated_at"] = _now_iso()
    manifest["engine"] = "voxhakka_space"
    manifest["license"] = tts_voxhakka.LICENSE
    manifest["attribution"] = tts_voxhakka.ATTRIBUTION
    manifest["count"] = len(manifest["items"])
    manifest["total_bytes"] = sum(
        int(item.get("bytes") or 0) for item in manifest["items"].values()
    )
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def generate_phrase(phrase: str) -> dict[str, Any]:
    result = tts_voxhakka.synthesize(phrase)
    source = Path(result.audio_path)
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    destination = CLIPS_DIR / result.audio_filename
    if not destination.exists():
        shutil.copyfile(source, destination)
    return {
        "file": f"voice/clips/{destination.name}",
        "bytes": destination.stat().st_size,
        "duration": wav_duration(destination),
        "cached": bool(result.cached),
    }


def build(
    categories: set[str] | None,
    limit: int | None,
    from_broadcast: Path | None,
    prune: bool,
    dry_run: bool,
) -> int:
    inventory = collect_inventory(categories)
    manifest = load_manifest()
    items: dict[str, Any] = manifest["items"]
    keys = set(items)

    if from_broadcast:
        payload = _load_json(from_broadcast)
        targets: list[str] = []
        for segment in payload.get("segments") or []:
            text = segment.get("tts_text") or segment.get("text") or ""
            targets.extend(missing_chunks(str(text), keys))
        # Also include the whole broadcast text so a single-clip fallback exists.
        if payload.get("tts_text"):
            targets.extend(missing_chunks(str(payload["tts_text"]), keys))
        phrases = [(from_broadcast.name, phrase) for phrase in targets]
    else:
        phrases = all_phrases(inventory)

    # Deduplicate while preserving order.
    unique: list[tuple[str, str]] = []
    seen: set[str] = set(manifest.get("skipped") or [])
    for category, phrase in phrases:
        if phrase in seen or phrase in items:
            continue
        seen.add(phrase)
        unique.append((category, phrase))

    print(f"inventory={len(phrases)} pending={len(unique)} existing={len(items)}")
    for category, phrases_in_category in inventory.items():
        print(f"  {category}: {len(phrases_in_category)}")

    if dry_run:
        for category, phrase in unique[:40]:
            print(f"  [{category}] {phrase}")
        if len(unique) > 40:
            print(f"  ... {len(unique) - 40} more")
        return 0

    errors: list[dict[str, str]] = []
    skipped: list[str] = list(manifest.get("skipped") or [])
    generated = 0
    for index, (category, phrase) in enumerate(unique, start=1):
        if limit is not None and generated >= limit:
            break
        print(f"[{index}/{len(unique)}] {phrase}", flush=True)
        try:
            entry = generate_phrase(phrase)
        except Exception as exc:  # noqa: BLE001 - keep the batch running
            message = str(exc)
            if "尚未支援" in message:
                # The engine cannot pronounce these characters; the live flow
                # fails the same way, so record them instead of failing the build.
                if phrase not in skipped:
                    skipped.append(phrase)
                print(f"  skipped: {message}", flush=True)
                continue
            errors.append({"text": phrase, "error": message})
            print(f"  error: {message}", flush=True)
            continue
        entry["category"] = category
        items[phrase] = entry
        keys.add(phrase)
        generated += 1
        manifest["categories"][category] = int(manifest["categories"].get(category, 0)) + 1
        if generated % 10 == 0:
            save_manifest(manifest)

    if prune:
        referenced = {Path(item["file"]).name for item in items.values()}
        for clip in CLIPS_DIR.glob("*.wav"):
            if clip.name not in referenced:
                clip.unlink()

    manifest["skipped"] = skipped
    if categories is None and from_broadcast is None:
        # Full builds only: drop stale skips for phrases that are no longer wanted.
        inventory_phrases = {phrase for _, phrase in all_phrases(inventory)}
        manifest["skipped"] = [phrase for phrase in skipped if phrase in inventory_phrases]
    save_manifest(manifest)
    print(f"generated={generated} total={len(items)} skipped={len(skipped)} errors={len(errors)}")
    if skipped:
        print("skipped (engine lacks these characters):")
        for phrase in skipped:
            print(f"  {phrase}")
    if errors:
        print("errors:")
        for error in errors:
            print(f"  {error['text']}: {error['error']}")
        return 1
    return 0


def check() -> int:
    inventory = collect_inventory()
    manifest = load_manifest()
    keys = set(manifest["items"]) | set(manifest.get("skipped") or [])
    missing: list[tuple[str, str]] = []
    for category, phrase in all_phrases(inventory):
        if phrase not in keys:
            missing.append((category, phrase))
    print(f"manifest={len(keys)} inventory={sum(len(v) for v in inventory.values())} missing={len(missing)}")
    for category, phrase in missing[:80]:
        print(f"  [{category}] {phrase}")
    if len(missing) > 80:
        print(f"  ... {len(missing) - 80} more")
    return 1 if missing else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the static voice pack")
    parser.add_argument(
        "--categories",
        default="",
        help="comma separated subset of core,weather,names,numbers,festivals",
    )
    parser.add_argument("--limit", type=int, default=None, help="stop after N new clips")
    parser.add_argument(
        "--from-broadcast",
        type=Path,
        default=None,
        help="only generate phrases missing from this broadcast JSON",
    )
    parser.add_argument("--prune", action="store_true", help="delete unreferenced clips")
    parser.add_argument("--dry-run", action="store_true", help="list work without synthesising")
    parser.add_argument("--check", action="store_true", help="report missing inventory phrases")
    args = parser.parse_args(argv)

    if args.check:
        return check()

    categories = {item.strip() for item in args.categories.split(",") if item.strip()} or None
    return build(
        categories=categories,
        limit=args.limit,
        from_broadcast=args.from_broadcast,
        prune=args.prune,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
