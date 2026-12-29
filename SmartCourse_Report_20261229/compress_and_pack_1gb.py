#!/usr/bin/env python3
"""Re-encode report media copies (breaking hardlinks first so original masters remain 100% untouched) to bring the full 70-video + HTML ZIP strictly under 1 GB."""
from __future__ import annotations

import concurrent.futures
import json
import os
import pathlib
import subprocess
import time

ROOT = pathlib.Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
OUT_DIR = ROOT / "SmartCourse_Report_20261229"
MEDIA_DIR = OUT_DIR / "media"
TMP_DIR = OUT_DIR / ".tmp"
ZIP_PATH = ROOT / "SmartCourse_Report_20261229_Videos_and_HTML.zip"

TARGET_SUBDIRS = ["film_vA", "film_vB", "film_vB_clips", "dec26_baseline"]


def compress_one(mp4_path: pathlib.Path) -> tuple[str, float, float]:
    orig_mb = mp4_path.stat().st_size / (1024 * 1024)
    tmp_out = TMP_DIR / f"reenc_{mp4_path.parent.name}__{mp4_path.name}"
    if tmp_out.exists():
        tmp_out.unlink()

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-threads",
        "4",
        "-i",
        str(mp4_path),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "25",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        "-ac",
        "1",
        "-movflags",
        "+faststart",
        str(tmp_out),
    ]
    subprocess.run(cmd, check=True)
    new_mb = tmp_out.stat().st_size / (1024 * 1024)

    # Break hardlink explicitly before replacing so original deliverables in workspace are 100% untouched!
    if new_mb < orig_mb * 0.96:
        mp4_path.unlink()
        os.replace(tmp_out, mp4_path)
        return (f"{mp4_path.parent.name}/{mp4_path.name}", round(orig_mb, 2), round(new_mb, 2))
    else:
        tmp_out.unlink()
        return (f"{mp4_path.parent.name}/{mp4_path.name}", round(orig_mb, 2), round(orig_mb, 2))


def main() -> None:
    t0 = time.time()
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    for stale in TMP_DIR.glob("*"):
        if stale.is_file():
            stale.unlink()

    jobs: list[pathlib.Path] = []
    for sub in TARGET_SUBDIRS:
        sub_p = MEDIA_DIR / sub
        if sub_p.is_dir():
            jobs.extend(sorted(sub_p.glob("*.mp4")))

    # Sort largest first for optimal two-worker scheduling
    jobs.sort(key=lambda p: p.stat().st_size, reverse=True)
    print(f"Compressing {len(jobs)} 1080p24 report media copies across {TARGET_SUBDIRS} (2 parallel workers x 4 threads)...", flush=True)

    done_cnt = 0
    saved_mb = 0.0
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        futures = {ex.submit(compress_one, p): p for p in jobs}
        for fut in concurrent.futures.as_completed(futures):
            name, old_m, new_m = fut.result()
            done_cnt += 1
            saved_mb += (old_m - new_m)
            print(f"  [{done_cnt:02d}/{len(jobs):02d}] {name}: {old_m:.2f} MB -> {new_m:.2f} MB", flush=True)

    # Refresh size_mb in report_data.json
    rd_path = OUT_DIR / "report_data.json"
    data = json.loads(rd_path.read_text(encoding="utf-8"))
    for c in data["courses"]:
        for k in ("vA", "vB", "v1"):
            fp = OUT_DIR / c[k]["file"]
            c[k]["size_mb"] = round(fp.stat().st_size / (1024 * 1024), 2)
    for cl in data["vB_audit_clips"]:
        cl["size_mb"] = round((OUT_DIR / cl["file"]).stat().st_size / (1024 * 1024), 2)
    for cl in data["v1_special_clips"]:
        cl["size_mb"] = round((OUT_DIR / cl["file"]).stat().st_size / (1024 * 1024), 2)
    data["proto_showcase"]["size_mb"] = round((OUT_DIR / data["proto_showcase"]["file"]).stat().st_size / (1024 * 1024), 2)
    for v in data["dec26_videos"]:
        v["size_mb"] = round((OUT_DIR / v["file"]).stat().st_size / (1024 * 1024), 2)
    rd_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    total_bytes = sum(p.stat().st_size for p in MEDIA_DIR.rglob("*.mp4"))
    print(f"Done re-encoding in {time.time() - t0:.1f}s! Saved {saved_mb:.1f} MiB. Total 70 MP4s now: {total_bytes / (1024*1024):.2f} MiB ({total_bytes / 1e9:.3f} decimal GB).", flush=True)


if __name__ == "__main__":
    main()
