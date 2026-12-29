#!/usr/bin/env python3
"""Parallel local batch runner for all 8 Sync-Enhanced SmartCourse Film courses (395 slides total)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROTO_VENV_PY = REPO_ROOT / "smartcourse_film_proto/.venv/bin/python"
DEV_ROOT = REPO_ROOT / "dev/sync_film"

ALL_COURSES = [
    ("05_oregon", "05_oregon_tech_synced_vidu_1080p24.mp4"),
    ("04_ill", "04_ill_violet_synced_vidu_1080p24.mp4"),
    ("02_prob", "02_prob_obsidian_synced_vidu_1080p24.mp4"),
    ("03_wpi", "03_wpi_editorial_synced_vidu_1080p24.mp4"),
    ("07_texas", "07_texas_cosmos_synced_vidu_1080p24.mp4"),
    ("01_stanax", "01_stanax_tech_synced_vidu_1080p24.mp4"),
    ("06_astro", "06_astro_cosmos_synced_vidu_1080p24.mp4"),
    ("08_bio", "08_bio_emerald_synced_vidu_1080p24.mp4"),
]


def _run_one(slug: str, out_name: str, skip_existing: bool = True) -> dict:
    final_dir = DEV_ROOT / "videos_synced"
    final_dir.mkdir(parents=True, exist_ok=True)
    dst_mp4 = final_dir / out_name
    run_dir = DEV_ROOT / "runs" / slug
    meta_p = run_dir / "render_result.json"

    if skip_existing and dst_mp4.is_file() and dst_mp4.stat().st_size > 1_000_000 and meta_p.is_file():
        print(f"[SKIP] {slug}: {dst_mp4.name}", flush=True)
        return json.loads(meta_p.read_text(encoding="utf-8"))

    env = os.environ.copy()
    env["TMPDIR"] = str(DEV_ROOT / "tmp")
    env["TEMP"] = str(DEV_ROOT / "tmp")
    env["TMP"] = str(DEV_ROOT / "tmp")
    env["PYTHONPATH"] = f"{REPO_ROOT}:{REPO_ROOT / 'smartcourse_film_proto/src'}"
    (DEV_ROOT / "tmp").mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    cmd = [
        str(PROTO_VENV_PY),
        "-u",
        str(DEV_ROOT / "sync_film_renderer.py"),
        slug,
        "--dev-root",
        str(DEV_ROOT),
    ]
    out_text = subprocess.check_output(cmd, env=env, text=True)
    # Last JSON block from stdout
    json_start = out_text.rfind("{")
    res = json.loads(out_text[json_start:])
    src_mp4 = Path(res["mp4_path"])
    tmp_dst = final_dir / f".{out_name}.linktmp"
    if tmp_dst.exists():
        tmp_dst.unlink()
    os.link(src_mp4, tmp_dst)
    os.replace(tmp_dst, dst_mp4)
    res["final_mp4"] = str(dst_mp4)
    res["wall_s"] = round(time.time() - t0, 1)
    meta_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--courses", default=",".join(c[0] for c in ALL_COURSES))
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    wanted = {c.strip() for c in args.courses.split(",") if c.strip()}
    selected = [(s, fn) for s, fn in ALL_COURSES if s in wanted]

    results = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(_run_one, s, fn, not args.force): s for s, fn in selected}
        for fut in as_completed(futs):
            results.append(fut.result())

    results.sort(key=lambda r: r["slug"])
    out_manifest = DEV_ROOT / "videos_synced/manifest_synced.json"
    # Merge with any previously completed courses in manifest_synced.json
    existing = {}
    if out_manifest.is_file():
        try:
            for item in json.loads(out_manifest.read_text(encoding="utf-8")).get("courses", []):
                existing[item["slug"]] = item
        except Exception:
            pass
    for r in results:
        existing[r["slug"]] = r
    merged = sorted(existing.values(), key=lambda r: r["slug"])
    manifest = {
        "version": "sync_film_v3_strict_all8",
        "total_courses": len(merged),
        "total_slides": sum(int(r.get("slides", 0)) for r in merged),
        "total_sync_items": sum(int(r.get("sync_items", 0)) for r in merged),
        "total_dur_s": round(sum(float(r.get("dur_s", 0.0)) for r in merged), 2),
        "total_size_mb": round(sum(float(r.get("size_mb", 0.0)) for r in merged), 2),
        "courses": merged,
    }
    out_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== SYNCED BATCH COMPLETE ===")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
