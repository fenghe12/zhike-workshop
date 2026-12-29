#!/usr/bin/env python3
"""Global 6-GPU LPT-balanced Vidu S3 + RVM Matting batch runner across all 8 SmartCourse decks.

Collects all pending `teacher_host: true` slide clips across all 8 courses, shards them evenly
across free remote H20 GPUs (default 2,3,4,5,6,7 with free >= 40 GiB & flock protection),
syncs matted foreground + alpha MP4 pairs directly into each course's `out_vidu/vidu_clips/`,
and verifies exact cache signature compatibility with `film_renderer.py`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from film_renderer import _build_stitched_audio_and_timings
from vidu_bridge import (
    REMOTE_BASE,
    REMOTE_HOST,
    REMOTE_PORT,
    _REMOTE_WORKER_PY,
    _slice_wav_pcm,
    build_gesture_timeline,
)

COURSES = [
    "01_stanax",
    "02_prob",
    "03_wpi",
    "04_ill",
    "05_oregon",
    "06_astro",
    "07_texas",
    "08_bio",
]


def prepare_all_jobs(proto_root: Path, courses: list[str], only_multichunk: bool = False) -> tuple[list[dict[str, Any]], dict[str, int]]:
    all_pending: list[dict[str, Any]] = []
    summary: dict[str, int] = {}
    for slug in courses:
        cdir = proto_root / "runs" / slug
        sb_path = cdir / "storyboard.json"
        out_vidu = cdir / "out_vidu"
        out_vidu.mkdir(parents=True, exist_ok=True)
        audio_dst = out_vidu / "audio"
        audio_src = cdir / "out_teacher3d" / "audio"
        if not audio_dst.exists() and audio_src.is_dir():
            os.symlink(audio_src, audio_dst)

        sb = json.loads(sb_path.read_text(encoding="utf-8"))
        master_wav = out_vidu / "master_audio.wav"
        slide_timings = _build_stitched_audio_and_timings(sb, audio_dst, master_wav, gpu_id="2")

        vidu_dir = out_vidu / "vidu_clips"
        vidu_dir.mkdir(parents=True, exist_ok=True)
        slides = sb["slides"]
        total_slides = len(slides)

        gesture_plan_out: list[dict[str, Any]] = []
        n_pending_course = 0
        for idx, (sl, tm) in enumerate(zip(slides, slide_timings), 1):
            is_host = bool(sl["teacher_host"]) if "teacher_host" in sl else (sl.get("template") == "hero_cover")
            if not is_host:
                continue
            pn = int(sl["page"])
            cid = f"vidu_s{pn:03d}"
            local_wav = vidu_dir / f"{cid}_audio.wav"
            dur_s = _slice_wav_pcm(master_wav, local_wav, float(tm["start_s"]), float(tm["end_s"]))
            prompt_tl, glog = build_gesture_timeline(sl, tm, idx, total_slides)
            sig_payload = json.dumps({"dur_s": dur_s, "tl": prompt_tl, "beats": tm.get("beat_texts", [])}, sort_keys=True)
            sig = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:16]
            gesture_plan_out.append({"page": pn, "clip_id": cid, "dur_s": dur_s, "gestures": glog})

            if only_multichunk and float(dur_s) <= 18.0:
                continue
            fgr = vidu_dir / f"{cid}_fgr.mp4"
            pha = vidu_dir / f"{cid}_pha.mp4"
            mf = vidu_dir / f"{cid}_meta.json"
            cached = False
            if (not only_multichunk) and fgr.is_file() and pha.is_file() and mf.is_file():
                try:
                    if json.loads(mf.read_text(encoding="utf-8")).get("sig") == sig:
                        cached = True
                except Exception:
                    pass
            if not cached:
                n_pending_course += 1
                all_pending.append(
                    {
                        "course_slug": slug,
                        "local_clip_id": cid,
                        "clip_id": f"{slug}__{cid}",
                        "page": pn,
                        "dur_s": dur_s,
                        "local_wav": str(local_wav),
                        "local_vidu_dir": str(vidu_dir),
                        "prompt_timeline": prompt_tl,
                        "gesture_log": glog,
                        "sig": sig,
                    }
                )

        (vidu_dir / "gesture_sync_plan.json").write_text(
            json.dumps({"course_slug": sb["course_slug"], "host_clips": gesture_plan_out}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        summary[slug] = n_pending_course
    return all_pending, summary


def run_batch(proto_root: Path, courses: list[str], gpus: list[str], only_multichunk: bool = False) -> None:
    pending, summary = prepare_all_jobs(proto_root, courses, only_multichunk=only_multichunk)
    total_dur = sum(float(j["dur_s"]) for j in pending)
    print(f"[BATCH] Pending clips: {len(pending)} ({total_dur:.1f}s total, only_multichunk={only_multichunk}) across courses: {summary}", flush=True)
    if not pending:
        print("[BATCH] All Vidu clips already cached locally!", flush=True)
        return

    batch_tag = "all8_seamless" if only_multichunk else "all8_batch"
    staging_dir = proto_root / "tmp" / f"vidu_{batch_tag}_staging"
    staging_wavs = staging_dir / "wavs"
    staging_out = staging_dir / "out"
    staging_wavs.mkdir(parents=True, exist_ok=True)
    staging_out.mkdir(parents=True, exist_ok=True)

    r_job_dir = f"{REMOTE_BASE}/vidu_jobs/{batch_tag}"
    r_out_dir = f"{REMOTE_BASE}/vidu_out/{batch_tag}"
    r_worker = f"{REMOTE_BASE}/vidu_worker/remote_vidu_worker.py"
    ssh_base = ["ssh", "-p", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", REMOTE_HOST]
    subprocess.run(
        ssh_base + [f"mkdir -p '{r_job_dir}' '{r_out_dir}' '{REMOTE_BASE}/vidu_worker' '{REMOTE_BASE}/tmp' '{REMOTE_BASE}/cache'"],
        check=True,
    )

    # First harvest any clips already finished on remote persistent storage so we never re-schedule them!
    subprocess.run(
        [
            "rsync", "-az",
            "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
            f"{REMOTE_HOST}:{r_out_dir}/", f"{staging_out}/",
        ],
        check=True,
    )
    still_pending: list[dict[str, Any]] = []
    harvested = 0
    for j in pending:
        rcid = j["clip_id"]
        lcid = j["local_clip_id"]
        vdir = Path(j["local_vidu_dir"])
        sf = staging_out / f"{rcid}_fgr.mp4"
        sp = staging_out / f"{rcid}_pha.mp4"
        sm = staging_out / f"{rcid}_meta.json"
        if sf.is_file() and sp.is_file() and sm.is_file():
            try:
                meta = json.loads(sm.read_text(encoding="utf-8"))
                if meta.get("sig") == j["sig"] and int(meta.get("frames", 0)) >= 24:
                    shutil.copy2(sf, vdir / f"{lcid}_fgr.mp4")
                    shutil.copy2(sp, vdir / f"{lcid}_pha.mp4")
                    meta["clip_id"] = lcid
                    (vdir / f"{lcid}_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                    harvested += 1
                    continue
            except Exception:
                pass
        still_pending.append(j)

    if harvested:
        print(f"[BATCH] Harvested {harvested} already-completed remote Vidu clips into local courses!", flush=True)
    pending = still_pending
    if not pending:
        print("[BATCH] All Vidu clips synced and complete!", flush=True)
        return
    print(f"[BATCH] Remaining clips to generate across 6 GPUs: {len(pending)} ({sum(float(x['dur_s']) for x in pending):.1f}s)", flush=True)

    for j in pending:
        shutil.copy2(j["local_wav"], staging_wavs / f"{j['clip_id']}_audio.wav")

    local_worker = staging_dir / "_remote_vidu_worker.py"
    local_worker.write_text(_REMOTE_WORKER_PY, encoding="utf-8")
    subprocess.run(
        ["scp", "-P", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", str(local_worker), f"{REMOTE_HOST}:{r_worker}"],
        check=True,
    )
    subprocess.run(
        [
            "rsync", "-az",
            "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
            f"{staging_wavs}/", f"{REMOTE_HOST}:{r_job_dir}/",
        ],
        check=True,
    )

    # Global LPT scheduling weighted by measured wall time on H20 (~45s load/chunk + ~22s per audio sec)
    def est_cost(j: dict[str, Any]) -> float:
        d = float(j["dur_s"])
        n_ch = 1 if d <= 18.0 else 2
        return n_ch * 45.0 + d * 22.0

    pending_sorted = sorted(pending, key=lambda x: -est_cost(x))
    use_gpus = gpus[: len(pending_sorted)]
    buckets: dict[str, list[dict[str, Any]]] = {g: [] for g in use_gpus}
    loads: dict[str, float] = {g: 0.0 for g in use_gpus}
    for j in pending_sorted:
        best_g = min(use_gpus, key=lambda g: loads[g])
        rj = {
            "clip_id": j["clip_id"],
            "page": j["page"],
            "dur_s": j["dur_s"],
            "wav_path": f"{r_job_dir}/{j['clip_id']}_audio.wav",
            "prompt_timeline": j["prompt_timeline"],
            "gesture_log": j["gesture_log"],
            "sig": j["sig"],
        }
        buckets[best_g].append(rj)
        loads[best_g] += est_cost(j)

    for g in use_gpus:
        sec_sum = sum(float(x["dur_s"]) for x in buckets[g])
        print(f"[PLAN] GPU {g}: {len(buckets[g])} clips, {sec_sum:.1f}s audio, est ~{loads[g]/60:.1f} min", flush=True)

    def _run_shard(g: str, shard_jobs: list[dict[str, Any]]) -> str:
        m_local = staging_dir / f"manifest_gpu{g}.json"
        m_local.write_text(json.dumps(shard_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
        m_remote = f"{r_job_dir}/manifest_gpu{g}.json"
        subprocess.run(
            ["scp", "-P", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", str(m_local), f"{REMOTE_HOST}:{m_remote}"],
            check=True,
        )
        cmd = f"""
set -eo pipefail
F=/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh
L=$F/smartcourse_qwen4_live_20261227
D=$L/assets_bundle
export PATH="$D/build/build-sm90-u22/bin:$PATH"
export CUDA_VISIBLE_DEVICES='{g}'
export TMPDIR='{REMOTE_BASE}/tmp/vidu_g{g}' TEMP='{REMOTE_BASE}/tmp/vidu_g{g}' TMP='{REMOTE_BASE}/tmp/vidu_g{g}'
export XDG_CACHE_HOME='{REMOTE_BASE}/cache/xdg' TORCH_HOME='{REMOTE_BASE}/cache/torch'
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$TORCH_HOME"
export PYTHONPATH="$D/envs/cosyvoice3/lib/python3.12/site-packages:$D/envs/smartcourse-u22-overlay"
export LD_LIBRARY_PATH="$D/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
for lib in "$D"/envs/cosyvoice3/lib/python3.12/site-packages/nvidia/*/lib; do
  export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$lib"
done
"$L/envs/py312_conda/bin/python3.12" -u '{r_worker}' \
  --manifest '{m_remote}' \
  --gpu '{g}' \
  --out-dir '{r_out_dir}' \
  --tmp-dir "$TMPDIR" \
  --cache-dir '{REMOTE_BASE}/cache'
"""
        subprocess.run(ssh_base + [cmd], check=True)
        return g

    with ThreadPoolExecutor(max_workers=len(use_gpus)) as pool:
        futs = {pool.submit(_run_shard, g, buckets[g]): g for g in use_gpus if buckets[g]}
        for fut in as_completed(futs):
            done_g = fut.result()
            print(f"[BATCH] GPU {done_g} shard completed!", flush=True)

    # Pull all outputs back & place cleanly into each course's out_vidu/vidu_clips/
    print("[BATCH] Syncing all matted Vidu clips back to local persistent directories...", flush=True)
    subprocess.run(
        [
            "rsync", "-az",
            "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
            f"{REMOTE_HOST}:{r_out_dir}/", f"{staging_out}/",
        ],
        check=True,
    )

    for j in pending:
        rcid = j["clip_id"]
        lcid = j["local_clip_id"]
        vdir = Path(j["local_vidu_dir"])
        shutil.copy2(staging_out / f"{rcid}_fgr.mp4", vdir / f"{lcid}_fgr.mp4")
        shutil.copy2(staging_out / f"{rcid}_pha.mp4", vdir / f"{lcid}_pha.mp4")
        meta = json.loads((staging_out / f"{rcid}_meta.json").read_text(encoding="utf-8"))
        meta["clip_id"] = lcid
        (vdir / f"{lcid}_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[BATCH] DONE! Distributed {len(pending)} real Vidu S3 + RVM clips into runs/*/out_vidu/vidu_clips/", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpus", default="2,3,4,5,6,7")
    ap.add_argument("--courses", default=",".join(COURSES))
    ap.add_argument("--only-multichunk", action="store_true")
    args = ap.parse_args()
    root = Path(__file__).resolve().parent.parent
    run_batch(root, [c.strip() for c in args.courses.split(",") if c.strip()], [g.strip() for g in args.gpus.split(",") if g.strip()], only_multichunk=args.only_multichunk)
