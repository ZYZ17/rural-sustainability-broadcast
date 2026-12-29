"""定時向政府開放資料平台抓取資料，轉成靜態快照供 Render 平常讀取。

台北時間 09:00 / 12:00 / 18:00 由 GitHub Actions 觸發：
- 每次更新農產品行情（MOA）
- 僅 09:00 更新天氣、氣候（CWA）並同步模型腔調清單
- 任一來源失敗時保留上一份快照，不覆蓋
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import DATA_DIR, FRONTEND_DIR, PRESET_MARKET_CODES  # noqa: E402
from app.providers import climate_cwa, prices_moa, tts_voices, weather_cwa  # noqa: E402
from app.services import broadcast  # noqa: E402

TAIPEI = dt.timezone(dt.timedelta(hours=8))


def _now_iso() -> str:
    return dt.datetime.now(TAIPEI).isoformat(timespec="seconds")


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _sync_voices() -> None:
    payload = tts_voices.list_model_voices()
    tts_voices.save_voices(payload)
    _write_json(FRONTEND_DIR / "public" / "data" / "voices.json", payload)
    print(
        f"[voices] 已同步 {len(payload['dialects'])} 種腔調、"
        f"{len(payload['speakers'])} 位語者（模型 {payload['model']}）"
    )


def _update_prices() -> dict:
    snapshot = prices_moa.build_snapshot()
    prices_moa.save_snapshot(snapshot)
    print(f"[prices] 已更新 {snapshot.get('trade_date')} 的行情快照")
    return snapshot


def _update_weather() -> None:
    snapshot = weather_cwa.build_weather_snapshot()
    weather_cwa.save_snapshot(snapshot)
    print(f"[weather] 已更新天氣快照（{snapshot.get('generated_at')}）")


def _update_climate() -> None:
    snapshot = climate_cwa.build_climate_snapshot()
    climate_cwa.save_snapshot(snapshot)
    climate_cwa.get_baseline_snapshot()
    print(f"[climate] 已更新氣候快照（{snapshot.get('generated_at')}）")


def _write_bootstrap(price_snapshot: dict | None) -> None:
    prices = price_snapshot or prices_moa.load_latest_snapshot()
    weather = weather_cwa.load_latest_snapshot()
    climate = climate_cwa.load_latest_snapshot()
    if prices is None:
        print("[bootstrap] 缺少行情快照，略過 bootstrap.json")
        return
    markets = json.loads((DATA_DIR / "markets.json").read_text(encoding="utf-8"))
    for market in markets:
        market["preset"] = market.get("code") in PRESET_MARKET_CODES
    payload = {
        "crops": json.loads((DATA_DIR / "crops.json").read_text(encoding="utf-8")),
        "markets": markets,
        "preset_market_codes": PRESET_MARKET_CODES,
        "price_date": prices.get("trade_date"),
        "price_generated_at": prices.get("generated_at"),
        "market_count": len(markets),
        "weather": weather,
        "climate": climate,
        "server_time": broadcast._now_iso(),
    }
    _write_json(FRONTEND_DIR / "public" / "data" / "bootstrap.json", payload)
    print(f"[bootstrap] 已寫入靜態 bootstrap.json（行情日期 {payload['price_date']}）")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sync-voices", action="store_true", help="同步模型腔調清單")
    parser.add_argument("--hour", type=int, default=None, help="覆寫台北時間小時（測試用）")
    args = parser.parse_args()

    now = dt.datetime.now(TAIPEI)
    hour = args.hour if args.hour is not None else now.hour
    morning = hour == 9
    print(f"[schedule] {_now_iso()}（台北時間 {hour}:00）" + ("：完整更新" if morning else "：僅更新行情"))

    errors: list[str] = []
    price_snapshot: dict | None = None

    if morning or args.sync_voices:
        try:
            _sync_voices()
        except Exception as exc:
            errors.append(f"腔調清單同步失敗：{exc}")
            print(f"[voices] 失敗，沿用上一份：{exc}")

    try:
        price_snapshot = _update_prices()
    except Exception as exc:
        errors.append(f"行情更新失敗：{exc}")
        print(f"[prices] 失敗，沿用上一份：{exc}")

    if morning:
        for label, fn in (("weather", _update_weather), ("climate", _update_climate)):
            try:
                fn()
            except Exception as exc:
                errors.append(f"{label} 更新失敗：{exc}")
                print(f"[{label}] 失敗，沿用上一份：{exc}")

    _write_bootstrap(price_snapshot)

    if prices_moa.load_latest_snapshot() is None:
        print("[fatal] 沒有任何可用的行情快照。")
        return 1
    if errors:
        print(f"[done] 部分更新完成，保留失敗項目的上一份快照（{len(errors)} 項警告）。")
    else:
        print("[done] 更新完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
