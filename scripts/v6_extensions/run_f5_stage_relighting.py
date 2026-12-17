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

os.environ["CUDA_VISIBLE_DEVICES"] = "0"
from app.temporal_video_matting import TemporalVideoMatter, _overlay_matted_person, render_clean_subtitle, parse_srt
from app.stage_relighting import sample_screen_edge_color, relight_lecturer_foreground, add_floor_screen_reflection

B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
P = B / "studio_v3/hd_proto"
OUT = V6 / "outputs/f5_relighting"
OUT.mkdir(parents=True, exist_ok=True)
FF = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"

t0 = time.time()
# 10s segment of flagship female lecturer placed into Modern Scientific Auditorium with Deep-Blue Aerospace Screen
avatar_src = P / "v5_deliverables/vidu_768x1344_sweet_74s_30fps.mp4"
aero_cw = P / "v5_male_aerospace/aerospace_hohmann_courseware_1080p.mp4"
modern_bg_path = P / "v5_male_aerospace/modern_auditorium_1080p.png"
modern_rect_j = json.loads((P / "v5_male_aerospace/modern_auditorium_rect.json").read_text())
m_rect = (int(modern_rect_j["x"]), int(modern_rect_j["y"]), int(modern_rect_j["w"]), int(modern_rect_j["h"]))
audio_10 = OUT / "audio_10s.wav"
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", "56.0", "-t", "10.0",
                "-i", str(P / "v5_audio/anchor_female_ai_74s_master.wav"),
                "-ac", "1", "-ar", "24000", str(audio_10)], check=True)

bg_modern = cv2.imread(str(modern_bg_path))
assert bg_modern is not None
if bg_modern.shape[:2] != (1080, 1920):
    bg_modern = cv2.resize(bg_modern, (1920, 1080))
# Sample room ambient color from the right-side wood wall behind the lecturer
wall_patch = bg_modern[180:760, 1340:1860].astype(np.float32)
room_amb_bgr = np.median(wall_patch.reshape(-1, 3), axis=0)
print("Modern hall ambient BGR:", room_amb_bgr.tolist(), flush=True)

# Also prepare Electronic Whiteboard scene (#f5f7fa neutral cool-bright)
wb_bg = np.full((1080, 1920, 3), (250, 247, 245), dtype=np.uint8)
wb_amb_bgr = np.array([248.0, 244.0, 240.0], dtype=np.float32)

rvm = TemporalVideoMatter(B / "models/matting")
cap_av = cv2.VideoCapture(str(avatar_src))
cap_cw = cv2.VideoCapture(str(aero_cw))
cap_av.set(cv2.CAP_PROP_POS_FRAMES, int(56.0 * 30.0))
cap_cw.set(cv2.CAP_PROP_POS_FRAMES, int(2.0 * 30.0))

n_frames = 300  # 10.0s @ 30fps
out_raw_stage = OUT / "f5_before_relight_stage_10s.mp4"
out_rel_stage = OUT / "f5_after_relight_stage_10s.mp4"
out_split = OUT / "f5_relight_before_after_split_10s.mp4"

def _open_enc(path: Path, w: int = 1920, h: int = 1080):
    return subprocess.Popen([
        FF, "-nostdin", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", "30", "-i", "-",
        "-i", str(audio_10), "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(path),
    ], stdin=subprocess.PIPE)

enc_before = _open_enc(out_raw_stage)
enc_after = _open_enc(out_rel_stage)
enc_split = _open_enc(out_split)

ema_scr_bgr = None
ema_scr_lum = 0.35
sx, sy, sw, sh = m_rect
saved_compare = {}

for i in range(n_frames):
    ok_a, av_fr = cap_av.read()
    ok_c, cw_fr = cap_cw.read()
    if not ok_a:
        break
    if not ok_c:
        cap_cw.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok_c, cw_fr = cap_cw.read()
    fg_bgr, alpha = rvm.matte_frame(av_fr)
    scr_bgr, scr_lum = sample_screen_edge_color(cw_fr)
    if ema_scr_bgr is None:
        ema_scr_bgr, ema_scr_lum = scr_bgr, scr_lum
    else:
        ema_scr_bgr = 0.82 * ema_scr_bgr + 0.18 * scr_bgr
        ema_scr_lum = 0.82 * ema_scr_lum + 0.18 * scr_lum

    # Relight lecturer foreground to match dark wood scientific hall + cyan/blue aerospace LED screen
    fg_relit = relight_lecturer_foreground(
        fg_bgr, alpha,
        room_ambient_bgr=room_amb_bgr,
        room_exposure=0.88,
        screen_edge_bgr=ema_scr_bgr,
        screen_luminance=ema_scr_lum,
        screen_side="left",
        rim_strength=0.52,
        bounce_strength=0.26,
        key_top_boost=0.07,
    )

    # Embed aerospace screen into modern auditorium canvas
    base_canvas = bg_modern.copy()
    scr_rs = cv2.resize(cw_fr, (sw, sh), interpolation=cv2.INTER_AREA)
    base_canvas[sy:sy+sh, sx:sx+sw] = scr_rs

    # BEFORE (no relighting, no screen floor reflection)
    fr_before = _overlay_matted_person(
        base_canvas.copy(), fg_bgr, alpha,
        target_height=848, anchor_center_x=1565, y_bottom=995,
        shadow_offset=(-18, 12), shadow_opacity=0.18,
        src_person_cx_ratio=0.50, floor_contact_shadow=True,
    )

    # AFTER (room ambient relight + dynamic cyan/blue screen rim light + subtle floor screen glow)
    relit_canvas = add_floor_screen_reflection(base_canvas, cw_fr, m_rect, floor_y=845, opacity=0.16)
    fr_after = _overlay_matted_person(
        relit_canvas, fg_relit, alpha,
        target_height=848, anchor_center_x=1565, y_bottom=995,
        shadow_offset=(-18, 12), shadow_opacity=0.22,
        src_person_cx_ratio=0.50, floor_contact_shadow=True,
    )

    # Side-by-side close-up comparison focusing on screen edge + lecturer (x=960..1920 -> 960x1080 each half!)
    left_half = fr_before[:, 960:1920].copy()
    right_half = fr_after[:, 960:1920].copy()
    cv2.rectangle(left_half, (24, 24), (470, 74), (153, 27, 27), -1)
    cv2.putText(left_half, "BEFORE: Raw Studio Lighting", (38, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.rectangle(right_half, (24, 24), (585, 74), (15, 118, 110), -1)
    cv2.putText(right_half, "AFTER: Room Relight + Screen Rim", (38, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2, cv2.LINE_AA)
    fr_split = np.hstack([left_half, right_half])
    cv2.line(fr_split, (960, 0), (960, 1080), (255, 255, 255), 3)

    enc_before.stdin.write(fr_before.tobytes())
    enc_after.stdin.write(fr_after.tobytes())
    enc_split.stdin.write(fr_split.tobytes())

    if i in (30, 120, 220):
        saved_compare[i] = (fr_before.copy(), fr_after.copy(), fg_bgr.copy(), fg_relit.copy(), alpha.copy())

cap_av.release(); cap_cw.release()
for enc in (enc_before, enc_after, enc_split):
    enc.stdin.close(); enc.wait()

# Build 1:1 close-up face/shoulder/suit audit sheet + full-frame comparison
tiles = []
for idx in (30, 120, 220):
    fb, fa, _, _, _ = saved_compare[idx]
    # Full-frame pair top, 1:1 upper-body crop bottom
    crop_b = fb[140:720, 1180:1760]
    crop_a = fa[140:720, 1180:1760]
    pair = np.hstack([crop_b, crop_a])
    cv2.rectangle(pair, (8, 8), (220, 38), (153, 27, 27), -1)
    cv2.putText(pair, f"BEFORE t={idx/30:.1f}s", (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.rectangle(pair, (588, 8), (850, 38), (15, 118, 110), -1)
    cv2.putText(pair, f"AFTER RELIGHT t={idx/30:.1f}s", (596, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
    tiles.append(cv2.resize(pair, (1160, 580)))

cv2.imwrite(str(V6 / "previews/f5_relight_1to1_audit.jpg"), np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 90])

# Also test Electronic Whiteboard relighting on frame 120
_, _, fg0, _, al0 = saved_compare[120]
fg_wb = relight_lecturer_foreground(
    fg0, al0,
    room_ambient_bgr=wb_amb_bgr,
    room_exposure=1.04,
    screen_edge_bgr=np.array([252.0, 248.0, 244.0], dtype=np.float32),
    screen_luminance=0.95,
    screen_side="left",
    rim_strength=0.28,
    bounce_strength=0.14,
    key_top_boost=0.03,
)
wb_b = _overlay_matted_person(wb_bg.copy(), fg0, al0, target_height=880, anchor_center_x=1560, y_bottom=1010, src_person_cx_ratio=0.50, floor_contact_shadow=True)
wb_a = _overlay_matted_person(wb_bg.copy(), fg_wb, al0, target_height=880, anchor_center_x=1560, y_bottom=1010, src_person_cx_ratio=0.50, floor_contact_shadow=True)
wb_pair = np.hstack([wb_b[120:720, 1260:1820], wb_a[120:720, 1260:1820]])
cv2.rectangle(wb_pair, (8, 8), (210, 38), (153, 27, 27), -1)
cv2.putText(wb_pair, "WB BEFORE", (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
cv2.rectangle(wb_pair, (568, 8), (820, 38), (15, 118, 110), -1)
cv2.putText(wb_pair, "WB AFTER RELIGHT", (576, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
cv2.imwrite(str(V6 / "previews/f5_whiteboard_relight_1to1.jpg"), wb_pair, [cv2.IMWRITE_JPEG_QUALITY, 90])

# Full frame before/after snapshot
fb120, fa120 = saved_compare[120][0], saved_compare[120][1]
full_pair = np.hstack([cv2.resize(fb120, (960, 540)), cv2.resize(fa120, (960, 540))])
cv2.imwrite(str(V6 / "previews/f5_fullframe_compare.jpg"), full_pair, [cv2.IMWRITE_JPEG_QUALITY, 90])
print("ALL F5 DONE total_sec=", round(time.time() - t0, 1), flush=True)
