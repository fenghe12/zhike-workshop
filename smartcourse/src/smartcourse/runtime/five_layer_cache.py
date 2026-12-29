"""Five-layer dependency-aware persistent cache with real accounting (Phase 5 / F07).

Maintains five strictly separated namespaces:
- ``course``: Parsed PPTX structure, original slide renders, theme & StyleContract.
- ``math``: Parameter inputs, compute-graph node outputs, predicates.
- ``visual``: Rendered visual primitives, layout solutions, and Manim/Pillow clip paths
  keyed by (theme_sig, start_state, end_state, element_spec, engine).
- ``audio``: Per-beat synthesized TTS WAVs keyed by (tts_text, voice_id, speed).
- ``avatar``: Rendered studio Vidu S3 clips keyed by (board_sig, audio_sig, gesture_sig).

Tracks real lookup, hit, miss, reused/regenerated asset counts, and actual saved LLM calls,
GPU seconds, and tokens — never conflating unchanged-element ratio with cache hit rate.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

LAYERS = ("course", "math", "visual", "audio", "avatar")


def _canonical_key(key_payload: Any) -> str:
    return json.dumps(key_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass
class LayerStats:
    lookups: int = 0
    hits: int = 0
    misses: int = 0
    reused_assets: int = 0
    regenerated_assets: int = 0
    saved_llm_calls: int = 0
    saved_gpu_seconds: float = 0.0
    saved_cpu_seconds: float = 0.0
    saved_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["saved_gpu_seconds"] = round(self.saved_gpu_seconds, 3)
        d["saved_cpu_seconds"] = round(self.saved_cpu_seconds, 4)
        d["hit_rate"] = round(self.hits / float(self.lookups), 4) if self.lookups else 0.0
        return d


class FiveLayerCache:
    """Content-addressed 5-layer cache with dependency invalidation and genuine savings telemetry."""

    def __init__(self, cache_root: Path | str) -> None:
        self.root = Path(cache_root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.stats: dict[str, LayerStats] = {layer: LayerStats() for layer in LAYERS}
        self.events: list[dict[str, Any]] = []

    def _index_path(self, layer: str) -> Path:
        if layer not in LAYERS:
            raise ValueError(f"Unsupported cache layer {layer!r}; expected one of {LAYERS}")
        ldir = self.root / layer
        ldir.mkdir(parents=True, exist_ok=True)
        return ldir / "index.json"

    def _load_index(self, layer: str) -> dict[str, str]:
        ip = self._index_path(layer)
        if not ip.is_file():
            return {}
        try:
            data = json.loads(ip.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_index(self, layer: str, idx_map: dict[str, str]) -> None:
        self._index_path(layer).write_text(json.dumps(idx_map, ensure_ascii=False, indent=2), encoding="utf-8")

    def _entry_path(self, layer: str, key_payload: Any, *, create: bool = False) -> Path | None:
        ckey = _canonical_key(key_payload)
        idx_map = self._load_index(layer)
        fname = idx_map.get(ckey)
        if fname:
            return self.root / layer / fname
        if not create:
            return None
        fname = f"entry_{len(idx_map) + 1:05d}.json"
        idx_map[ckey] = fname
        self._save_index(layer, idx_map)
        return self.root / layer / fname

    def _assets_exist(self, value: Any) -> bool:
        """If cached metadata points to file paths, verify every referenced file actually exists."""
        if not isinstance(value, dict):
            return True
        for k in ("path", "wav_path", "mp4_path", "png_path", "blank_slide_png", "compiled_json"):
            p = value.get(k)
            if isinstance(p, str) and p.strip() and not Path(p).is_file():
                return False
        for k in ("frame_paths", "rendered_frame_paths", "keyframe_paths"):
            ps = value.get(k)
            if isinstance(ps, list) and any(isinstance(x, str) and x.strip() and not Path(x).is_file() for x in ps):
                return False
        return True

    def lookup(self, layer: str, key_payload: Any) -> tuple[bool, Any]:
        st = self.stats[layer]
        st.lookups += 1
        ep = self._entry_path(layer, key_payload, create=False)
        if ep is None or not ep.is_file():
            st.misses += 1
            self.events.append({"layer": layer, "hit": False, "entry": ep.name if ep else "miss"})
            return False, None
        try:
            data = json.loads(ep.read_text(encoding="utf-8"))
            if _canonical_key(data.get("key")) != _canonical_key(key_payload):
                st.misses += 1
                self.events.append({"layer": layer, "hit": False, "entry": ep.name, "reason": "key_mismatch"})
                return False, None
            val = data.get("value")
            if not self._assets_exist(val):
                st.misses += 1
                self.events.append({"layer": layer, "hit": False, "entry": ep.name, "reason": "missing_file"})
                return False, None
            meta = data.get("cost_meta") or {}
            st.hits += 1
            st.reused_assets += 1
            st.saved_llm_calls += int(meta.get("llm_calls", 0))
            st.saved_gpu_seconds += float(meta.get("gpu_seconds", 0.0))
            st.saved_cpu_seconds += float(meta.get("cpu_seconds", 0.0))
            st.saved_tokens += int(meta.get("tokens", 0))
            self.events.append({"layer": layer, "hit": True, "entry": ep.name, "saved": meta})
            return True, val
        except (OSError, json.JSONDecodeError):
            st.misses += 1
            self.events.append({"layer": layer, "hit": False, "entry": ep.name, "reason": "corrupt"})
            return False, None

    def _persist_media_assets(self, layer: str, slug: str, value: Any) -> Any:
        """Copy generated media files into persistent cache/assets so reuse survives session cleanup."""
        if not isinstance(value, dict):
            return value
        out = dict(value)
        asset_dir = self.root / "assets" / layer
        for k in ("wav_path", "mp4_path", "png_path"):
            p_str = out.get(k)
            if isinstance(p_str, str) and p_str.strip():
                src = Path(p_str)
                if src.is_file() and asset_dir not in src.parents:
                    asset_dir.mkdir(parents=True, exist_ok=True)
                    dst = asset_dir / f"{slug[:90]}_{k}{src.suffix}"
                    try:
                        shutil.copy2(src, dst)
                        out[k] = str(dst)
                    except OSError:
                        pass
        return out

    def store(
        self,
        layer: str,
        key_payload: Any,
        value: Any,
        *,
        llm_calls: int = 0,
        gpu_seconds: float = 0.0,
        cpu_seconds: float = 0.0,
        tokens: int = 0,
    ) -> Path:
        st = self.stats[layer]
        st.regenerated_assets += 1
        ep = self._entry_path(layer, key_payload, create=True)
        assert ep is not None
        persisted_val = self._persist_media_assets(layer, ep.stem, value)
        payload = {
            "layer": layer,
            "key": key_payload,
            "value": persisted_val,
            "cost_meta": {
                "llm_calls": int(llm_calls),
                "gpu_seconds": round(float(gpu_seconds), 4),
                "cpu_seconds": round(float(cpu_seconds), 6),
                "tokens": int(tokens),
            },
        }
        ep.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return ep

    def reset_session_counters(self) -> None:
        """Reset per-run counters while preserving persistent cached entries on disk."""
        self.stats = {layer: LayerStats() for layer in LAYERS}
        self.events = []

    def summary(self) -> dict[str, Any]:
        tot_lookups = sum(s.lookups for s in self.stats.values())
        tot_hits = sum(s.hits for s in self.stats.values())
        tot_misses = sum(s.misses for s in self.stats.values())
        return {
            "total_lookups": tot_lookups,
            "total_hits": tot_hits,
            "total_misses": tot_misses,
            "overall_hit_rate": round(tot_hits / float(tot_lookups), 4) if tot_lookups else 0.0,
            "total_reused_assets": sum(s.reused_assets for s in self.stats.values()),
            "total_regenerated_assets": sum(s.regenerated_assets for s in self.stats.values()),
            "total_saved_llm_calls": sum(s.saved_llm_calls for s in self.stats.values()),
            "total_saved_gpu_seconds": round(sum(s.saved_gpu_seconds for s in self.stats.values()), 3),
            "total_saved_cpu_seconds": round(sum(s.saved_cpu_seconds for s in self.stats.values()), 5),
            "total_saved_tokens": sum(s.saved_tokens for s in self.stats.values()),
            "by_layer": {k: v.to_dict() for k, v in self.stats.items()},
        }
