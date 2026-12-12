"""
Cross-run memory of which stock/Wikimedia assets recently ended up in a
finished video.

Root cause this exists for (a production channel, 2026-09-15): the same handful
of photos/videos kept reappearing across many different videos. Two things
compound to cause this: (1) Pexels/Pixabay/Wikimedia all rank results by
relevance, so a generic query like "cockpit interior pilot" returns the same
top hit every single time it's searched, live API or 24h cache alike; (2) the
script-order downloader (material._download_videos_by_script_order) always
takes candidate #0 for the first pass, so that same top hit is what actually
lands in the video every time the query repeats across different scripts.
Per-video URL dedup (already in _download_videos_by_script_order) can't catch
this - it only prevents a repeat *within* one video, not across many.

Recording is unconditional and cheap (every successful download, any
provider, any preset) - it's the *reading* side that opts a pipeline in.
Only material.search_wikimedia_then_stock_photos() (used exclusively by the
"wikimedia-photos" video_source) actually reorders
candidates using this history, so this has zero behavioral effect on any
other preset (e.g. "stock-fallback") that doesn't call it.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path

from loguru import logger

from app.utils import utils

# How far back a used asset still counts as "recently used" for reordering.
# Wide enough to span several days/weeks of a channel's publish cadence (so
# the same top stock-photo hit for a common query doesn't win again in the
# very next video), narrow enough that a genuinely good match can eventually
# be reused once nothing else fits.
RECENT_USE_WINDOW_SECONDS = 21 * 24 * 60 * 60  # 21 days

# Hard cap so the history file can't grow without bound on a long-running
# install - old entries are dropped past this count even if still "recent".
_MAX_STORED_ENTRIES = 4000

_LOCK = threading.Lock()


def _store_path() -> Path:
    return Path(utils.storage_dir("material_recent_use", create=True)) / "recent_use.json"


def _load_entries() -> list[dict]:
    path = _store_path()
    try:
        with path.open("r", encoding="utf-8") as f:
            payload = json.load(f)
        entries = payload.get("entries") if isinstance(payload, dict) else None
        return entries if isinstance(entries, list) else []
    except FileNotFoundError:
        return []
    except Exception as exc:
        # A corrupt or unreadable history file must not block material
        # search - just start over, the file will rebuild from here on.
        logger.warning(
            "failed to load material recent-use history, starting fresh: "
            f"error={type(exc).__name__}, detail={exc}"
        )
        return []


def _write_entries(entries: list[dict]) -> None:
    path = _store_path()
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".recent_use-",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            json.dump(
                {"version": 1, "entries": entries},
                temp_file,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, path)
    except Exception as exc:
        logger.warning(
            f"failed to save material recent-use history: error={type(exc).__name__}, detail={exc}"
        )
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def record_material_usage(
    provider: str, asset_id: str, *, now: float | None = None
) -> None:
    """
    Marks one (provider, asset_id) pair as freshly used.

    Safe to call after every successful download regardless of provider or
    preset - this is bookkeeping only, wrapped so a failure here can never
    affect the actual material download it's recording.
    """
    provider = str(provider or "").strip().lower()
    asset_id = str(asset_id or "").strip()
    if not provider or not asset_id:
        return

    current_time = time.time() if now is None else now
    try:
        with _LOCK:
            entries = _load_entries()
            entries.append(
                {"provider": provider, "asset_id": asset_id, "ts": current_time}
            )
            cutoff = current_time - RECENT_USE_WINDOW_SECONDS
            entries = [
                e
                for e in entries
                if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)) and e["ts"] >= cutoff
            ]
            if len(entries) > _MAX_STORED_ENTRIES:
                entries = entries[-_MAX_STORED_ENTRIES:]
            _write_entries(entries)
    except Exception as exc:
        logger.warning(
            "failed to record material recent-use entry: "
            f"provider={provider}, error={type(exc).__name__}, detail={exc}"
        )


def get_recently_used_asset_keys(*, now: float | None = None) -> set[tuple[str, str]]:
    """
    Returns the set of (provider, asset_id) pairs used within the recent
    window. Any read failure returns an empty set (fail open) so a history
    problem degrades to "no reordering", never to a blocked material search.
    """
    current_time = time.time() if now is None else now
    cutoff = current_time - RECENT_USE_WINDOW_SECONDS
    try:
        with _LOCK:
            entries = _load_entries()
        return {
            (
                str(e.get("provider", "")).strip().lower(),
                str(e.get("asset_id", "")).strip(),
            )
            for e in entries
            if isinstance(e, dict)
            and isinstance(e.get("ts"), (int, float))
            and e["ts"] >= cutoff
            and e.get("asset_id")
        }
    except Exception as exc:
        logger.warning(
            f"failed to read material recent-use history: error={type(exc).__name__}, detail={exc}"
        )
        return set()
