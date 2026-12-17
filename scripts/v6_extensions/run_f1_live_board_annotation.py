from __future__ import annotations
import json, os, subprocess, sys, time
from pathlib import Path
import cv2, numpy as np

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
os.environ["TMPDIR"] = str(V6 / "tmp")
os.environ["TEMP"] = str(V6 / "tmp")
os.environ["TMP"] = str(V6 / "tmp")
os.environ["XDG_CACHE_HOME"] = str(V6 / "cache")
sys.path.insert(0, "/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")

from app.live_board_annotation import extract_pointing_signal_from_avatar, render_annotated_courseware
from app.temporal_video_matting import composite_whiteboard_and_stage_videos

B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
P = B / "studio_v3/hd_proto"
V4 = B / "studio_v3/v4_broad"
OUT = V6 / "outputs/f1_live_board"
OUT.mkdir(parents=True, exist_ok=True)
FF = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"

avatar_30 = P / "v5_deliverables/vidu_768x1344_sweet_74s_30fps.mp4"
cw_orig = V4 / "courseware/ai_flashy_courseware_1080p.mp4"
audio_24k = P / "v5_audio/anchor_female_ai_74s_master.wav"
srt_file = P / "v5_audio/anchor_female_ai_74s_master.srt"
stage_bg = B / "studio_v3/assets/lecture_hall_fullbody_stage_1080p.png"
screen_rect = json.loads((B / "studio_v3/assets/stage_fullbody_geometry.json").read_text())["screenInnerRect"]

t0 = time.time()
pt_info = extract_pointing_signal_from_avatar(avatar_30, fps=30.0)
print("Pointing intervals detected:", pt_info["pointing_intervals_sec"], flush=True)
(OUT / "pointing_signal_summary.json").write_text(json.dumps({
    "fps": pt_info["fps"],
    "frames": pt_info["frames"],
    "rest_x": pt_info["rest_x"],
    "ext_x": pt_info["ext_x"],
    "pointing_intervals_sec": pt_info["pointing_intervals_sec"],
}, ensure_ascii=False, indent=2), encoding="utf-8")

# Exact pixel-calibrated cues matched to anchor_female_ai_74s_manifest.json spoken times + lecturer pointing
cues = [
    # Page 1 (0 - 23.0s): "请看大屏左侧的房价样本曲线，面积与房间数量共同决定预测总价" (9.23 - 15.30s)
    {"kind": "path", "startSec": 9.3, "drawDurSec": 1.4, "endSec": 22.7,
     "points": [[180, 748], [390, 620], [600, 492], [818, 355]],
     "colorBGR": [38, 46, 232], "thickness": 8, "arrowhead": True},
    {"kind": "underline", "startSec": 11.4, "drawDurSec": 1.1, "endSec": 22.7,
     "x0": 820, "y0": 118, "x1": 1272, "y1": 118, "double": True,
     "colorBGR": [30, 145, 255], "thickness": 6},
    {"kind": "arrow", "startSec": 13.0, "drawDurSec": 1.0, "endSec": 22.7,
     "p0": [1255, 290], "pc": [1322, 465], "p1": [1255, 650],
     "colorBGR": [38, 46, 232], "thickness": 7},
    {"kind": "oval", "startSec": 17.0, "drawDurSec": 1.0, "endSec": 22.7,
     "cx": 1100, "cy": 725, "rx": 168, "ry": 64,
     "colorBGR": [40, 210, 255], "thickness": 7},

    # Page 2 (23.0 - 48.1s): Input -> Linear channel -> 6988 reveal (38.79s) -> Unit check (41.09s)
    {"kind": "oval", "startSec": 25.0, "drawDurSec": 1.0, "endSec": 47.8,
     "cx": 244, "cy": 402, "rx": 184, "ry": 136,
     "colorBGR": [38, 46, 232], "thickness": 8},
    {"kind": "underline", "startSec": 27.6, "drawDurSec": 0.9, "endSec": 47.8,
     "x0": 485, "y0": 438, "x1": 755, "y1": 438, "double": True,
     "colorBGR": [25, 165, 255], "thickness": 6},
    {"kind": "oval", "startSec": 39.0, "drawDurSec": 0.85, "endSec": 47.8,
     "cx": 1018, "cy": 424, "rx": 132, "ry": 64,
     "colorBGR": [38, 46, 232], "thickness": 9},
    {"kind": "highlight", "startSec": 41.3, "drawDurSec": 1.3, "endSec": 47.8,
     "x0": 345, "y0": 692, "x1": 1095, "y1": 740,
     "colorBGR": [45, 225, 255]},
    {"kind": "oval", "startSec": 44.6, "drawDurSec": 0.8, "endSec": 47.8,
     "cx": 930, "cy": 760, "rx": 128, "ry": 34,
     "colorBGR": [38, 46, 232], "thickness": 6},

    # Page 3 (48.1 - 74.0s): PyAsk (52.5s) -> Loss curve descent (57.4s) -> Target pad (61.5s)
    {"kind": "oval", "startSec": 52.8, "drawDurSec": 0.9, "endSec": 73.6,
     "cx": 1152, "cy": 96, "rx": 134, "ry": 34,
     "colorBGR": [45, 210, 255], "thickness": 7},
    {"kind": "path", "startSec": 57.6, "drawDurSec": 1.5, "endSec": 73.6,
     "points": [[812, 345], [848, 465], [895, 575], [950, 646], [1004, 670]],
     "colorBGR": [38, 46, 232], "thickness": 8, "arrowhead": True},
    {"kind": "oval", "startSec": 59.8, "drawDurSec": 0.9, "endSec": 73.6,
     "cx": 1004, "cy": 674, "rx": 92, "ry": 52,
     "colorBGR": [38, 46, 232], "thickness": 8},
    {"kind": "arrow", "startSec": 61.8, "drawDurSec": 1.0, "endSec": 73.6,
     "p0": [905, 672], "pc": [740, 622], "p1": [585, 672],
     "colorBGR": [25, 165, 255], "thickness": 8},
    {"kind": "oval", "startSec": 63.0, "drawDurSec": 0.8, "endSec": 73.6,
     "cx": 524, "cy": 676, "rx": 68, "ry": 38,
     "colorBGR": [38, 46, 232], "thickness": 7},
]

cw_ann = OUT / "f1_annotated_courseware_1080p.mp4"
ann_res = render_annotated_courseware(cw_orig, cw_ann, cues, pointing_signal=pt_info["signal"], ffmpeg_bin=FF)
print("Annotated courseware done:", ann_res, f"elapsed={time.time()-t0:.1f}s", flush=True)

# Composite BOTH auditorium stage & electronic whiteboard (zero GPU re-render of lecturer!)
out_stage = OUT / "f1_live_board_74s_stage.mp4"
out_wb = OUT / "f1_live_board_74s_whiteboard.mp4"
comp_res = composite_whiteboard_and_stage_videos(
    whiteboard_video=cw_ann,
    avatar_video_16x9=avatar_30,
    stage_bg_png=stage_bg,
    stage_screen_rect=screen_rect,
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
print("Stage+WB composed:", comp_res, f"elapsed={time.time()-t0:.1f}s", flush=True)

# Build compact 21s 3-page highlight reel (P1 9-16s, P2 38-45s, P3 57-64s) for quick review
seg_paths = []
for idx, (ss, dur) in enumerate([(9.0, 7.0), (38.0, 7.0), (57.0, 7.0)]):
    sp = OUT / f"seg_{idx}.mp4"
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", str(ss), "-t", str(dur), "-i", str(out_stage),
                    "-c:v", "libx264", "-crf", "17", "-preset", "fast", "-c:a", "aac", "-b:a", "192k", str(sp)], check=True)
    seg_paths.append(sp)
concat_txt = OUT / "concat.txt"
concat_txt.write_text("\n".join(f"file '{p}'" for p in seg_paths), encoding="utf-8")
hl_mp4 = OUT / "f1_live_board_21s_highlight.mp4"
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(hl_mp4)], check=True)

# Extract 12-frame audit strip across all 3 pages (stage + whiteboard)
cap = cv2.VideoCapture(str(out_stage))
cap_wb = cv2.VideoCapture(str(out_wb))
fps = 30.0
ts_list = [9.8, 12.2, 14.5, 18.0, 26.0, 39.5, 42.5, 45.8, 53.6, 58.6, 61.0, 64.2]
tiles = []
for ts in ts_list:
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(ts * fps))
    ok, fr = cap.read()
    fr = cv2.resize(fr, (640, 360))
    cv2.rectangle(fr, (0, 0), (165, 28), (15, 23, 42), -1)
    cv2.putText(fr, f"STAGE t={ts:.1f}s", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA)
    tiles.append(fr)
rows = [np.hstack(tiles[i:i+3]) for i in range(0, 12, 3)]
cv2.imwrite(str(V6 / "previews/f1_stage_12f_audit.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])

wb_tiles = []
for ts in [12.2, 42.5, 64.2]:
    cap_wb.set(cv2.CAP_PROP_POS_FRAMES, int(ts * fps))
    ok, fr = cap_wb.read()
    fr = cv2.resize(fr, (640, 360))
    cv2.rectangle(fr, (0, 0), (155, 28), (15, 23, 42), -1)
    cv2.putText(fr, f"WB t={ts:.1f}s", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA)
    wb_tiles.append(fr)
cv2.imwrite(str(V6 / "previews/f1_wb_3f_audit.jpg"), np.hstack(wb_tiles), [cv2.IMWRITE_JPEG_QUALITY, 88])
cap.release(); cap_wb.release()
print("ALL F1 DONE total_sec=", round(time.time() - t0, 1), flush=True)
