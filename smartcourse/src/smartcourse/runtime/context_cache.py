"""Persistent content-keyed context cache under smartcourse/.runtime/cache/."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def _safe_slug(namespace: str, key_payload: Any) -> str:
    raw = json.dumps(key_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    # Keep deterministic readable filename without computing cryptographic file hashes
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{namespace}__{raw}").strip("_")
    if len(cleaned) <= 140:
        return cleaned
    # Deterministic folding of prefix + tail + length to stay well below path limits
    return f"{cleaned[:68]}_len{len(raw)}_{cleaned[-52:]}"


class PersistentContextCache:
    """Stores reusable node results, primitive specs, and beat audio pointers on persistent disk."""

    def __init__(self, cache_dir: Path | str) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.hits = 0
        self.misses = 0

    def _entry_path(self, namespace: str, key_payload: Any) -> Path:
        ns_dir = self.cache_dir / re.sub(r"[^A-Za-z0-9_-]+", "_", namespace)
        ns_dir.mkdir(parents=True, exist_ok=True)
        return ns_dir / f"{_safe_slug(namespace, key_payload)}.json"

    def get(self, namespace: str, key_payload: Any) -> Any | None:
        path = self._entry_path(namespace, key_payload)
        if not path.is_file():
            self.misses += 1
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.hits += 1
            return payload.get("value")
        except (OSError, json.JSONDecodeError):
            self.misses += 1
            return None

    def put(self, namespace: str, key_payload: Any, value: Any) -> Path:
        path = self._entry_path(namespace, key_payload)
        path.write_text(json.dumps({"key": key_payload, "value": value}, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @property
    def hit_ratio(self) -> float:
        total = self.hits + self.misses
        return round(self.hits / float(total), 4) if total else 0.0
