from __future__ import annotations
import gc, json, math, os, subprocess, sys, time
from pathlib import Path
import cv2, numpy as np, torch

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
P = B / "studio_v3/hd_proto"
OUT = V6 / "outputs/f3_multilingual"
OUT.mkdir(parents=True, exist_ok=True)

os.environ["TMPDIR"] = str(B / "cache/tmp")
os.environ["TEMP"] = str(B / "cache/tmp")
os.environ["TMP"] = str(B / "cache/tmp")
os.environ["PATH"] = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin:" + os.environ.get("PATH", "")
sys.path.insert(0, "/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")

from app.temporal_video_matting import composite_whiteboard_and_stage_videos

FF = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
MODELS = B / "models/locraftapp/vidu-s3-avatar-mini-int4"
BIN = B / "work/locavatar-build-sm89/bin/vidu_generate"
WCACHE = B / "cache/vidu-weight-cache-768x1344"
REF_IMG = P / "teacher_a_vertical_hd.jpg"
STAGE_BG = B / "studio_v3/assets/lecture_hall_fullbody_stage_1080p.png"
SCREEN_RECT = json.loads((B / "studio_v3/assets/stage_fullbody_geometry.json").read_text())["screenInnerRect"]

tr = Path(torch.__file__).parent
nv = tr.parent / "nvidia"
ld_parts = [
    str(tr / "lib"), str(nv / "cudnn/lib"), str(nv / "cuda_nvrtc/lib"), str(nv / "nvjitlink/lib"),
    str(nv / "cuda_runtime/lib"), str(nv / "cublas/lib"), str(nv / "nccl/lib"), "/root/fh2/smartcourse/envs/manim/lib",
]
if os.environ.get("LD_LIBRARY_PATH"):
    ld_parts.append(os.environ["LD_LIBRARY_PATH"])
env = dict(os.environ)
env["LD_LIBRARY_PATH"] = os.pathsep.join(ld_parts)
env["OMP_NUM_THREADS"] = "8"
env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
env["CUDA_VISIBLE_DEVICES"] = "0"


def build_vidu_prompt_json(total_dur: float, p0_dur: float, orig_prompt_path: Path, out_path: Path) -> None:
    """Reuse exact proven visual style prompt structure from flagship 74s, trimmed to total_dur."""
    orig = json.loads(orig_prompt_path.read_text(encoding="utf-8"))
    segs = orig if isinstance(orig, list) else orig.get("segments", [])
    n_seg = max(2, int(math.ceil(total_dur / 3.0)))
    # Pick well-balanced natural gestures: greeting -> point left screen -> gentle emphasis -> point left -> conclude
    picks = [0, 3, 4, 8, 9, 10, 18, 19, 20, 21]
    selected = []
    for k in range(n_seg):
        src_seg = dict(segs[picks[k % len(picks)]])
        selected.append(src_seg)
    if isinstance(orig, dict):
        out_obj = dict(orig)
        out_obj["segments"] = selected
    else:
        out_obj = selected
    out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2), encoding="utf-8")


manifest = json.loads((OUT / "f3_part1_manifest.json").read_text(encoding="utf-8"))
orig_prompt = P / "hd_ai_female_74s/prompt.json"

summary = {}
t_all = time.time()
for lang in ("fr", "ja"):
    t0 = time.time()
    info = manifest[lang]
    dur = float(info["totalDurationSec"])
    audio_24k = Path(info["master24k"])
    audio_16k = Path(info["master16k"])
    srt_file = Path(info["srt"])
    cw_1080p = Path(info["courseware1080p"])

    prompt_f = OUT / f"prompt_{lang}.json"
    build_vidu_prompt_json(dur, float(info["page0DurationSec"]), orig_prompt, prompt_f)

    raw_24 = OUT / f"vidu_{lang}_768x1344_24fps.mp4"
    raw_30 = OUT / f"vidu_{lang}_768x1344_30fps.mp4"
    cmd = [
        str(BIN),
        "--model-root", str(MODELS),
        "--image", str(REF_IMG),
        "--audio", str(audio_16k),
        "--prompt-file", str(prompt_f),
        "--duration", f"{dur:.1f}", "--exact-duration",
        "--avatar-size", "768", "1344",
        "--cache-backbone-bf16",
        "--seed", "42" if lang == "fr" else "52",
        "--cpu-threads", "8",
        "--weight-cache", str(WCACHE),
        "--sage-attention", "all",
        "--output", str(raw_24),
    ]
    print(f"=== RUNNING VIDU-S3 FULL-BODY HD [{lang.upper()}] dur={dur}s ===", flush=True)
    with open(OUT / f"vidu_{lang}.log", "w", encoding="utf-8") as lf:
        subprocess.run(cmd, env=env, check=True, stdout=lf, stderr=subprocess.STDOUT)

    subprocess.run([
        FF, "-nostdin", "-y", "-v", "error",
        "-i", str(raw_24), "-i", str(audio_24k),
        "-map", "0:v:0", "-map", "1:a:0", "-r", "30",
        "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-t", f"{dur:.2f}", str(raw_30),
    ], check=True)
    gc.collect()
    torch.cuda.empty_cache()

    out_stage = OUT / f"f3_{lang}_fullbody_stage.mp4"
    out_wb = OUT / f"f3_{lang}_fullbody_whiteboard.mp4"
    comp = composite_whiteboard_and_stage_videos(
        whiteboard_video=cw_1080p,
        avatar_video_16x9=raw_30,
        stage_bg_png=STAGE_BG,
        stage_screen_rect=SCREEN_RECT,
        audio_wav=audio_24k,
        subtitles_srt=srt_file,
        out_whiteboard_fusion_mp4=out_wb,
        out_stage_embedded_mp4=out_stage,
        out_panorama_lecturer_mp4=None,
        models_dir=B / "models/matting",
        fps=30,
        framing="fullbody",
        src_person_cx_ratio=0.50,
    )
    print(f"Composed [{lang.upper()}]:", comp, f"elapsed={time.time()-t0:.1f}s", flush=True)

    # Extract 6-frame visual audit strip (3 from Page 1, 3 from Page 3)
    cap = cv2.VideoCapture(str(out_stage))
    p0 = float(info["page0DurationSec"])
    ts_list = [1.5, p0 * 0.5, max(2.0, p0 - 1.2), p0 + 1.5, p0 + (dur - p0) * 0.52, max(p0 + 2.0, dur - 1.5)]
    tiles = []
    for ts in ts_list:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(ts * 30.0))
        ok, fr = cap.read()
        if not ok:
            continue
        fr = cv2.resize(fr, (640, 360))
        cv2.rectangle(fr, (0, 0), (195, 28), (15, 23, 42), -1)
        cv2.putText(fr, f"{lang.upper()} STAGE t={ts:.1f}s", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(fr)
    cap.release()
    if len(tiles) == 6:
        grid = np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:])])
        cv2.imwrite(str(V6 / f"previews/f3_{lang}_stage_6f_audit.jpg"), grid, [cv2.IMWRITE_JPEG_QUALITY, 90])

    summary[lang] = {
        "durationSec": dur,
        "stageMp4": str(out_stage),
        "whiteboardMp4": str(out_wb),
        "pptx": info["pptx"]["dst_pptx"],
        "srt": str(srt_file),
        "audio24k": str(audio_24k),
        "elapsedSec": round(time.time() - t0, 1),
    }

(OUT / "f3_final_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("ALL F3 PART 2 DONE total_sec=", round(time.time() - t_all, 1), flush=True)
