#!/usr/bin/env python3
"""Render & verify all remaining Vidu S3 final 1080p24 MP4s locally (using cached TTS + Vidu clips)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

COURSES = [
    ("01_stanax", "01_stanax_tech_vidu_1080p24.mp4"),
    ("06_astro", "06_astro_cosmos_vidu_1080p24.mp4"),
    ("07_texas", "07_texas_cosmos_vidu_1080p24.mp4"),
    ("03_wpi", "03_wpi_editorial_vidu_1080p24.mp4"),
    ("02_prob", "02_prob_obsidian_vidu_1080p24.mp4"),
    ("04_ill", "04_ill_violet_vidu_1080p24.mp4"),
    ("05_oregon", "05_oregon_tech_vidu_1080p24.mp4"),
    ("08_bio", "08_bio_emerald_vidu_1080p24.mp4"),
]


def render_one(proto_root: Path, slug: str, out_name: str, skip_existing: bool = True) -> dict:
    py = proto_root / ".venv/bin/python"
    cdir = proto_root / "runs" / slug
    out_vidu = cdir / "out_vidu"
    final_dir = proto_root / "videos_vidu_final"
    final_dir.mkdir(parents=True, exist_ok=True)
    dst_mp4 = final_dir / out_name

    sb_path = cdir / "storyboard.json"
    dk_path = cdir / "extracted_deck.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    src_mp4 = out_vidu / f"{sb['course_slug']}_vidu_1080p24.mp4"

    env = os.environ.copy()
    env["TMPDIR"] = str(proto_root / "tmp")
    env["TEMP"] = str(proto_root / "tmp")
    env["TMP"] = str(proto_root / "tmp")
    env["XDG_CACHE_HOME"] = str(proto_root / "cache")

    t0 = time.time()
    if not (skip_existing and src_mp4.is_file() and src_mp4.stat().st_size > 1_000_000):
        print(f"[LAUNCH] {slug} -> {src_mp4.name}", flush=True)
        cmd = [
            str(py), "-u", str(proto_root / "src/film_renderer.py"),
            str(sb_path), str(dk_path), str(out_vidu),
            "--tmp-dir", str(proto_root / "tmp" / f"render_{slug}"),
            "--gpu", "2",
            "--use-vidu",
            "--vidu-gpus", "2,3,4,5,6,7",
        ]
        subprocess.run(cmd, env=env, check=True)
    else:
        print(f"[SKIP_RENDER] {slug} already rendered: {src_mp4.name}", flush=True)

    # Hard-link into videos_vidu_final/
    if dst_mp4.exists():
        dst_mp4.unlink()
    os.link(src_mp4, dst_mp4)

    # Strict ffprobe + ffmpeg full-decode integrity verification
    probe = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size",
            "-show_entries", "stream=codec_name,width,height,r_frame_rate",
            "-of", "json", str(dst_mp4),
        ],
        env=env,
    )
    info = json.loads(probe.decode("utf-8"))
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(dst_mp4), "-f", "null", "-"], env=env, check=True)

    dur = float(info["format"]["duration"])
    size_mb = int(info["format"]["size"]) / 1048576.0
    el = time.time() - t0
    print(f"[VERIFIED] {slug}: {dst_mp4.name} | {dur:.2f}s | {size_mb:.2f} MB | wall={el:.1f}s", flush=True)
    return {"slug": slug, "file": str(dst_mp4), "dur_s": round(dur, 2), "size_mb": round(size_mb, 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--courses", default=",".join(c[0] for c in COURSES))
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    proto_root = Path(__file__).resolve().parent.parent
    wanted = {c.strip() for c in args.courses.split(",") if c.strip()}
    selected = [(s, fn) for s, fn in COURSES if s in wanted]

    results = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(render_one, proto_root, s, fn, not args.force): s for s, fn in selected}
        for fut in as_completed(futs):
            results.append(fut.result())

    results.sort(key=lambda r: r["slug"])
    summary_path = proto_root / "videos_vidu_final" / "manifest_vidu_final.json"
    summary_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
