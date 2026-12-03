"""Dev helper: dump backend broadcasts for a list of selections.

``scripts/check_static_compose.mjs`` uses this to compare the browser composer
with the FastAPI one.  It is not part of the running application.

Input JSON: ``[{"crop_ids": [...], "market_codes": [...], "options": [...]}]``
Output JSON on stdout: ``[{"segments": [{"type": ..., "tts_text": ...}], ...}]``
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import broadcast as broadcast_module  # noqa: E402
from app.services.broadcast import build_broadcast  # noqa: E402


def _cache_snapshots() -> None:
    # build_broadcast reloads multi-megabyte snapshots from disk on every call;
    # cache them once so comparing dozens of selections stays fast.
    price = broadcast_module._get_prices_snapshot()
    weather = broadcast_module._get_weather_snapshot()
    broadcast_module._get_prices_snapshot = lambda: price
    broadcast_module._get_weather_snapshot = lambda: weather


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("combos", help="path to the combos JSON file")
    parser.add_argument("--today", help="build date (YYYY-MM-DD)")
    args = parser.parse_args()

    combos = json.loads(Path(args.combos).read_text(encoding="utf-8"))
    today = dt.date.fromisoformat(args.today) if args.today else None
    _cache_snapshots()

    results = []
    for combo in combos:
        broadcast = build_broadcast(
            crop_ids=combo.get("crop_ids") or [],
            market_codes=combo.get("market_codes") or [],
            include_weather=combo.get("include_weather", True),
            options=combo.get("options"),
            today=today,
        )
        results.append(
            {
                "trade_date": broadcast["trade_date"],
                "full_text": broadcast["full_text"],
                "tts_text": broadcast["tts_text"],
                "segments": [
                    {
                        "type": segment["type"],
                        "text": segment["text"],
                        "tts_text": segment.get("tts_text") or segment["text"],
                    }
                    for segment in broadcast["segments"]
                ],
            }
        )

    json.dump(results, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
