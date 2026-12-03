"""Build the static data snapshot used by the no-backend deployment.

Outputs:

- ``frontend/public/data/snapshot.json``: everything the browser needs to
  compose a broadcast locally (pre-converted price text, calendar window,
  templates, weather).
- ``frontend/public/data/bootstrap.json``: the same payload ``/api/bootstrap``
  returns, so the static site shows the same crops / markets / weather / climate
  as the live backend.

Usage::

    python -X utf8 scripts/build_static_data.py
    python -X utf8 scripts/build_static_data.py --today 2026-12-03 --dry-run

The snapshot keeps numeric price text in Python (``field_to_zh`` /
``trend_to_zh``) so the browser never re-implements price formatting.  The
frontend ``compose.js`` mirrors ``broadcast.py`` and only assembles segments.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import DATA_DIR, FRONTEND_DIR, PRESET_MARKET_CODES  # noqa: E402
from app.providers import climate_cwa, prices_moa, weather_cwa  # noqa: E402
from app.services.calendar_info import get_calendar_info  # noqa: E402
from app.services.textnorm import (  # noqa: E402
    date_to_zh,
    field_to_zh,
    trend_to_zh,
)

TAIPEI = dt.timezone(dt.timedelta(hours=8))
PUBLIC_DATA = FRONTEND_DIR / "public" / "data"
PRICE_FIELDS = ("upper", "middle", "lower", "avg", "volume")


def load_json(name: str) -> Any:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def today_taipei() -> dt.date:
    return dt.datetime.now(TAIPEI).date()


def price_snapshot() -> dict[str, Any]:
    snapshot = prices_moa.load_latest_snapshot()
    if snapshot is None:
        raise SystemExit(
            "找不到行情快照（data/snapshots/prices_latest.json）。"
            "請先執行一次後端或 scripts/fetch_prices.py。"
        )
    return snapshot


def weather_snapshot() -> dict[str, Any]:
    snapshot = weather_cwa.load_latest_snapshot()
    if snapshot is None:
        return {"summary": "", "alerts": [], "errors": [], "generated_at": None}
    return snapshot


def market_list(prices: dict[str, Any]) -> list[dict[str, Any]]:
    path = DATA_DIR / "markets.json"
    markets = load_json("markets.json") if path.exists() else prices.get("markets", [])
    result = []
    for market in markets:
        item = dict(market)
        item["preset"] = item.get("code") in PRESET_MARKET_CODES
        result.append(item)
    return result


def build_calendar(start: dt.date, end: dt.date) -> dict[str, dict[str, Any]]:
    calendar: dict[str, dict[str, Any]] = {}
    day = start
    while day <= end:
        calendar[day.isoformat()] = get_calendar_info(day)
        day += dt.timedelta(days=1)
    return calendar


def build_rows(prices: dict[str, Any], crops: list[dict[str, Any]], markets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    crop_ids = [crop["id"] for crop in crops]
    market_codes = [market["code"] for market in markets]
    aggregated = prices_moa.get_prices_for(crop_ids, market_codes, prices)
    rows: list[dict[str, Any]] = []
    for row in aggregated:
        change = row.get("change")
        rows.append(
            {
                "crop_id": row.get("crop_id"),
                "crop_name": row.get("crop_name"),
                "market_code": row.get("market_code"),
                "market_name": row.get("market_name"),
                "market_display": row.get("market_display"),
                "upper": row.get("upper"),
                "middle": row.get("middle"),
                "lower": row.get("lower"),
                "avg": row.get("avg"),
                "volume": row.get("volume"),
                "date": row.get("date"),
                "imported": row.get("imported", False),
                "prev_avg": row.get("prev_avg"),
                "change": change,
                "raw_row_count": row.get("raw_row_count", 0),
                "raw_rows": row.get("raw_rows") or [],
                "fields": {field: field_to_zh(row.get(field)) for field in PRICE_FIELDS},
                "trend": trend_to_zh(change) if change is not None else None,
            }
        )
    return rows


def existing_bootstrap() -> dict[str, Any]:
    path = PUBLIC_DATA / "bootstrap.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def build_snapshot(built_for: dt.date, back: int, forward: int) -> tuple[dict[str, Any], dict[str, Any]]:
    prices = price_snapshot()
    weather = weather_snapshot()
    previous = existing_bootstrap()
    if not weather.get("summary") and not weather.get("alerts"):
        weather = previous.get("weather") or weather
    crops = load_json("crops.json")
    markets = market_list(prices)
    trade_date = prices.get("trade_date") or built_for.isoformat()

    calendar_start = built_for - dt.timedelta(days=back)
    calendar_end = built_for + dt.timedelta(days=forward)
    calendar = build_calendar(calendar_start, calendar_end)

    rows = build_rows(prices, crops, markets)
    templates = load_json("broadcast_templates.json")

    snapshot = {
        "schema": 1,
        "generated_at": dt.datetime.now(TAIPEI).isoformat(timespec="seconds"),
        "built_for_date": built_for.isoformat(),
        "trade_date": trade_date,
        "trade_date_text": date_to_zh(trade_date),
        "templates": templates,
        "crops": {
            crop["id"]: {
                "name_zh": crop.get("name_zh"),
                "name_hakka": crop.get("name_hakka"),
            }
            for crop in crops
        },
        "weather": {
            "generated_at": weather.get("generated_at"),
            "summary": weather.get("summary") or "",
            "alerts": weather.get("alerts") or [],
            "errors": weather.get("errors") or [],
        },
        "calendar": calendar,
        "rows": rows,
    }

    climate = climate_cwa.load_latest_snapshot()
    if climate is None:
        # Daily CI runs skip the heavy climate fetch; keep the last good block
        # from the deployed bootstrap instead of blanking the climate panel.
        climate = previous.get("climate")
    bootstrap = {
        "crops": crops,
        "markets": markets,
        "preset_market_codes": PRESET_MARKET_CODES,
        "price_date": trade_date,
        "price_generated_at": prices.get("generated_at"),
        "market_count": len(markets),
        "weather": weather,
        "climate": climate,
        "server_time": snapshot["generated_at"],
    }
    return snapshot, bootstrap


def write_json(path: Path, payload: Any) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return len(text.encode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the offline broadcast snapshot.")
    parser.add_argument("--today", help="override build date (YYYY-MM-DD), useful for checks")
    parser.add_argument("--calendar-back", type=int, default=120, help="days of calendar before the build date")
    parser.add_argument("--calendar-forward", type=int, default=120, help="days of calendar after the build date")
    parser.add_argument("--no-bootstrap", action="store_true", help="only write snapshot.json")
    parser.add_argument("--dry-run", action="store_true", help="report sizes without writing files")
    args = parser.parse_args()

    try:
        built_for = dt.date.fromisoformat(args.today) if args.today else today_taipei()
    except ValueError as exc:
        raise SystemExit(f"--today 格式錯誤：{exc}") from exc

    snapshot, bootstrap = build_snapshot(built_for, args.calendar_back, args.calendar_forward)
    snapshot_bytes = len(json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8"))
    bootstrap_bytes = len(json.dumps(bootstrap, ensure_ascii=False, indent=2).encode("utf-8"))

    print(f"built_for   : {snapshot['built_for_date']}")
    print(f"trade_date  : {snapshot['trade_date']}")
    print(f"rows        : {len(snapshot['rows'])}")
    print(f"calendar    : {len(snapshot['calendar'])} days")
    print(f"alerts      : {len(snapshot['weather']['alerts'])}")
    print(f"snapshot    : {snapshot_bytes / 1024:.1f} KB")
    print(f"bootstrap   : {bootstrap_bytes / 1024:.1f} KB")
    if args.dry_run:
        print("dry run: no files written")
        return

    snapshot_path = PUBLIC_DATA / "snapshot.json"
    written = write_json(snapshot_path, snapshot)
    print(f"wrote       : {snapshot_path.relative_to(ROOT)} ({written / 1024:.1f} KB)")
    if not args.no_bootstrap:
        bootstrap_path = PUBLIC_DATA / "bootstrap.json"
        written = write_json(bootstrap_path, bootstrap)
        print(f"wrote       : {bootstrap_path.relative_to(ROOT)} ({written / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
