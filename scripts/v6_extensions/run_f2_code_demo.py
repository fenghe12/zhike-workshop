from __future__ import annotations
import json, os, shutil, subprocess, sys, time
from pathlib import Path
import cv2, numpy as np

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
R_M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
os.environ["SMARTCOURSE_M3_RUNTIME"] = str(R_M3)
os.environ["TMPDIR"] = str(R_M3 / "tmp")
os.environ["TEMP"] = str(R_M3 / "tmp")
os.environ["TMP"] = str(R_M3 / "tmp")
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(R_M3 / "browsers")
os.environ["npm_config_cache"] = str(R_M3 / "cache/npm")
os.environ["XDG_CACHE_HOME"] = str(R_M3 / "cache/xdg")
os.environ["SMARTCOURSE_FFMPEG"] = str(R_M3 / "bin/ffmpeg-7.0.2")
os.environ["SMARTCOURSE_FFPROBE"] = str(R_M3 / "bin/ffprobe")
os.environ["SMARTCOURSE_NODE"] = str(R_M3 / "bin/node")
os.environ["SMARTCOURSE_CHROMIUM"] = str(R_M3 / "browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell")
os.environ["FONTCONFIG_FILE"] = "/root/fh2/smartcourse/v2-runtime/m4-avatar/work/fonts.conf"
os.environ["NODE_PATH"] = str(R_M3 / "node/node_modules")
os.environ["CUDA_VISIBLE_DEVICES"] = "0"
os.environ["PATH"] = f"{R_M3 / 'bin'}:" + os.environ.get("PATH", "")
os.environ["LD_LIBRARY_PATH"] = f"{R_M3 / 'lib'}:{R_M3 / 'browser-libs/usr/lib/x86_64-linux-gnu'}:" + os.environ.get("LD_LIBRARY_PATH", "")
sys.path.insert(0, "/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")

from app.code_demo_capture import SAMPLE_GD_CODE, execute_python_lesson_code, build_code_terminal_html
from app.dynamic_slide_capture import capture_dynamic_slide
from app.temporal_video_matting import composite_whiteboard_and_stage_videos

B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
P = B / "studio_v3/hd_proto"
OUT = V6 / "outputs/f2_code_demo"
OUT.mkdir(parents=True, exist_ok=True)
FF = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"

t0 = time.time()
# 1. Execute real Python code deterministically to get real stdout
exec_res = execute_python_lesson_code(SAMPLE_GD_CODE, OUT / "exec_sandbox", python_bin=sys.executable)
assert exec_res["returncode"] == 0 and len(exec_res["stdout_lines"]) >= 8, exec_res
(OUT / "exec_result.json").write_text(json.dumps(exec_res, ensure_ascii=False, indent=2), encoding="utf-8")
print("Real Python stdout lines:", len(exec_res["stdout_lines"]), flush=True)
for ln in exec_res["stdout_lines"]:
    print("  >", ln, flush=True)

# 2. Build 1920x1080 virtual-clock IDE + Terminal + Live Plot HTML and record at exact 30.00 fps
dur = 16.0
html_path = OUT / "code_terminal_scene.html"
html_path.write_text(build_code_terminal_html(SAMPLE_GD_CODE, exec_res["stdout_lines"], duration_sec=dur), encoding="utf-8")

cw_code_mp4 = OUT / "f2_code_terminal_1080p_30fps.mp4"
telemetry_json = OUT / "f2_code_terminal_telemetry.json"
cap_res = capture_dynamic_slide(html_path.as_uri(), dur, [], cw_code_mp4, telemetry_json)
print("Virtual-clock capture result:", cap_res, f"elapsed={time.time()-t0:.1f}s", flush=True)

# 3. Composite onto Modern Scientific Auditorium Stage with existing 16s slice of flagship female lecturer
# (Use 56.0..72.0s slice where she discusses gradient descent & loss curve convergence!)
avatar_16 = OUT / "avatar_16s.mp4"
audio_16 = OUT / "audio_16s.wav"
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", "56.0", "-t", "16.0",
                "-i", str(P / "v5_deliverables/vidu_768x1344_sweet_74s_30fps.mp4"),
                "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-an", str(avatar_16)], check=True)
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", "56.0", "-t", "16.0",
                "-i", str(P / "v5_audio/anchor_female_ai_74s_master.wav"),
                "-ac", "1", "-ar", "24000", str(audio_16)], check=True)

srt_16 = OUT / "f2_code_demo.srt"
srt_16.write_text(
    "1\n00:00:00,200 --> 00:00:07,000\n按讲稿进度逐行编写 Python 梯度下降脚本，设定初始参数与学习率。\n\n"
    "2\n00:00:07,000 --> 00:00:09,300\n聚焦第 9 至 11 行解析梯度公式，沿负梯度方向迭代更新参数。\n\n"
    "3\n00:00:09,300 --> 00:00:15,800\n终端实时打印真实执行输出，右侧损失曲线同步收敛至 0。\n",
    encoding="utf-8",
)

stage_bg = B / "studio_v3/assets/lecture_hall_fullbody_stage_1080p.png"
screen_rect = json.loads((B / "studio_v3/assets/stage_fullbody_geometry.json").read_text())["screenInnerRect"]
out_stage = OUT / "f2_code_demo_stage_16s.mp4"
out_wb = OUT / "f2_code_demo_wb_16s.mp4"

comp_res = composite_whiteboard_and_stage_videos(
    whiteboard_video=cw_code_mp4,
    avatar_video_16x9=avatar_16,
    stage_bg_png=stage_bg,
    stage_screen_rect=screen_rect,
    audio_wav=audio_16,
    subtitles_srt=srt_16,
    out_whiteboard_fusion_mp4=out_wb,
    out_stage_embedded_mp4=out_stage,
    out_panorama_lecturer_mp4=None,
    models_dir=B / "models/matting",
    fps=30,
    framing="fullbody",
    src_person_cx_ratio=0.50,
)
print("F2 composed:", comp_res, flush=True)

# 4. Extract 6-frame audit strip (code typing -> highlight -> terminal execution -> stage view)
cap_cw = cv2.VideoCapture(str(cw_code_mp4))
cap_st = cv2.VideoCapture(str(out_stage))
tiles = []
for cap_x, tag, ts in [
    (cap_cw, "CODE", 2.5), (cap_cw, "CODE", 8.0), (cap_cw, "CODE", 14.5),
    (cap_st, "STAGE", 4.0), (cap_st, "STAGE", 8.2), (cap_st, "STAGE", 14.5),
]:
    cap_x.set(cv2.CAP_PROP_POS_FRAMES, int(ts * 30.0))
    ok, fr = cap_x.read()
    fr = cv2.resize(fr, (640, 360))
    cv2.rectangle(fr, (0, 0), (165, 28), (15, 23, 42), -1)
    cv2.putText(fr, f"{tag} t={ts:.1f}s", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA)
    tiles.append(fr)
cap_cw.release(); cap_st.release()
grid = np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:])])
cv2.imwrite(str(V6 / "previews/f2_code_demo_6f_audit.jpg"), grid, [cv2.IMWRITE_JPEG_QUALITY, 88])
print("ALL F2 DONE total_sec=", round(time.time() - t0, 1), flush=True)
