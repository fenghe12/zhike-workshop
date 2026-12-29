#!/usr/bin/env python3
"""Remote Fun-CosyVoice3 TTS bridge using strictly 1 GPU on 10.48.40.38 with persistent cache."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import os

REMOTE_HOST = os.environ.get("SMARTCOURSE_REMOTE_HOST", "root@10.48.44.96")
REMOTE_PORT = os.environ.get("SMARTCOURSE_REMOTE_PORT", "32233")
REMOTE_BASE = "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_film_proto_20261228"
GPU_ID = "7"


def synthesize_tts_remote(
    course_slug: str,
    jobs: list[dict[str, str]],
    local_audio_dir: Path,
    gpu_id: str = GPU_ID,
) -> dict[str, dict[str, Any]]:
    """Synthesize utterances via CosyVoice3 on remote 10.48.40.38 (1 GPU max) and pull wav+meta locally."""
    local_audio_dir.mkdir(parents=True, exist_ok=True)
    jobs_file = local_audio_dir / "tts_jobs.json"
    jobs_file.write_text(json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8")

    # Skip remote call if all wav + json already cached locally and utterance matches
    all_cached = True
    for j in jobs:
        wf = local_audio_dir / f"{j['id']}.wav"
        jf = local_audio_dir / f"{j['id']}.json"
        if not (wf.is_file() and jf.is_file()):
            all_cached = False
            break
        meta = json.loads(jf.read_text(encoding="utf-8"))
        if meta.get("utterance") != j["text"]:
            all_cached = False
            break

    if not all_cached:
        r_job_dir = f"{REMOTE_BASE}/tts_jobs/{course_slug}"
        r_out_dir = f"{REMOTE_BASE}/tts_out/{course_slug}"
        ssh_base = ["ssh", "-p", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", REMOTE_HOST]
        subprocess.run(ssh_base + [f"mkdir -p '{r_job_dir}' '{r_out_dir}'"], check=True)
        subprocess.run(
            ["scp", "-P", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", str(jobs_file), f"{REMOTE_HOST}:{r_job_dir}/tts_jobs.json"],
            check=True,
        )
        remote_cmd = f"""
set -eo pipefail
F=/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh
W=$F/smartcourse_teach_20261227
L=$F/smartcourse_qwen4_live_20261227
D=$L/assets_bundle
R=$L/smartcourse
export D R
export TMPDIR='{REMOTE_BASE}/tmp' TEMP='{REMOTE_BASE}/tmp' TMP='{REMOTE_BASE}/tmp'
export XDG_CACHE_HOME='{REMOTE_BASE}/cache' HF_HOME='{REMOTE_BASE}/cache/hf' TORCH_HOME='{REMOTE_BASE}/cache/torch'
uuid=$(nvidia-smi -i "{gpu_id}" --query-gpu=uuid --format=csv,noheader)
test -n "$uuid"
exec 9>"$F/.smartcourse_$uuid.lock"
flock -n 9
free=$(nvidia-smi -i "{gpu_id}" --query-gpu=memory.free --format=csv,noheader,nounits)
((free>19000)) || exit 4
export CUDA_VISIBLE_DEVICES="$uuid"
export PYTHONPATH="$W/tts_cuda12:$D/envs/cosyvoice3/lib/python3.12/site-packages:$W/deps:$D/envs/smartcourse-u22-overlay:$R/src"
export LD_LIBRARY_PATH="$D/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
for lib in "$D"/envs/cosyvoice3/lib/python3.12/site-packages/nvidia/*/lib; do
  export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$lib"
done
"$L/envs/py312_conda/bin/python3.12" -u "$W/unseen8_20261227_2256/engine/src/speak.py" '{r_job_dir}/tts_jobs.json' '{r_out_dir}'
"""
        subprocess.run(ssh_base + [remote_cmd], check=True)
        subprocess.run(
            [
                "rsync",
                "-az",
                "-e",
                f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{REMOTE_HOST}:{r_out_dir}/",
                f"{local_audio_dir}/",
            ],
            check=True,
        )

    result: dict[str, dict[str, Any]] = {}
    for j in jobs:
        jf = local_audio_dir / f"{j['id']}.json"
        wf = local_audio_dir / f"{j['id']}.wav"
        meta = json.loads(jf.read_text(encoding="utf-8"))
        meta["wav_path"] = str(wf)
        result[j["id"]] = meta
    return result
