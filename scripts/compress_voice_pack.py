"""Downsample and trim the generated voice pack without changing its keys.

The TTS Space returns 22.05 kHz mono WAV files with roughly half a second of
trailing silence per clip.  Speech is still clear at 16 kHz, and trimming the
silence both shrinks the static pack and removes the halting gaps you would
otherwise hear when clips are scheduled back to back.  Run this after
``build_voice_pack.py`` and before committing:

    python -X utf8 scripts/compress_voice_pack.py

Use ``--dry-run`` to only report the current and estimated sizes.
"""

from __future__ import annotations

import argparse
import audioop
import json
import os
import wave
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VOICE_DIR = ROOT / "frontend" / "public" / "voice"
MANIFEST_PATH = VOICE_DIR / "manifest.json"
PUBLIC_DIR = ROOT / "frontend" / "public"

# Silence trimming keeps this much audio around the first and last sound so the
# result never sounds clipped.  Values are seconds.
LEAD_PADDING = 0.015
TAIL_PADDING = 0.05
WINDOW_SECONDS = 0.01
SILENCE_RMS = 300


def _load_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _read_wav(path: Path) -> tuple[int, int, int, bytes]:
    with wave.open(str(path), "rb") as handle:
        return (
            handle.getframerate(),
            handle.getnchannels(),
            handle.getsampwidth(),
            handle.readframes(handle.getnframes()),
        )


def _sound_bounds(frames: bytes, rate: int, width: int, channels: int) -> tuple[int, int]:
    """Return (start, end) frame indexes that keep only speech plus padding."""

    window = max(1, int(rate * WINDOW_SECONDS))
    total = len(frames) // (width * channels)
    if total <= 0:
        return 0, 0

    def loud(first: int, last: int) -> bool:
        chunk = frames[first * width * channels : last * width * channels]
        return bool(chunk) and audioop.rms(chunk, width) > SILENCE_RMS

    start = 0
    cursor = 0
    while cursor < total:
        last = min(cursor + window, total)
        if loud(cursor, last):
            start = cursor
            break
        cursor = last
    else:
        return 0, total

    end = total
    cursor = total
    while cursor > 0:
        first = max(0, cursor - window)
        if loud(first, cursor):
            end = cursor
            break
        cursor = first

    start = max(0, start - int(rate * LEAD_PADDING))
    end = min(total, end + int(rate * TAIL_PADDING))
    if end <= start:
        return 0, total
    return start, end


def _resample(frames: bytes, width: int, channels: int, rate: int, target: int) -> bytes:
    if rate <= target:
        return frames
    converted, _ = audioop.ratecv(frames, width, channels, rate, target, None)
    return converted


def _process(path: Path, target_rate: int, trim: bool, dry_run: bool) -> tuple[int, float, bytes | None]:
    rate, channels, width, frames = _read_wav(path)
    out_rate = min(rate, target_rate)
    out_frames = _resample(frames, width, channels, rate, out_rate)
    if trim:
        start, end = _sound_bounds(out_frames, out_rate, width, channels)
        out_frames = out_frames[start * width * channels : end * width * channels]
    duration = round(len(out_frames) / (width * channels) / out_rate, 3)
    if dry_run:
        estimated = len(out_frames) + 44
        return estimated, duration, None
    return len(out_frames) + 44, duration, out_frames


def _write(path: Path, frames: bytes, rate: int, channels: int, width: int) -> int:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with wave.open(str(temporary), "wb") as target:
        target.setnchannels(channels)
        target.setsampwidth(width)
        target.setframerate(rate)
        target.writeframes(frames)
    os.replace(temporary, path)
    return path.stat().st_size


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Downsample and trim the static voice pack")
    parser.add_argument("--rate", type=int, default=16000, help="target sample rate")
    parser.add_argument("--dry-run", action="store_true", help="report without writing")
    parser.add_argument("--no-trim", action="store_true", help="only resample, keep silence")
    parser.add_argument(
        "--force-trim",
        action="store_true",
        help="trim again even if the manifest says the clips are already trimmed",
    )
    args = parser.parse_args(argv)

    manifest = _load_manifest()
    items = manifest.get("items") or {}
    trim = not args.no_trim and (args.force_trim or not manifest.get("trimmed"))
    before = sum(int(item.get("bytes") or 0) for item in items.values())
    after = 0
    changed = 0

    for phrase, item in items.items():
        relative = str(item.get("file") or "")
        path = PUBLIC_DIR / relative
        if not relative or not path.exists():
            print(f"missing: {phrase} -> {relative}")
            after += int(item.get("bytes") or 0)
            continue
        _rate, channels, width, _frames = _read_wav(path)
        size, duration, frames = _process(path, args.rate, trim, args.dry_run)
        if frames is not None:
            size = _write(path, frames, min(_rate, args.rate), channels, width)
        if size != int(item.get("bytes") or 0) or duration != item.get("duration"):
            changed += 1
        item["bytes"] = size
        item["duration"] = duration
        after += size

    if not args.dry_run:
        if trim:
            manifest["trimmed"] = True
        manifest["sample_rate_hz"] = args.rate
        manifest["count"] = len(items)
        manifest["total_bytes"] = sum(int(item.get("bytes") or 0) for item in items.values())
        MANIFEST_PATH.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(
        f"clips={len(items)} changed={changed} trim={trim} "
        f"before={before / 1024 / 1024:.2f}MB after={after / 1024 / 1024:.2f}MB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
