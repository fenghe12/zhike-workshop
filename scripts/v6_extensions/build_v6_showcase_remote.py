#!/usr/bin/env python3
"""Remote builder for the V6 Extensions Showcase HTML (matching smartcourse_v2_showcase exact style):
  1) Transcodes all 16 real V6 videos cleanly to web-fast H.264 + AAC MP4 & generates crisp poster JPGs
  2) Generates 6 academic 4-step SVG architecture diagrams (1240x424, embedded real frame thumbnails)
  3) Generates 15-slide Reveal.js index.html (strict clean.css style, pure native <video>/<audio controls>)
  4) Packs a 100% self-contained single HTML file (智课工坊v2_扩展功能实测汇报_冯赫.html) via Blob URL hydration
  5) Renders ALL 15 slides at 1600x900 via remote headless Chromium and builds visual audit sheets
Runs 100% on the remote server under /root/fh2/smartcourse/v2-runtime/v6_extensions/showcase_v6/.
"""
from __future__ import annotations

import base64
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
OUT = V6 / "outputs"
PREV = V6 / "previews"
M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
FF = str(M3 / "bin/ffmpeg-7.0.2")
CHROMIUM = str(M3 / "browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell")

SITE = V6 / "showcase_v6"
ASSETS = SITE / "assets"
for sub in ("videos", "audio", "images", "posters", "svg"):
    (ASSETS / sub).mkdir(parents=True, exist_ok=True)
(SITE / "slide_shots").mkdir(parents=True, exist_ok=True)

t0 = time.time()

# ---------------------------------------------------------------------------
# 1. Stage & web-optimize all real V6 videos (1280x720 CRF 23, faststart) + posters
# ---------------------------------------------------------------------------
VIDEO_MAP = {
    # F1: Live board annotation (3 cases)
    "f1_c1_ai_stage.mp4": OUT / "f1_live_board/f1_live_board_21s_highlight.mp4",
    "f1_c2_ai_whiteboard.mp4": OUT / "f1_live_board/f1_live_board_74s_whiteboard.mp4",
    "f1_c3_aerospace_male.mp4": OUT / "f1_live_board/f1_case3_aerospace_male_23s_stage.mp4",
    # F2: Code & terminal 30fps capture (3 cases)
    "f2_c1_py_gd_stage.mp4": OUT / "f2_code_demo/f2_code_demo_stage_16s.mp4",
    "f2_c2_cpp_quicksort.mp4": OUT / "f2_code_demo/f2_case2_cpp_quicksort_1080p_15s.mp4",
    "f2_c3_pid_tuning.mp4": OUT / "f2_code_demo/f2_case3_pid_tuning_1080p_15s.mp4",
    # F3: Multilingual FR / JA / EN synced courseware + same-speaker audio + subtitles (3 cases)
    "f3_c1_fr_synced.mp4": OUT / "f3_multilingual/f3_case1_fr_synced_courseware_25s.mp4",
    "f3_c2_ja_synced.mp4": OUT / "f3_multilingual/f3_case2_ja_synced_courseware_33s.mp4",
    "f3_c3_en_synced.mp4": OUT / "f3_multilingual/f3_case3_en_synced_courseware.mp4",
    # F5: Cross-room relighting & dynamic screen rim light (3 split cases + 1 full-frame relit stage)
    "f5_c1_aerospace_split.mp4": OUT / "f5_relighting/f5_relight_before_after_split_10s.mp4",
    "f5_c2_whiteboard_split.mp4": OUT / "f5_relighting/f5_case2_whiteboard_relight_split_10s.mp4",
    "f5_c3_finance_split.mp4": OUT / "f5_relighting/f5_case3_finance_dynamic_rim_split_10s.mp4",
    "f5_c4_aerospace_full.mp4": OUT / "f5_relighting/f5_after_relight_stage_10s.mp4",
    # F6: Embedded video audio & lecturer auto-mixer (4 cases)
    "f6_c1_mute.mp4": OUT / "f6_embedded_mixer/f6_stage_mute_embedded_10s.mp4",
    "f6_c2_duck_robot.mp4": OUT / "f6_embedded_mixer/f6_stage_duck_under_lecturer_10s.mp4",
    "f6_c3_alternate_solo.mp4": OUT / "f6_embedded_mixer/f6_stage_alternate_solo_10s.mp4",
    "f6_c4_duck_acoustic.mp4": OUT / "f6_embedded_mixer/f6_case4_acoustic_duck_10s.mp4",
}

# For f1_c2_ai_whiteboard (74s), also trim a representative 21s 3-page highlight so file stays crisp & compact!
def prep_f1_wb_highlight() -> Path:
    src = OUT / "f1_live_board/f1_live_board_74s_whiteboard.mp4"
    dst = OUT / "f1_live_board/f1_live_board_21s_wb_highlight.mp4"
    if dst.is_file() and dst.stat().st_size > 200_000:
        return dst
    segs = []
    for idx, (ss, dur) in enumerate([(9.0, 7.0), (38.0, 7.0), (57.0, 7.0)]):
        sp = OUT / f"f1_live_board/wb_seg_{idx}.mp4"
        subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", str(ss), "-t", str(dur), "-i", str(src),
                        "-c:v", "libx264", "-crf", "20", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", str(sp)], check=True)
        segs.append(sp)
    lst = OUT / "f1_live_board/wb_concat.txt"
    lst.write_text("\n".join(f"file '{s}'" for s in segs), encoding="utf-8")
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c:v", "libx264", "-crf", "21", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", str(dst)], check=True)
    return dst

VIDEO_MAP["f1_c2_ai_whiteboard.mp4"] = prep_f1_wb_highlight()

POSTER_TIMES = {
    "f1_c1_ai_stage.mp4": 9.8,
    "f1_c2_ai_whiteboard.mp4": 17.5,
    "f1_c3_aerospace_male.mp4": 15.8,
    "f2_c1_py_gd_stage.mp4": 14.0,
    "f2_c2_cpp_quicksort.mp4": 12.2,
    "f2_c3_pid_tuning.mp4": 14.2,
    "f3_c1_fr_synced.mp4": 17.5,
    "f3_c2_ja_synced.mp4": 22.0,
    "f3_c3_en_synced.mp4": 16.5,
    "f5_c1_aerospace_split.mp4": 4.2,
    "f5_c2_whiteboard_split.mp4": 4.0,
    "f5_c3_finance_split.mp4": 5.0,
    "f5_c4_aerospace_full.mp4": 4.2,
    "f6_c1_mute.mp4": 3.0,
    "f6_c2_duck_robot.mp4": 4.0,
    "f6_c3_alternate_solo.mp4": 5.0,
    "f6_c4_duck_acoustic.mp4": 6.0,
}

print("[1] Transcoding V6 videos for standalone HTML & extracting posters...", flush=True)
for name, src in VIDEO_MAP.items():
    assert src.is_file(), f"Missing source video: {src}"
    dst = ASSETS / "videos" / name
    poster_p = ASSETS / "posters" / (Path(name).stem + ".jpg")
    if dst.is_file() and poster_p.is_file() and dst.stat().st_size > 100_000:
        print(f"  = cached {name}: {dst.stat().st_size/1024:.0f} KB", flush=True)
        continue
    # High-clarity 1280x720 H.264 CRF 24 (AAC 112k) keeps crisp readability while keeping single HTML compact (~23 MB)
    subprocess.run([
        FF, "-nostdin", "-y", "-v", "error", "-i", str(src),
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
        "-c:v", "libx264", "-crf", "24", "-preset", "medium", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "112k", "-ar", "44100", "-movflags", "+faststart", str(dst),
    ], check=True)
    # Extract crisp poster JPEG
    cap = cv2.VideoCapture(str(dst))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 90)
    f_no = min(max(0, int(POSTER_TIMES.get(name, 3.0) * fps)), max(0, total_f - 2))
    cap.set(cv2.CAP_PROP_POS_FRAMES, f_no)
    ok, fr = cap.read()
    cap.release()
    assert ok, f"Poster frame failed for {name}"
    cv2.imwrite(str(poster_p), fr, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    print(f"  + {name}: {dst.stat().st_size/1024:.0f} KB", flush=True)

# 2. Stage audio clips (encode compact MP3/WAV -> use WAV 24k or M4A; keep WAV PCM16 for 100% browser compatibility!)
AUDIO_MAP = {
    "f3_s1_zh.wav": OUT / "f3_multilingual/f3_compare_s1_zh.wav",
    "f3_s1_en.wav": OUT / "f3_multilingual/f3_compare_s1_en.wav",
    "f3_s1_fr.wav": OUT / "f3_multilingual/f3_compare_s1_fr.wav",
    "f3_s1_ja.wav": OUT / "f3_multilingual/f3_compare_s1_ja.wav",
    "f8_remediation_q2.wav": OUT / "f8_quiz_content_bridge/f8_remediation_q2_female_24k.wav",
}
for name, src in AUDIO_MAP.items():
    assert src.is_file(), f"Missing source audio: {src}"
    dst = ASSETS / "audio" / name
    # 16 kHz mono PCM16 WAV: crystal clear voice, 33% smaller, 100% native browser compatibility
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(src),
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)], check=True)
    print(f"  + audio/{name}: {dst.stat().st_size/1024:.0f} KB", flush=True)

# 3. Stage & build clean crisp inspection images (1:1 crops & UI captures)
def save_jpg(img: np.ndarray, dst: Path, q: int = 88) -> None:
    cv2.imwrite(str(dst), img, [int(cv2.IMWRITE_JPEG_QUALITY), q])

# Extract 3 clean individual showcase frames for F1, F2, F5
for out_name, src_poster in [
    ("f1_thumb_stage.jpg", ASSETS / "posters/f1_c1_ai_stage.jpg"),
    ("f1_thumb_wb.jpg", ASSETS / "posters/f1_c2_ai_whiteboard.jpg"),
    ("f1_thumb_aero.jpg", ASSETS / "posters/f1_c3_aerospace_male.jpg"),
    ("f2_thumb_py.jpg", ASSETS / "posters/f2_c1_py_gd_stage.jpg"),
    ("f2_thumb_cpp.jpg", ASSETS / "posters/f2_c2_cpp_quicksort.jpg"),
    ("f2_thumb_pid.jpg", ASSETS / "posters/f2_c3_pid_tuning.jpg"),
    ("f5_thumb_aero.jpg", ASSETS / "posters/f5_c1_aerospace_split.jpg"),
    ("f5_thumb_wb.jpg", ASSETS / "posters/f5_c2_whiteboard_split.jpg"),
    ("f5_thumb_fin.jpg", ASSETS / "posters/f5_c3_finance_split.jpg"),
]:
    shutil.copy2(src_poster, ASSETS / "images" / out_name)

shutil.copy2(PREV / "f6_mixer_envelopes_audit.jpg", ASSETS / "images/f6_mixer_envelopes.jpg")
shutil.copy2(PREV / "f8_quiz_popup_ui.png", ASSETS / "images/f8_quiz_popup_ui.png")
shutil.copy2(PREV / "f5_relight_1to1_audit.jpg", ASSETS / "images/f5_relight_1to1.jpg")
shutil.copy2(PREV / "f3_fr_ja_courseware_4f_audit.jpg", ASSETS / "images/f3_courseware_4f.jpg")

# ---------------------------------------------------------------------------
# 4. Generate 6 Publication-Grade Academic 4-Step SVG Architecture Diagrams
#    (exact fig1_fullbody_pipeline.svg visual grammar: 1240x424, embedded thumbs)
# ---------------------------------------------------------------------------
def b64_thumb(img_path: Path, max_w: int = 240) -> str:
    im = cv2.imread(str(img_path))
    h, w = im.shape[:2]
    if w > max_w:
        im = cv2.resize(im, (max_w, int(round(h * max_w / w))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", im, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    assert ok
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")

SVG_HEAD = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1240 424">
  <style>
    text, tspan { font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", sans-serif; }
    .hdr-w { font-size: 13.8px; font-weight: 700; fill: #ffffff; }
    .b-title { font-size: 13.5px; font-weight: 700; fill: #0f172a; }
    .b-sub { font-size: 12px; fill: #334155; }
    .b-code { font-family: "SFMono-Regular", Menlo, Consolas, "DejaVu Sans Mono", monospace; font-size: 11.6px; fill: #1e3a8a; }
  </style>
  <defs>
    <marker id="arrBlue" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="#1d4ed8"/>
    </marker>
    <marker id="arrTeal" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="#0f766e"/>
    </marker>
    <marker id="arrPurple" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="#6d28d9"/>
    </marker>
    <filter id="cardSh" x="-3%" y="-3%" width="106%" height="108%">
      <feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#0f172a" flood-opacity="0.06"/>
    </filter>
    <clipPath id="thumbA"><rect x="1048" y="64" width="158" height="90" rx="6"/></clipPath>
    <clipPath id="thumbB"><rect x="1048" y="176" width="158" height="90" rx="6"/></clipPath>
    <clipPath id="thumbC"><rect x="1048" y="288" width="158" height="90" rx="6"/></clipPath>
  </defs>
  <rect x="4" y="4" width="1232" height="416" rx="14" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.4"/>
"""

def build_4step_svg(
    s1_hdr: str, s1_blocks: list[tuple[str, str, list[str], str]],
    s2_hdr: str, s2_blocks: list[tuple[str, str, list[str], str]],
    s3_hdr: str, s3_blocks: list[tuple[str, str, list[str], str]],
    s4_hdr: str, s4_lines: list[str], s4_code: list[str],
    thumbs: list[tuple[Path, str]],
) -> str:
    """Render a clean 4-column architecture SVG matching fig1_fullbody_pipeline.svg."""
    parts = [SVG_HEAD]
    col_specs = [
        (20, 254, "#1d4ed8", "arrBlue", s1_hdr, s1_blocks),
        (308, 254, "#0f766e", "arrTeal", s2_hdr, s2_blocks),
        (596, 254, "#6d28d9", "arrPurple", s3_hdr, s3_blocks),
    ]
    for ci, (x, w, col, arr_id, hdr, blocks) in enumerate(col_specs):
        parts.append(f"""  <g filter="url(#cardSh)">
    <rect x="{x}" y="18" width="{w}" height="388" rx="12" fill="#ffffff" stroke="{col}" stroke-width="1.8"/>
    <rect x="{x}" y="18" width="{w}" height="34" rx="12" fill="{col}"/>
    <rect x="{x}" y="38" width="{w}" height="14" fill="{col}"/>
    <text x="{x+14}" y="40" class="hdr-w">{html_lib.escape(hdr)}</text>
  </g>""")
        # Evenly lay out 3 boxes vertically inside y=64..394
        n_b = len(blocks)
        total_h = 328
        gap = 12
        bh = (total_h - gap * (n_b - 1)) // n_b
        cur_y = 64
        for title, fill_bg, lines, stroke_c in blocks:
            parts.append(f'  <rect x="{x+14}" y="{cur_y}" width="{w-28}" height="{bh}" rx="8" fill="{fill_bg}" stroke="{stroke_c}"/>')
            parts.append(f'  <text x="{x+24}" y="{cur_y+22}" class="b-title">{html_lib.escape(title)}</text>')
            ly = cur_y + 43
            for ln in lines:
                cls = "b-code" if ln.startswith("CODE:") else "b-sub"
                txt = ln[5:] if ln.startswith("CODE:") else ln
                parts.append(f'  <text x="{x+24}" y="{ly}" class="{cls}">{html_lib.escape(txt)}</text>')
                ly += 19
            cur_y += bh + gap
        parts.append(f'  <line x1="{x+w}" y1="212" x2="{x+w+30}" y2="212" stroke="{col}" stroke-width="2.2" marker-end="url(#{arr_id})"/>')

    # Step 4 wide output card (x=884, w=336) with left summary + right 3 real thumbnails
    parts.append(f"""  <g filter="url(#cardSh)">
    <rect x="884" y="18" width="336" height="388" rx="12" fill="#ffffff" stroke="#0369a1" stroke-width="1.8"/>
    <rect x="884" y="18" width="336" height="34" rx="12" fill="#0369a1"/>
    <rect x="884" y="38" width="336" height="14" fill="#0369a1"/>
    <text x="898" y="40" class="hdr-w">{html_lib.escape(s4_hdr)}</text>
  </g>
  <rect x="898" y="64" width="140" height="328" rx="8" fill="#f0f9ff" stroke="#bae6fd"/>
  <text x="908" y="88" class="b-title" fill="#075985">实测输出指标</text>""")
    ly = 114
    for ln in s4_lines:
        parts.append(f'  <text x="908" y="{ly}" class="b-sub">{html_lib.escape(ln)}</text>')
        ly += 22
    parts.append(f'  <line x1="908" y1="278" x2="1028" y2="278" stroke="#bae6fd"/>')
    cy = 304
    for cl in s4_code:
        parts.append(f'  <text x="908" y="{cy}" class="b-code">{html_lib.escape(cl)}</text>')
        cy += 22

    clip_ids = ["thumbA", "thumbB", "thumbC"]
    ys = [64, 176, 288]
    for i, (tp, cap) in enumerate(thumbs[:3]):
        uri = b64_thumb(tp)
        y = ys[i]
        parts.append(f'  <image href="{uri}" x="1048" y="{y}" width="158" height="90" preserveAspectRatio="xMidYMid slice" clip-path="url(#{clip_ids[i]})"/>')
        parts.append(f'  <rect x="1048" y="{y}" width="158" height="90" rx="6" fill="none" stroke="#94a3b8" stroke-width="1.1"/>')
        parts.append(f'  <text x="1127" y="{y+105}" text-anchor="middle" font-size="11.2" font-weight="700" fill="#334155">{html_lib.escape(cap)}</text>')

    parts.append("</svg>")
    return "\n".join(parts)

print("[2] Generating 6 academic SVG architecture diagrams...", flush=True)

# SVG 1: F1 Live Board Annotation
(ASSETS / "svg/fig_v6_01_live_board.svg").write_text(build_4step_svg(
    "第 1 步 · 提取讲师指向信号",
    [
        ("① 全身视频手部轮廓追踪", "#eff6ff", ["逐帧分析已有讲师视频前景", "定位伸向大屏侧的最远指尖位置"], "#bfdbfe"),
        ("② 抬手时间区间自动识别", "#f0fdf4", ["根据手部横向伸展阈值", "自动检出 6 段有效指向窗口"], "#bbf7d0"),
        ("③ 零重算原讲师视频", "#f8fafc", ["完全复用已生成的讲师人像", "CODE:GPU 额外开销 = 0 秒"], "#cbd5e1"),
    ],
    "第 2 步 · 讲稿时间点与坐标绑定",
    [
        ("① 词级时间戳触发绑定", "#f0fdfa", ["读取课程字幕与词级时间点", "念到关键公式立即启动绘制"], "#99f6e4"),
        ("② 五类矢量教鞭笔触", "#f8fafc", ["渐进红箭头 / 椭圆红圈", "双下划线 / 荧光高亮 / 激光点"], "#cbd5e1"),
        ("③ 手写式渐进绘制曲线", "#eff6ff", ["使用缓动插值逐帧伸展笔画", "末端附带红色发光激光笔头"], "#bfdbfe"),
    ],
    "第 3 步 · 课件层独立渲染合成",
    [
        ("① 仅在 1080p 课件层绘制", "#faf5ff", ["标注叠在动态课件图层内部", "绝不遮挡讲师身体或手臂"], "#ddd6fe"),
        ("② 跨场景大屏透视嵌入", "#fffbeb", ["同一标注课件自动适配", "暗木报告厅与纯白电子白板"], "#fde68a"),
        ("③ 跨学科与双讲师验证", "#f0fdf4", ["女讲师 AI 回归与跳跃机器人", "男讲师航天霍曼变轨实测"], "#bbf7d0"),
    ],
    "第 4 步 · 三场景实测成片输出",
    ["1. 74s 报告厅 14 组标注", "2. 74s 电子白板同步清晰", "3. 23s 航天男讲师 7 标注", "4. 笔画与指尖节奏同步", "5. 1080p 30fps 无掉帧"],
    ["CPU 独立渲染", "零 GPU 重算", "3 组跨场景通过"],
    [(ASSETS/"images/f1_thumb_stage.jpg", "AI 报告厅大屏版"), (ASSETS/"images/f1_thumb_wb.jpg", "AI 电子白板版"), (ASSETS/"images/f1_thumb_aero.jpg", "航天轨道男讲师版")],
), encoding="utf-8")

# SVG 2: F2 Code & Terminal 30fps Capture
(ASSETS / "svg/fig_v6_02_code_demo.svg").write_text(build_4step_svg(
    "第 1 步 · 沙箱真实编译与执行",
    [
        ("① Python 解释器实跑", "#eff6ff", ["在远端隔离沙箱运行真实脚本", "捕获每步真实梯度与误差数值"], "#bfdbfe"),
        ("② C++17 真实编译运行", "#f0fdf4", ["调用 g++ -O2 编译 quicksort.cpp", "获取每次基准分区真实数组状态"], "#bbf7d0"),
        ("③ 杜绝伪造终端输出", "#f8fafc", ["所有终端文字与右侧曲线数据", "CODE:100% 来自真机 stdout"], "#cbd5e1"),
    ],
    "第 2 步 · 互动编程界面编排",
    [
        ("① 逐行打字与光标跟随", "#f0fdfa", ["按讲稿进度逐字敲出源代码", "自动高亮核心循环或调参行"], "#99f6e4"),
        ("② 终端同步打印日志", "#f8fafc", ["代码写完后按节奏打印输出", "关键收敛行自动变色标注"], "#cbd5e1"),
        ("③ 右侧实时算法可视化", "#eff6ff", ["损失下降曲线 / 排序柱状图", "PID 阶跃响应三组曲线对比"], "#bfdbfe"),
    ],
    "第 3 步 · 无头浏览器虚拟时钟录制",
    [
        ("① 虚拟时钟逐帧步进", "#faf5ff", ["程序按 1/30 秒手动推进时钟", "彻底消除普通录屏卡顿掉帧"], "#ddd6fe"),
        ("② 严苛时间戳一致性", "#fffbeb", ["480 / 480 帧与 450 / 450 帧", "CODE:掉帧数 = 0 (30.00 fps)"], "#fde68a"),
        ("③ 双输出形态适配", "#f0fdf4", ["可嵌入报告厅大屏配全身讲师", "亦可全屏高清呈现密集代码"], "#bbf7d0"),
    ],
    "第 4 步 · 三类工科实测成片",
    ["1. Python 梯度下降大屏", "2. C++17 快速排序实跑", "3. PID 多参数仿真实验", "4. 全部配套真人解说音", "5. 1920×1080 清晰可读"],
    ["0 掉帧确定录制", "Python + C++17", "3 组工科案例"],
    [(ASSETS/"images/f2_thumb_py.jpg", "Python 梯度下降大屏"), (ASSETS/"images/f2_thumb_cpp.jpg", "C++17 快速排序实跑"), (ASSETS/"images/f2_thumb_pid.jpg", "PID 控制器调参仿真")],
), encoding="utf-8")

# SVG 3: F3 Multilingual Sync
(ASSETS / "svg/fig_v6_03_multilingual.svg").write_text(build_4step_svg(
    "第 1 步 · 母版讲稿与 PPTX 译制",
    [
        ("① 统一中文母版源稿", "#eff6ff", ["输入 74s 女讲师母版讲稿", "与可编辑原生 .pptx 课件"], "#bfdbfe"),
        ("② OOXML 原位文本替换", "#f0fdf4", ["直接修改幻灯片 XML 段落文本", "保留原排版、图形与数学公式"], "#bbf7d0"),
        ("③ 法/日/英三语零残留", "#f8fafc", ["9 处正文段落完整翻译", "CODE:法语/英语中文残留 = 0"], "#cbd5e1"),
    ],
    "第 2 步 · 保留原声线跨语种配音",
    [
        ("① 零样本声线提取", "#f0fdfa", ["提取母版女讲师原声声学特征", "跨语种保持同一位老师音色"], "#99f6e4"),
        ("② 日语读音专项切分", "#fffbeb", ["fugashi 词法分析转标准假名", "配合 CosyVoice 3 日语指令合成"], "#fde68a"),
        ("③ 三语广播级响度统一", "#eff6ff", ["法语 25.0s / 日语 33.5s / 英语", "CODE:统一 -16 LUFS 响度"], "#bfdbfe"),
    ],
    "第 3 步 · 多语种动态课件与字幕",
    [
        ("① 动态 HTML 多字体映射", "#faf5ff", ["日语内嵌 SmartCourseJP 字体", "消除方块缺字与单字孤立换行"], "#ddd6fe"),
        ("② 按语种时长自适应重录", "#f8fafc", ["依据外语语速重算翻页时间点", "虚拟时钟 30fps 零掉帧重录"], "#cbd5e1"),
        ("③ 全身嘴型脚本已就绪", "#f0fdf4", ["待远端共享 GPU 显存释放后", "可直接驱动三语全身嘴型重绘"], "#bbf7d0"),
    ],
    "第 4 步 · 三语同步成片与四语对比",
    ["1. 法语 25s 课件字幕", "2. 日语 33.5s 课件字幕", "3. 英语 29s 课件字幕", "4. 四语同句声线试听", "5. 同步交付可编 PPTX"],
    ["中/英/法/日四语", "同一女讲师声线", "盲听与看图全过"],
    [(ASSETS/"posters/f3_c1_fr_synced.jpg", "法语同步课件与字幕"), (ASSETS/"posters/f3_c2_ja_synced.jpg", "日语同步课件与字幕"), (ASSETS/"posters/f3_c3_en_synced.jpg", "英语同步课件与字幕")],
), encoding="utf-8")

# SVG 4: F5 Cross-Room Relighting
(ASSETS / "svg/fig_v6_04_relighting.svg").write_text(build_4step_svg(
    "第 1 步 · 教室环境与大屏逐帧采样",
    [
        ("① 教室背景墙面色温估计", "#eff6ff", ["自动采样教室墙面中位色彩", "识别暖木讲厅或冷白电子白板"], "#bfdbfe"),
        ("② 大屏边缘色彩实时读取", "#f0fdf4", ["逐帧读取屏幕靠近讲师侧像素", "提取当前页面主色与亮度"], "#bbf7d0"),
        ("③ 指数平滑防画面闪烁", "#f8fafc", ["对大屏色彩做时间平滑滤波", "CODE:EMA 系数 = 0.80–0.82"], "#cbd5e1"),
    ],
    "第 2 步 · 讲师前景柔和重打光",
    [
        ("① 整体环境色温匹配", "#f0fdfa", ["消除棚拍偏黄或偏冷色差", "使肤色与服装自然融入教室"], "#99f6e4"),
        ("② 靠屏一侧轮廓边缘反光", "#eff6ff", ["基于透明通道梯度计算左轮廓", "向肩部、衣袖与脸颊投射微光"], "#bfdbfe"),
        ("③ 保护人物肤色不过曝", "#fffbeb", ["限制色偏幅度与高光上限", "防止人脸发青或服装色彩失真"], "#fde68a"),
    ],
    "第 3 步 · 地板反光与分层合成",
    [
        ("① 大屏下方地板微弱倒影", "#faf5ff", ["提取大屏底边图像垂直翻转", "高斯模糊后低透明叠至地板"], "#ddd6fe"),
        ("② 叠加脚底接触阴影", "#f8fafc", ["保留原有脚底落地阴影层", "保持立体站立感不悬空"], "#cbd5e1"),
        ("③ 纯 CPU 实时帧级处理", "#f0fdf4", ["切换教室时无需重算人像视频", "支持深蓝屏、白板与彩屏追色"], "#bbf7d0"),
    ],
    "第 4 步 · 三类教室前后分屏对照",
    ["1. 现代科学深蓝航天讲厅", "2. 教室纯白日光电子白板", "3. 暗木报告厅金融彩屏", "4. 肤色自然、零边缘闪烁", "5. 1:1 放大特写均已核验"],
    ["3 类光影环境", "动态追色边缘光", "纯 CPU 免重算"],
    [(ASSETS/"images/f5_thumb_aero.jpg", "深蓝航天讲厅反光"), (ASSETS/"images/f5_thumb_wb.jpg", "纯白电子白板校正"), (ASSETS/"images/f5_thumb_fin.jpg", "木厅金融彩屏追色")],
), encoding="utf-8")

# SVG 5: F6 Embedded Media Auto-Mixer
(ASSETS / "svg/fig_v6_05_mixer.svg").write_text(build_4step_svg(
    "第 1 步 · 双音轨分离与同步输入",
    [
        ("① PPT 内嵌视频原声轨", "#eff6ff", ["自动提取嵌入视频自带音轨", "保留物理实验音效或示范原声"], "#bfdbfe"),
        ("② 讲师同步解说音轨", "#f0fdf4", ["读取播音级女讲师解说音轨", "统一重采样至 24 kHz 单声道"], "#bbf7d0"),
        ("③ 防止双轨重叠打架", "#f8fafc", ["解决传统录课两路声音混杂", "听不清老师讲解或丢原声问题"], "#cbd5e1"),
    ],
    "第 2 步 · 说话能量包络实时检测",
    [
        ("① 短时能量语音活动检测", "#f0fdfa", ["以 20 Hz 精度定位说话区间", "准确识别句间自然停顿空隙"], "#99f6e4"),
        ("② 平滑起落包络曲线", "#eff6ff", ["设定柔和的压低与回升时间", "消除突兀切音与咔哒爆音"], "#bfdbfe"),
        ("③ 支持自定义独播窗口", "#fffbeb", ["可指定前几秒仅播实验原声", "窗口结束后自动切回讲师点评"], "#fde68a"),
    ],
    "第 3 步 · 三种混音模式与响度统一",
    [
        ("① 模式一：原声完全静音", "#faf5ff", ["内嵌原声压至 -80 dB", "仅保留清晰讲师配音"], "#ddd6fe"),
        ("② 模式二：开口自动压低", "#f0fdf4", ["说话压低 -15/-16 dB", "停顿期自动回升至 -2/-3 dB"], "#bbf7d0"),
        ("③ 模式三：独播与点评交替", "#f8fafc", ["0.5–4.3 s 原声 0 dB 独播", "CODE:全程统一 -16 LUFS"], "#cbd5e1"),
    ],
    "第 4 步 · 四组混音实测与包络验证",
    ["1. 静音原声纯净解说", "2. 机器人 -15 dB 压低", "3. 独播与点评自动切换", "4. 物理拍频 -16 dB 压低", "5. 全部亲听零爆音"],
    ["3 种混音模式", "2 类实验声源", "严格 -16 LUFS"],
    [(ASSETS/"images/f6_mixer_envelopes.jpg", "三模式增益包络验证"), (ASSETS/"posters/f6_c2_duck_robot.jpg", "机器人实验压低成片"), (ASSETS/"posters/f6_c4_duck_acoustic.jpg", "物理拍频实验混音")],
), encoding="utf-8")

# SVG 6: F8 Content QA & Quiz Bridge
(ASSETS / "svg/fig_v6_06_content_quiz.svg").write_text(build_4step_svg(
    "第 1 步 · 多学科课件内容确定性核查",
    [
        ("① 算式与单位自动验算", "#eff6ff", ["解析页面全部四则运算公式", "核验数值结果与千元/万元换算"], "#bfdbfe"),
        ("② 示例代码真机编译运行", "#f0fdf4", ["沙箱实跑 Python 与 g++ C++", "拦截除零异常与缺少分号错误"], "#bbf7d0"),
        ("③ 10 / 10 跨学科命中", "#f8fafc", ["覆盖 AI、航天轨道、量化金融", "CODE:错误样本 P0 拦截 100%"], "#cbd5e1"),
    ],
    "第 2 步 · 词级时间戳自动挂测验点",
    [
        ("① 读取母版词级时间清单", "#f0fdfa", ["定位每个知识页最后一句末尾", "避免在讲师话说到一半时打断"], "#99f6e4"),
        ("② 自动计算三个弹窗时刻", "#eff6ff", ["Q1 线性回归：22.964 s", "Q2 单位换算：48.064 s / Q3 72.182 s"], "#bfdbfe"),
        ("③ 衔接既有互动测验引擎", "#fffbeb", ["直接对接 course_studio.py", "与 quiz_remediation.py 模块"], "#fde68a"),
    ],
    "第 3 步 · 错题分支同声线回讲与导出",
    [
        ("① 误选触发定向错题讲解", "#faf5ff", ["学生错选 A（6988 万元）时", "自动弹出错因解析并播放语音"], "#ddd6fe"),
        ("② 同声线女讲师实时配音", "#f0fdf4", ["CosyVoice 3 生成 10.9 秒解析", "音色与主讲课程保持一致"], "#bbf7d0"),
        ("③ 一键打包 SCORM 1.2", "#f8fafc", ["生成 imsmanifest.xml 与交互页", "可直接导入高校在线教学平台"], "#cbd5e1"),
    ],
    "第 4 步 · 实测核查、交互界面与导出包",
    ["1. 6 组公式验算全中", "2. 4 组代码实跑全中", "3. 3 处测验点精准定位", "4. 10.9s 错题女声通过", "5. 446 KB SCORM 实包"],
    ["10/10 内容核查", "同声线错题语音", "SCORM 1.2 实测"],
    [(ASSETS/"images/f8_quiz_popup_ui.png", "测验弹窗与 10/10 核查"), (ASSETS/"images/f1_thumb_stage.jpg", "74s 母版词级挂点源"), (ASSETS/"images/f2_thumb_cpp.jpg", "C++ 代码编译校验源")],
), encoding="utf-8")

# ---------------------------------------------------------------------------
# 5. Generate 15-Slide Exact-Same-Style index.html
# ---------------------------------------------------------------------------
print("[3] Writing 15-slide Reveal.js index.html (exact clean.css style)...", flush=True)

INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>智课工坊：六项扩展教学能力设计与多场景实测 — 冯赫</title>
  <link rel="stylesheet" href="./vendor/reset.css" />
  <link rel="stylesheet" href="./vendor/reveal.css" />
  <link rel="stylesheet" href="./vendor/white.css" />
  <link rel="stylesheet" href="./vendor/clean.css" />
</head>
<body>
  <div class="reveal">
    <div class="slides">

      <!-- Slide 1 (#/0): Cover -->
      <section id="title-slide">
        <div class="cover-card">
          <h1 class="cover-title">智课工坊：六项扩展教学能力<br/>设计与多场景实测</h1>
          <div class="cover-divider"></div>
          <div class="cover-meta">
            <strong>冯赫</strong> &nbsp;·&nbsp; 哈尔滨工业大学 计算学部 &nbsp;·&nbsp; 2026 年 12 月
          </div>
        </div>
      </section>

      <!-- Slide 2 (#/1): Directory -->
      <section>
        <div class="page-header">
          <h2 class="page-title">内容目录</h2>
        </div>
        <div class="toc-grid">
          <a class="toc-card" href="#/2">
            <div class="toc-num">01</div>
            <div class="toc-name">讲师指尖跟随的实时板书标注</div>
            <div class="toc-papers">自动提取指向时间窗、课件层矢量教鞭叠加与三场景跨学科实测</div>
          </a>
          <a class="toc-card" href="#/4">
            <div class="toc-num">02</div>
            <div class="toc-name">代码演示与实验终端 30fps 无掉帧录制</div>
            <div class="toc-papers">沙箱真实运行 Python / C++ 代码、虚拟时钟采样与三类工科实测</div>
          </a>
          <a class="toc-card" href="#/6">
            <div class="toc-num">03</div>
            <div class="toc-name">同声线多语种课程同步重制</div>
            <div class="toc-papers">PPTX、动态课件、字幕与同声线法/日/英播音同步及四语对比试听</div>
          </a>
          <a class="toc-card" href="#/8">
            <div class="toc-num">04</div>
            <div class="toc-name">跨教室自动重打光与大屏边缘反光</div>
            <div class="toc-papers">教室环境色温校正、大屏实时追色轮廓反光与三类教室前后对照</div>
          </a>
          <a class="toc-card" href="#/10">
            <div class="toc-num">05</div>
            <div class="toc-name">PPT 内嵌视频原声与讲师解说自动混音</div>
            <div class="toc-papers">说话能量包络检测、三种混音模式与物理拍频实验音频实测</div>
          </a>
          <a class="toc-card" href="#/12">
            <div class="toc-num">06</div>
            <div class="toc-name">教学内容核查、随堂测验与错题分支回讲</div>
            <div class="toc-papers">跨学科算式与代码真机校验、词级测验弹窗、同声线错题语音与 SCORM 1.2</div>
          </a>
          <a class="toc-card" href="#/14">
            <div class="toc-num">07</div>
            <div class="toc-name">六项扩展功能实测汇总与当前存在的问题</div>
            <div class="toc-papers">19 组实测案例指标总表、硬件资源限制说明与待改进方向</div>
          </a>
        </div>
      </section>

      <!-- Slide 3 (#/2): Module 01 (1/2) -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">01 讲师指尖跟随的实时板书标注 (1/2)：指向提取与课件层叠加</h2>
            <div class="paper-en-sub">Lecturer Pointing Interval Extraction &amp; Zero-GPU Courseware-Layer Vector Annotation</div>
          </div>
        </div>
        <div class="poster-grid">
          <div class="k-card left-summary-card">
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>自动提取讲师指向动作</span></div>
              <ul class="k-list">
                <li><strong>前景轮廓指向检测</strong>：直接分析已有全身讲师视频前景，逐帧追踪靠近大屏一侧的手部伸展距离，自动定位全部抬手指向时段（74 秒女讲师母版检出 <span class="num-hi">6 段</span>，23 秒男讲师航天课检出 <span class="num-hi">1 段</span>）。</li>
                <li><strong>零重算讲师视频</strong>：板书标注完全渲染在动态课件图层内，再与原有透明讲师前景合成，避免重新调用显卡生成人物画面。</li>
              </ul>
            </div>
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>五类矢量教鞭笔触与跨场景适配</span></div>
              <ul class="k-list">
                <li><strong>随讲稿渐进绘制</strong>：支持渐进箭头、椭圆红圈、双下划线、半透明荧光笔高亮与末端红色激光点，按讲稿时间戳逐帧平滑画出。</li>
                <li><strong>暗屏与白板通用</strong>：同一套标注模块同时适配深色航天轨道大屏、暖木报告厅与纯白高反差电子白板，不遮挡人物手臂。</li>
              </ul>
            </div>
          </div>
          <div class="right-visual-stack">
            <div class="k-card compact" style="flex: 1.24;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>讲师指尖跟随的实时板书标注四步流程</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/svg/fig_v6_01_live_board.svg" alt="讲师指尖跟随的实时板书标注四步流程图" /></div>
            </div>
            <div class="k-card compact" style="flex: 0.94;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>三组跨学科与双场景标注帧抽检</span>
                <span class="k-hint">点击任意子图放大查看细节</span>
              </div>
              <div class="v-grid-3-eq">
                <div class="v-item">
                  <div class="fig-box"><img src="./assets/images/f1_thumb_stage.jpg" alt="AI 报告厅大屏标注抽帧" /></div>
                  <div class="v-cap">案例 1：AI 报告厅大屏红圈与荧光高亮</div>
                </div>
                <div class="v-item">
                  <div class="fig-box"><img src="./assets/images/f1_thumb_wb.jpg" alt="AI 电子白板标注抽帧" /></div>
                  <div class="v-cap">案例 2：电子白板谷底圈选与指向箭头</div>
                </div>
                <div class="v-item">
                  <div class="fig-box"><img src="./assets/images/f1_thumb_aero.jpg" alt="航天男讲师标注抽帧" /></div>
                  <div class="v-cap">案例 3：航天轨道男讲师变轨轨迹标注</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 4 (#/3): Module 01 (2/2) -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">01 讲师指尖跟随的实时板书标注 (2/2)：三场景实测成片</h2>
            <div class="paper-en-sub">Three Cross-Scene &amp; Cross-Lecturer Live Board Annotation Demos (Independent Playback)</div>
          </div>
        </div>
        <div class="k-card compact" style="flex: 1;">
          <div class="k-block-title">
            <span><span class="accent-dot"></span>报告厅大屏、电子白板与航天男讲师实测成片（每段视频可独立点击播放与开关声音）</span>
          </div>
          <div class="v-grid-2x2">
            <div class="v-item">
              <video src="./assets/videos/f1_c1_ai_stage.mp4" poster="./assets/posters/f1_c1_ai_stage.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 1 · AI 报告厅三页精华（21 s，14 组标注）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f1_c2_ai_whiteboard.mp4" poster="./assets/posters/f1_c2_ai_whiteboard.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 2 · AI 电子白板融合版（21 s，同讲师免重算）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f1_c3_aerospace_male.mp4" poster="./assets/posters/f1_c3_aerospace_male.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 3 · 航天霍曼变轨男讲师（23 s，7 组轨迹标注）</div>
            </div>
            <div class="k-card compact" style="justify-content:center;gap:10px;background:#F8FAFC;">
              <div class="k-block-title" style="font-size:19px !important;"><span><span class="accent-dot"></span>三组板书标注量化实测记录</span></div>
              <table class="k-table dense">
                <thead><tr><th>案例场景</th><th>检出指向段</th><th>标注数</th><th>GPU 重算</th></tr></thead>
                <tbody>
                  <tr><td>AI 报告厅女讲师</td><td>6 段（74 s）</td><td>14 组</td><td class="num-hi">0 秒</td></tr>
                  <tr><td>AI 电子白板女讲师</td><td>6 段（74 s）</td><td>14 组</td><td class="num-hi">0 秒</td></tr>
                  <tr><td>航天讲厅男讲师</td><td>1 段（23 s）</td><td>7 组</td><td class="num-hi">0 秒</td></tr>
                </tbody>
              </table>
              <div class="metric-note">全部 3 组视频均经逐帧看图确认：箭头、红圈、下划线与荧光高亮准确落位在公式、曲线与变轨弧线上，不遮挡人物身体与手部。</div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 5 (#/4): Module 02 (1/2) -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">02 代码演示与实验终端无掉帧录制 (1/2)：真机实跑与虚拟时钟</h2>
            <div class="paper-en-sub">Sandboxed Real Execution (Python &amp; C++17) with Virtual-Clock 30fps Deterministic Capture</div>
          </div>
        </div>
        <div class="poster-grid">
          <div class="k-card left-summary-card">
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>沙箱真实编译运行，杜绝假终端输出</span></div>
              <ul class="k-list">
                <li><strong>真实命令输出驱动画面</strong>：代码演示画面中的终端日志与可视化曲线，全部来自远端服务器真实运行 <code>python3</code> 与 <code>g++ -O2 -std=c++17</code> 得到的标准输出。</li>
                <li><strong>逐行输入与关键行聚焦</strong>：程序按讲稿进度逐字敲出代码，在讲解核心算法或调节仿真参数时自动高亮对应代码行。</li>
              </ul>
            </div>
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>30fps 虚拟时钟零掉帧采集</span></div>
              <ul class="k-list">
                <li><strong>稳定帧间隔</strong>：无头浏览器按每帧精确 <code>1/30 s</code> 手动步进渲染，三组工科案例实测均为 <span class="num-hi">0 掉帧</span>（Python 480 帧、C++ 450 帧、PID 450 帧）。</li>
                <li><strong>大屏与全屏双形态</strong>：既可嵌入报告厅大屏与全身讲师同框，也可全屏 1080p 清晰展示密集代码与实时图表。</li>
              </ul>
            </div>
          </div>
          <div class="right-visual-stack">
            <div class="k-card compact" style="flex: 1.24;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>代码真实执行、可视化编排与 30fps 确定性录制流程</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/svg/fig_v6_02_code_demo.svg" alt="代码与实验终端 30fps 录制四步流程图" /></div>
            </div>
            <div class="k-card compact" style="flex: 0.94;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>三类工科代码与实验界面抽检</span>
                <span class="k-hint">点击任意子图放大查看细节</span>
              </div>
              <div class="v-grid-3-eq">
                <div class="v-item">
                  <div class="fig-box"><img src="./assets/images/f2_thumb_py.jpg" alt="Python 梯度下降大屏" /></div>
                  <div class="v-cap">案例 1：Python 梯度下降（嵌入大屏）</div>
                </div>
                <div class="v-item">
                  <div class="fig-box"><img src="./assets/images/f2_thumb_cpp.jpg" alt="C++17 快速排序" /></div>
                  <div class="v-cap">案例 2：C++17 快速排序（g++ -O2）</div>
                </div>
                <div class="v-item">
                  <div class="fig-box"><img src="./assets/images/f2_thumb_pid.jpg" alt="PID 控制器仿真调参" /></div>
                  <div class="v-cap">案例 3：PID 控制器三组参数阶跃响应</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 6 (#/5): Module 02 (2/2) -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">02 代码演示与实验终端无掉帧录制 (2/2)：三类工科实测成片</h2>
            <div class="paper-en-sub">Python Gradient Descent, C++17 QuickSort &amp; PID Control Parameter-Tuning Recordings</div>
          </div>
        </div>
        <div class="k-card compact" style="flex: 1;">
          <div class="k-block-title">
            <span><span class="accent-dot"></span>三组工科代码与仿真实验 30fps 录制结果（含同步真人解说，独立控制播放）</span>
          </div>
          <div class="v-grid-2x2">
            <div class="v-item">
              <video src="./assets/videos/f2_c1_py_gd_stage.mp4" poster="./assets/posters/f2_c1_py_gd_stage.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 1 · Python 梯度下降大屏合成（16 s，女讲师同框）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f2_c2_cpp_quicksort.mp4" poster="./assets/posters/f2_c2_cpp_quicksort.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 2 · C++17 快速排序与分区柱状图（15 s，女声解说）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f2_c3_pid_tuning.mp4" poster="./assets/posters/f2_c3_pid_tuning.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 3 · PID 控制器阻尼调参实验（15 s，男声解说）</div>
            </div>
            <div class="k-card compact" style="justify-content:center;gap:10px;background:#F8FAFC;">
              <div class="k-block-title" style="font-size:19px !important;"><span><span class="accent-dot"></span>真机沙箱执行与 30fps 录制检验</span></div>
              <table class="k-table dense">
                <thead><tr><th>工科课程案例</th><th>编译 / 解释器</th><th>实录帧数</th><th>掉帧</th></tr></thead>
                <tbody>
                  <tr><td>梯度下降算法</td><td>Python 3.11 (exit 0)</td><td>480 / 480</td><td class="num-hi">0</td></tr>
                  <tr><td>快速排序原位分区</td><td>g++ -O2 C++17 (exit 0)</td><td>450 / 450</td><td class="num-hi">0</td></tr>
                  <tr><td>PID 阻尼调参仿真</td><td>Python + NumPy (exit 0)</td><td>450 / 450</td><td class="num-hi">0</td></tr>
                </tbody>
              </table>
              <div class="metric-note">三组实录最大帧间隔偏差均为 0.67 微秒，终端日志与右侧动态曲线 100% 由远端真机运行标准输出驱动，男女播音解说均已亲自试听通过。</div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 7 (#/6): Module 03 (1/2) -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">03 同声线多语种课程同步重制 (1/2)：四层同步与四语同句试听</h2>
            <div class="paper-en-sub">Synchronized PPTX, Dynamic Courseware, SRT &amp; Same-Speaker Multilingual Voice Synthesis</div>
          </div>
        </div>
        <div class="poster-grid">
          <div class="k-card left-summary-card">
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>文本、PPTX、动效与配音四层同步</span></div>
              <ul class="k-list">
                <li><strong>源稿与动态课件同步翻译</strong>：原位替换可编辑 <code>.pptx</code> 段落文字并同步生成多语种动态 HTML 课件，法语与英语实现 <span class="num-hi">0 中文残留</span>，日语内嵌 <code>SmartCourseJP</code> 字体消除缺字与单字换行。</li>
                <li><strong>日语专有读音修正</strong>：实测中直接输入汉字给 <code>CosyVoice 3</code> 会触发中文读音混淆，现通过 <code>fugashi</code> 将日语汉字转为标准假名读音再结合日语指令合成，听检发音清晰准确。</li>
              </ul>
            </div>
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>同句四语声线对比（同一位女讲师）</span></div>
              <div class="audio-rows-wrap">
                <div class="audio-row">
                  <span class="audio-lbl">中文母版原声</span>
                  <audio src="./assets/audio/f3_s1_zh.wav" controls preload="metadata" style="width:100%;height:32px;"></audio>
                </div>
                <div class="audio-row">
                  <span class="audio-lbl">英语同声线</span>
                  <audio src="./assets/audio/f3_s1_en.wav" controls preload="metadata" style="width:100%;height:32px;"></audio>
                </div>
                <div class="audio-row">
                  <span class="audio-lbl">法语同声线</span>
                  <audio src="./assets/audio/f3_s1_fr.wav" controls preload="metadata" style="width:100%;height:32px;"></audio>
                </div>
                <div class="audio-row">
                  <span class="audio-lbl">日语同声线</span>
                  <audio src="./assets/audio/f3_s1_ja.wav" controls preload="metadata" style="width:100%;height:32px;"></audio>
                </div>
              </div>
            </div>
          </div>
          <div class="right-visual-stack">
            <div class="k-card compact" style="flex: 1.24;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>同一母版课程同步生成法语、日语与英语教学包流程</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/svg/fig_v6_03_multilingual.svg" alt="多语种同步重制四步流程图" /></div>
            </div>
            <div class="k-card compact" style="flex: 0.94;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>法语与日语 1080p 动态课件排版与字体核查</span>
                <span class="k-hint">点击大图可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/images/f3_courseware_4f.jpg" alt="法语与日语动态课件四联核查图" /></div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 8 (#/7): Module 03 (2/2) -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">03 同声线多语种课程同步重制 (2/2)：法语、日语与英语实测成片</h2>
            <div class="paper-en-sub">French, Japanese &amp; English Synchronized 1080p Courseware, Same-Speaker Audio &amp; Subtitles</div>
          </div>
        </div>
        <div class="k-card compact" style="flex: 1;">
          <div class="k-block-title">
            <span><span class="accent-dot"></span>三语同步动态课件、同声线女讲师配音与对应外语字幕成片</span>
            <span class="k-hint">注：远端共享显卡当前空闲显存仅 2.0 GiB，全身嘴型重绘待显存释放后执行</span>
          </div>
          <div class="v-grid-2x2">
            <div class="v-item">
              <video src="./assets/videos/f3_c1_fr_synced.mp4" poster="./assets/posters/f3_c1_fr_synced.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 1 · 法语版（25.0 s，PPTX / 动效 / 字幕 / 语音同步）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f3_c2_ja_synced.mp4" poster="./assets/posters/f3_c2_ja_synced.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 2 · 日语版（33.5 s，fugashi 读音 + SmartCourseJP）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f3_c3_en_synced.mp4" poster="./assets/posters/f3_c3_en_synced.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 3 · 英语版（29.0 s，同步动态课件 + 同声线女声）</div>
            </div>
            <div class="k-card compact" style="justify-content:center;gap:10px;background:#F8FAFC;">
              <div class="k-block-title" style="font-size:19px !important;"><span><span class="accent-dot"></span>三语同步教学包资产与检验明细</span></div>
              <table class="k-table dense">
                <thead><tr><th>语种</th><th>时长 / 帧数</th><th>可编 PPTX</th><th>听检与字体</th></tr></thead>
                <tbody>
                  <tr><td>法语 (fr-FR)</td><td>25.0 s / 750 帧</td><td>9/9 段（0 中文）</td><td class="num-hi">亲听通过</td></tr>
                  <tr><td>日语 (ja-JP)</td><td>33.5 s / 1005 帧</td><td>9/9 段替换</td><td class="num-hi">亲听通过</td></tr>
                  <tr><td>英语 (en-US)</td><td>29.0 s / 870 帧</td><td>9/9 段（0 中文）</td><td class="num-hi">亲听通过</td></tr>
                </tbody>
              </table>
              <div class="metric-note">说明：三语配音均完整保留母版女讲师声线，PyAsk 读音均通过人工听审；全身对口型脚本已就绪，待远端共享显卡显存释放（当前仅余 2.0 GiB）后补齐人像重绘。</div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 9 (#/8): Module 04 (1/2) — F5 Relighting -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">04 跨教室自动重打光与大屏边缘反光 (1/2)：环境色温与追色原理</h2>
            <div class="paper-en-sub">Scene Ambient Color Matching, Real-Time Screen-Edge Rim Light &amp; Floor Reflection</div>
          </div>
        </div>
        <div class="poster-grid">
          <div class="k-card left-summary-card">
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>解决人像与新教室光照割裂</span></div>
              <ul class="k-list">
                <li><strong>墙面环境色温自适应</strong>：自动读取目标教室墙面主色与亮度，把原棚拍偏暖黄或偏冷的人像校正为与当前教室一致的环境色调。</li>
                <li><strong>动态大屏边缘反光</strong>：逐帧提取大屏靠近讲师一侧的边缘色彩（经时间平滑防止闪烁），向讲师朝向大屏的左肩、袖口与脸颊边缘叠加柔和彩色轮廓光。</li>
              </ul>
            </div>
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>地板倒影与纯 CPU 帧级处理</span></div>
              <ul class="k-list">
                <li><strong>地板微弱屏幕反光</strong>：在木地板大屏下方叠加低透明度模糊倒影，并保留原有脚底接触阴影，增强空间真实感。</li>
                <li><strong>免显卡快速换场景</strong>：全部重打光计算在 CPU 上完成，切换教室或更换课件底色时无需重新生成人像视频。</li>
              </ul>
            </div>
          </div>
          <div class="right-visual-stack">
            <div class="k-card compact" style="flex: 1.24;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>跨教室自动重打光、边缘反光与地板倒影四步流程</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/svg/fig_v6_04_relighting.svg" alt="跨教室重打光与边缘反光四步流程图" /></div>
            </div>
            <div class="k-card compact" style="flex: 0.94;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>1:1 肩部与面部边缘反光前后放大特写（深蓝航天屏）</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/images/f5_relight_1to1.jpg" alt="重打光前后 1:1 边缘反光放大特写" /></div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 10 (#/9): Module 04 (2/2) — F5 Relighting Demos -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">04 跨教室自动重打光与大屏边缘反光 (2/2)：三类教室分屏对照</h2>
            <div class="paper-en-sub">Before-vs-After Split Comparisons Across Dark-Blue Hall, White Electronic Board &amp; Wood Hall</div>
          </div>
        </div>
        <div class="k-card compact" style="flex: 1;">
          <div class="k-block-title">
            <span><span class="accent-dot"></span>三类不同光照环境的左右分屏对照成片（左：直接抠像合成 / 右：自动重打光与反光）</span>
          </div>
          <div class="v-grid-2x2">
            <div class="v-item">
              <video src="./assets/videos/f5_c1_aerospace_split.mp4" poster="./assets/posters/f5_c1_aerospace_split.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 1 · 现代科学讲厅 + 深蓝航天屏青蓝边缘反光分屏</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f5_c2_whiteboard_split.mp4" poster="./assets/posters/f5_c2_whiteboard_split.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 2 · 纯白电子白板日光校正分屏（消除棚拍偏黄）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f5_c3_finance_split.mp4" poster="./assets/posters/f5_c3_finance_split.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 3 · 暗木报告厅男讲师暖木色温融合与地板反光分屏</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f5_c4_aerospace_full.mp4" poster="./assets/posters/f5_c4_aerospace_full.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 4 · 深蓝航天讲厅重打光完整全景成片（含地板倒影）</div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 11 (#/10): Module 05 (1/2) — F6 Embedded Media Mixer -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">05 内嵌视频原声与讲师解说自动混音 (1/2)：包络压低与响度统一</h2>
            <div class="paper-en-sub">Speech-Envelope Sidechain Ducking, Solo Alternation &amp; -16 LUFS Loudness Normalization</div>
          </div>
        </div>
        <div class="poster-grid">
          <div class="k-card left-summary-card">
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>三种教学混音策略按需切换</span></div>
              <ul class="k-list">
                <li><strong>模式 1（原声静音）</strong>：将 PPT 内嵌视频原声压低至 <span class="num-hi">-80 dB</span>，只保留讲师同步配音，适合无需原声的背景动画。</li>
                <li><strong>模式 2（开口自动压低）</strong>：检测到讲师开口时平滑压低内嵌原声 <span class="num-hi">-15 至 -16 dB</span>，停顿期自动回升至 <span class="num-hi">-2 至 -3 dB</span>。</li>
                <li><strong>模式 3（独播与点评交替）</strong>：前 <code>0.5–4.3 s</code> 保持 <code>0 dB</code> 播放实验原声，窗口结束平滑切入讲师点评。</li>
              </ul>
            </div>
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>广播级响度统一与零爆音检验</span></div>
              <ul class="k-list">
                <li><strong>全程统一 -16 LUFS</strong>：所有混音成片自动执行响度对齐与峰值限制，经两类声源（机器人实验音与 440/444 Hz 物理拍频波）四组实听，过渡平滑无咔哒声。</li>
              </ul>
            </div>
          </div>
          <div class="right-visual-stack">
            <div class="k-card compact" style="flex: 1.18;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>内嵌视频原声与讲师语音自动混音四步流程</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/svg/fig_v6_05_mixer.svg" alt="内嵌视频与讲师语音混音四步流程图" /></div>
            </div>
            <div class="k-card compact" style="flex: 1.0;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>三种混音策略的实时增益包络与混合波形实测图</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/images/f6_mixer_envelopes.jpg" alt="三种混音策略增益包络曲线图" /></div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 12 (#/11): Module 05 (2/2) — F6 4 Real Mixed Videos -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">05 内嵌视频原声与讲师解说自动混音 (2/2)：四组混音实测成片</h2>
            <div class="paper-en-sub">Four Independently Playable Mixed Stage Clips (Three Policies &amp; Two Lab Audio Sources)</div>
          </div>
        </div>
        <div class="k-card compact" style="flex: 1;">
          <div class="k-block-title">
            <span><span class="accent-dot"></span>三种混音模式与两类物理实验声源实测对比（点击各自声音按钮直接听辨压低效果）</span>
          </div>
          <div class="v-grid-2x2">
            <div class="v-item">
              <video src="./assets/videos/f6_c1_mute.mp4" poster="./assets/posters/f6_c1_mute.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 1 · 模式一：静音内嵌原声（-80 dB，纯净讲师解说）</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f6_c2_duck_robot.mp4" poster="./assets/posters/f6_c2_duck_robot.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 2 · 模式二：机器人实验音效开口自动压低 -15 dB</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f6_c3_alternate_solo.mp4" poster="./assets/posters/f6_c3_alternate_solo.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 3 · 模式三：0.5–4.3 s 实验原声独播后切入讲师点评</div>
            </div>
            <div class="v-item">
              <video src="./assets/videos/f6_c4_duck_acoustic.mp4" poster="./assets/posters/f6_c4_duck_acoustic.jpg" controls playsinline preload="metadata"></video>
              <div class="v-cap">案例 4 · 物理 440/444 Hz 拍频共振声自动压低 -16 dB</div>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 13 (#/12): Module 06 (1/2) — F8 Content QA & Quiz Bridge -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">06 教学内容核查、随堂测验与错题回讲 (1/2)：架构与 10 项校验实测</h2>
            <div class="paper-en-sub">Deterministic Formula &amp; Code Verification, Word-Timestamp Quiz Anchoring &amp; Remediation</div>
          </div>
        </div>
        <div class="poster-grid">
          <div class="k-card left-summary-card">
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>整合既有互动模块并补齐确定性核查</span></div>
              <ul class="k-list">
                <li><strong>衔接仓库既有模块</strong>：新增 <code>content_quiz_bridge.py</code>，将已有 <code>course_studio.py</code>、<code>quiz_remediation.py</code> 与 <code>course_content_review.py</code> 直接接入新版高清母版时间轴。</li>
                <li><strong>确定性算式与代码检验</strong>：在原大模型文稿审校之外，增加零幻觉的公式四则验算与 Python / C++ 沙箱真机编译运行检查，防止错误数值和跑不通的示例代码进入课堂。</li>
              </ul>
            </div>
            <div class="summary-section">
              <div class="k-block-title"><span><span class="accent-dot"></span>10 项跨学科正负样本校验结果</span></div>
              <table class="k-table dense">
                <thead>
                  <tr><th>检验维度与学科</th><th>样本数</th><th>命中率</th><th>处理动作</th></tr>
                </thead>
                <tbody>
                  <tr><td>AI / 航天 / 金融算式验算</td><td>3 正 + 3 错</td><td class="num-hi">6 / 6</td><td>错误项 P0 拦截</td></tr>
                  <tr><td>Python / C++ 代码真机实跑</td><td>2 正 + 2 错</td><td class="num-hi">4 / 4</td><td>报错项 P0 拦截</td></tr>
                  <tr class="ours"><td>词级时间戳测验挂点映射</td><td>74 s 三页</td><td>3 / 3</td><td>句末精准暂停</td></tr>
                </tbody>
              </table>
            </div>
          </div>
          <div class="right-visual-stack">
            <div class="k-card compact" style="flex: 1.24;">
              <div class="k-block-title">
                <span><span class="accent-dot"></span>内容确定性核查、词级测验挂点与错题分支回讲流程</span>
                <span class="k-hint">点击图像可全屏放大</span>
              </div>
              <div class="fig-box"><img src="./assets/svg/fig_v6_06_content_quiz.svg" alt="教学内容核查与随堂测验四步流程图" /></div>
            </div>
            <div class="k-card compact" style="flex: 0.94;">
              <div class="k-block-title"><span><span class="accent-dot"></span>跨学科 10 项校验明细摘录（全量实测通过）</span></div>
              <table class="k-table dense">
                <thead>
                  <tr><th>编号</th><th>学科 / 语言</th><th>检查内容</th><th>实测判定</th></tr>
                </thead>
                <tbody>
                  <tr><td>M1 / M2</td><td>人工智能导论</td><td>3.65×181.6+34×1+2 = 698.84 vs 750.00</td><td>正常通过 / P0 拦截</td></tr>
                  <tr><td>M3 / M4</td><td>航天器轨道力学</td><td>霍曼变轨 2.44 + 1.47 = 3.91 vs 4.85 km/s</td><td>正常通过 / P0 拦截</td></tr>
                  <tr><td>M5 / M6</td><td>量化金融工程</td><td>净现金流 85.9 亿 vs 千元/万元换算错误</td><td>正常通过 / P0 拦截</td></tr>
                  <tr><td>C1 – C4</td><td>Python / C++17</td><td>梯度下降与快排 exit 0 vs 除零与缺分号</td><td>2 通过 / 2 P0 拦截</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 14 (#/13): Module 06 (2/2) — F8 Interactive UI + Remediation Voice + SCORM 1.2 -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">06 教学内容核查、随堂测验与错题回讲 (2/2)：界面实拍与错题语音</h2>
            <div class="paper-en-sub">Rendered Quiz &amp; Audit UI, Same-Speaker Female Remediation Audio &amp; SCORM 1.2 Package</div>
          </div>
        </div>
        <div class="split-54-46">
          <div class="k-card compact">
            <div class="k-block-title">
              <span><span class="accent-dot"></span>SCORM 1.2 随堂测验弹窗与 10/10 校验界面实拍</span>
              <span class="k-hint">点击全屏放大查看</span>
            </div>
            <div class="fig-box"><img src="./assets/images/f8_quiz_popup_ui.png" alt="随堂测验弹窗与十项校验界面实拍图" /></div>
          </div>
          <div class="col-stack">
            <div class="k-card compact" style="flex: 1;">
              <div class="k-block-title"><span><span class="accent-dot"></span>同声线女讲师错题定向回讲语音实测</span></div>
              <p class="audio-card-desc" style="margin: 6px 0 12px;">
                当学生在 <code>t = 48.064 s</code> 误选 A（6988 万元）时，系统自动弹出解析并播放由母版同声线女讲师实时合成的 10.9 秒定向回讲语音（-16 LUFS）：
              </p>
              <div class="audio-row" style="margin-bottom: 10px;">
                <span class="audio-lbl">Q2 错题回讲</span>
                <audio src="./assets/audio/f8_remediation_q2.wav" controls preload="metadata" style="width:100%;height:36px;"></audio>
              </div>
              <div class="formula-box">
                语音内容：“同学注意看单位换算，模型这里输出的是 6988 千元，除以 10 之后等于 698.8 万元，所以正确答案是 B。”
              </div>
            </div>
            <div class="k-card compact" style="flex: 1;">
              <div class="k-block-title"><span><span class="accent-dot"></span>标准 SCORM 1.2 导出包结构实测</span></div>
              <table class="k-table dense">
                <thead>
                  <tr><th>包内文件</th><th>用途与实测数据</th></tr>
                </thead>
                <tbody>
                  <tr><td><code>imsmanifest.xml</code></td><td>标准 SCORM 1.2 课程资源清单</td></tr>
                  <tr><td><code>quiz_data.json</code></td><td>3 处挂点：22.964 s / 48.064 s / 72.182 s</td></tr>
                  <tr><td><code>index.html</code></td><td>离线互动测验弹窗与错题分支播放器</td></tr>
                  <tr class="ours"><td><code>f8_smartcourse_scorm12.zip</code></td><td>实测压缩包 446 KB（含同声线解析音）</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <!-- Slide 15 (#/14): Summary & Current Issues -->
      <section>
        <div class="paper-header">
          <div class="paper-header-left">
            <h2 class="paper-main-title">07 六项扩展功能实测汇总与当前存在的问题</h2>
            <div class="paper-en-sub">Quantitative Verification Matrix Across 19 Test Cases &amp; Current Open Issues</div>
          </div>
        </div>
        <div class="split-54-46">
          <div class="k-card compact">
            <div class="k-block-title"><span><span class="accent-dot"></span>六项扩展能力 19 组实测案例汇总</span></div>
            <table class="k-table dense">
              <thead>
                <tr><th>扩展模块</th><th>实测案例数</th><th>核心实测指标与检验方式</th></tr>
              </thead>
              <tbody>
                <tr><td>01 实时板书标注</td><td>3 组</td><td>AI 报告厅/白板 + 航天男讲师；逐帧看图通过，零 GPU 重算</td></tr>
                <tr><td>02 代码终端录制</td><td>3 组</td><td>Python 梯度下降 + C++17 快排 + PID 仿真；全部 30fps 0 掉帧</td></tr>
                <tr><td>03 多语种同声线</td><td>3 语 + 4 音</td><td>法 25s / 日 33.5s / 英同步课件字幕与配音；全部亲听看图通过</td></tr>
                <tr><td>04 跨教室重打光</td><td>3 组</td><td>深蓝航天厅 / 纯白电子白板 / 暗木金融厅；1:1 边缘反光核查</td></tr>
                <tr><td>05 内嵌原声混音</td><td>4 组</td><td>静音 / -15 dB 压低 / 独播交替 / 物理拍频；-16 LUFS 亲听零爆音</td></tr>
                <tr><td>06 内容核查测验</td><td>3 类 10 项</td><td>6 算式 + 4 Python/C++ 全命中；3 挂点 + 错题女声 + SCORM 1.2</td></tr>
              </tbody>
            </table>
          </div>
          <div class="k-card compact">
            <div class="k-block-title"><span><span class="accent-dot"></span>当前存在的问题</span></div>
            <ul class="k-list" style="gap: 7px;">
              <li style="font-size:16.8px;line-height:1.45;"><strong>多语种全身对口型受限于共享显卡显存</strong>：当前远端 RTX 4090 被同宿主机其他容器占用 <code>46.5 / 49.1 GiB</code>，仅余 <code>2.0 GiB</code>，法/日/英全身 768×1344 口型脚本已就绪，待显存释放后执行。</li>
              <li style="font-size:16.8px;line-height:1.45;"><strong>外部静态课件板书坐标定位</strong>：动态 HTML 课件可直接读取元素坐标，但外部扫描图片或手绘 PDF 课件仍依赖文字检测框定位，复杂手写公式定位精度有待继续验证。</li>
              <li style="font-size:16.8px;line-height:1.45;"><strong>桌面图形实验软件覆盖边界</strong>：当前方案覆盖浏览器 IDE、终端与网页仿真，但对 MATLAB / SolidWorks 等独立桌面 GUI 软件仍需接入虚拟帧缓冲录屏支持。</li>
              <li style="font-size:16.8px;line-height:1.45;"><strong>跨教室重打光缺少三维法线投影</strong>：二维边缘反光可消除明显割裂，但在强聚光灯或大角度侧身讲台下，面部鼻梁与下颌阴影无法随虚拟光源方向重新生成。</li>
              <li style="font-size:16.8px;line-height:1.45;"><strong>混音暂未区分背景音效与真人对白</strong>：若内嵌视频本身含真人访谈，仅压低音量仍可能产生轻度语音干扰，此类场景需选用模式三（原声独播与讲师点评交替）。</li>
              <li style="font-size:16.8px;line-height:1.45;"><strong>代码沙箱核查仅覆盖轻量短脚本</strong>：依赖大型外部数据集或专用硬件驱动的课程示例代码，离线沙箱内目前仅做静态语法检查，无法验证完整运行结果。</li>
            </ul>
          </div>
        </div>
      </section>

    </div>
  </div>

  <!-- Fullscreen Image Lightbox -->
  <div id="zoom-overlay" aria-hidden="true">
    <img id="zoom-img" src="" alt="" />
    <div id="zoom-caption"></div>
  </div>

  <script src="./vendor/reveal.js"></script>
  <script src="./deck.js"></script>
</body>
</html>
"""

(SITE / "index.html").write_text(INDEX_HTML, encoding="utf-8")

# ---------------------------------------------------------------------------
# 6. Pack 100% self-contained single HTML (matching build_standalone.py)
# ---------------------------------------------------------------------------
print("[4] Packing self-contained single HTML file...", flush=True)
OUT_STANDALONE = SITE / "智课工坊v2_扩展功能实测汇报_冯赫.html"

def b64_file(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")

def safe_inline_script(js_text: str) -> str:
    return js_text.replace("</script>", "<\\/script>").replace("</Script>", "<\\/Script>")

def safe_inline_style(css_text: str) -> str:
    css_text = re.sub(r"@import\s+url\([^)]+\)\s*;", "", css_text)
    return css_text.replace("</style>", "<\\/style>")

html_txt = INDEX_HTML
css_files = [SITE / "vendor/reset.css", SITE / "vendor/reveal.css", SITE / "vendor/white.css", SITE / "vendor/clean.css"]
combined_css = "\n\n".join(f"/* === {p.name} === */\n" + safe_inline_style(p.read_text("utf-8")) for p in css_files)
html_txt = re.sub(r'\s*<link\s+rel="stylesheet"\s+href="\./vendor/[^"]+"\s*/?>', "", html_txt)
html_txt = html_txt.replace("</head>", f"  <style>\n{combined_css}\n  </style>\n</head>", 1)

data_uri_cache = {}
def get_data_uri(rel_path: str) -> str:
    if rel_path in data_uri_cache:
        return data_uri_cache[rel_path]
    p = SITE / rel_path[2:]
    assert p.exists(), f"Missing asset: {p}"
    mime = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}[p.suffix.lower()]
    uri = f"data:{mime};base64,{b64_file(p)}"
    data_uri_cache[rel_path] = uri
    return uri

html_txt = re.sub(r'(src|poster)="(\./assets/(?:images|posters|svg)/[^"]+)"', lambda m: f'{m.group(1)}="{get_data_uri(m.group(2))}"', html_txt)

media_id_map = {}
media_scripts = []
def register_media(rel: str) -> str:
    if rel in media_id_map:
        return media_id_map[rel]
    p = SITE / rel[2:]
    assert p.exists(), f"Missing media: {p}"
    mid = f"media_{len(media_id_map)+1:02d}"
    mime = "video/mp4" if p.suffix.lower() == ".mp4" else "audio/wav"
    media_id_map[rel] = mid
    media_scripts.append(f'  <script type="text/plain" id="{mid}" data-mime="{mime}">{b64_file(p)}</script>')
    return mid

html_txt = re.sub(r'src="(\./assets/(?:videos|audio)/[^"]+)"', lambda m: f'data-media-id="{register_media(m.group(1))}"', html_txt)

reveal_js = safe_inline_script((SITE / "vendor/reveal.js").read_text("utf-8"))
standalone_deck_js = r"""
(function () {
  "use strict";
  var blobUrlCache = Object.create(null);
  function decodeBase64ToBlobUrl(b64Text, mime) {
    var clean = b64Text.replace(/\s+/g, "");
    var bin = atob(clean);
    var len = bin.length;
    var bytes = new Uint8Array(len);
    for (var i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
    return URL.createObjectURL(new Blob([bytes], { type: mime || "application/octet-stream" }));
  }
  function hydrateMediaElement(el) {
    if (!el) return false;
    var mid = el.getAttribute("data-media-id");
    if (!mid) return false;
    if (el.getAttribute("data-hydrated") === "1" && el.src) return true;
    var url = blobUrlCache[mid];
    if (!url) {
      var payload = document.getElementById(mid);
      if (!payload) return false;
      url = decodeBase64ToBlobUrl(payload.textContent || "", payload.getAttribute("data-mime"));
      blobUrlCache[mid] = url;
      payload.textContent = "";
    }
    el.src = url;
    el.setAttribute("data-hydrated", "1");
    if (!el.preload || el.preload === "none") el.preload = "metadata";
    try { el.load(); } catch (e) {}
    return true;
  }
  function hydrateSlideMedia(slideEl) {
    if (!slideEl) return;
    Array.prototype.forEach.call(slideEl.querySelectorAll("video[data-media-id], audio[data-media-id]"), hydrateMediaElement);
  }
  function pauseAllExcept(activeSlide) {
    Array.prototype.forEach.call(document.querySelectorAll("video, audio"), function (m) {
      if (activeSlide && activeSlide.contains(m)) return;
      try { if (!m.paused) m.pause(); } catch (e) {}
    });
  }
  function setupLightbox() {
    var ov = document.getElementById("zoom-overlay");
    var zimg = document.getElementById("zoom-img");
    var zcap = document.getElementById("zoom-caption");
    if (!ov || !zimg) return;
    Array.prototype.forEach.call(document.querySelectorAll(".fig-box img"), function (img) {
      img.addEventListener("click", function () {
        zimg.src = img.src;
        zcap.textContent = img.alt || "";
        ov.classList.add("open");
      });
    });
    ov.addEventListener("click", function () { ov.classList.remove("open"); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") ov.classList.remove("open"); });
  }
  Reveal.initialize({
    width: 1600, height: 900, margin: 0.015, minScale: 0.2, maxScale: 2.0,
    hash: true, center: false, transition: "none", backgroundTransition: "none",
    slideNumber: "c/t", controls: true, progress: true, keyboard: true, overview: true
  }).then(function () {
    hydrateSlideMedia(Reveal.getCurrentSlide());
    setupLightbox();
    var queue = Array.prototype.slice.call(document.querySelectorAll("video[data-media-id], audio[data-media-id]"));
    var idx = 0;
    (function step() {
      var st = Date.now();
      while (idx < queue.length && Date.now() - st < 20) { hydrateMediaElement(queue[idx++]); }
      if (idx < queue.length) setTimeout(step, 20);
    })();
  });
  Reveal.on("slidechanged", function (ev) {
    pauseAllExcept(ev.currentSlide);
    hydrateSlideMedia(ev.currentSlide);
  });
})();
"""

html_txt = html_txt.replace('  <script src="./vendor/reveal.js"></script>\n  <script src="./deck.js"></script>',
                            "\n".join(media_scripts) + f"\n  <script>\n{reveal_js}\n  </script>\n  <script>\n{standalone_deck_js}\n  </script>")
OUT_STANDALONE.write_text(html_txt, encoding="utf-8")
print(f"[4] Standalone HTML ready: {OUT_STANDALONE} ({OUT_STANDALONE.stat().st_size / (1024*1024):.2f} MB, {len(media_id_map)} media blobs)", flush=True)

# ---------------------------------------------------------------------------
# 7. Render ALL 15 Slides at 1600x900 via remote headless Chromium & build audit contact sheets
# ---------------------------------------------------------------------------
print("[5] Rendering all 15 slides via remote headless Chromium (1600x900)...", flush=True)
env_ch = os.environ.copy()
env_ch["LD_LIBRARY_PATH"] = f"{M3}/lib:{M3}/browser-libs/usr/lib/x86_64-linux-gnu"
env_ch["FONTCONFIG_FILE"] = "/root/fh2/smartcourse/v2-runtime/m4-avatar/work/fonts.conf"
env_ch["TMPDIR"] = str(M3 / "tmp")

shot_paths = []
for idx in range(15):
    sp = SITE / f"slide_shots/slide_{idx+1:02d}.png"
    url = f"{OUT_STANDALONE.as_uri()}#/{idx}"
    subprocess.run([
        CHROMIUM, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
        "--hide-scrollbars", "--force-device-scale-factor=1", "--virtual-time-budget=2500",
        "--window-size=1600,900", f"--screenshot={sp}", url,
    ], env=env_ch, capture_output=True, check=True)
    shot_paths.append(sp)
print("[5] Captured all 15 slides!", flush=True)

# Stitch 2 clean audit sheets: slides 1-8 (4x2) and slides 9-15 (4x2 with blank last cell)
def make_sheet(paths: list[Path], out_jpg: Path) -> None:
    tiles = []
    for p in paths:
        im = cv2.imread(str(p))
        im = cv2.resize(im, (800, 450), interpolation=cv2.INTER_AREA)
        cv2.rectangle(im, (0, 0), (140, 28), (15, 23, 42), -1)
        cv2.putText(im, p.stem.upper(), (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (255, 255, 255), 2, cv2.LINE_AA)
        tiles.append(im)
    while len(tiles) < 8:
        tiles.append(np.full((450, 800, 3), 248, dtype=np.uint8))
    grid = np.vstack([np.hstack(tiles[0:2]), np.hstack(tiles[2:4]), np.hstack(tiles[4:6]), np.hstack(tiles[6:8])])
    cv2.imwrite(str(out_jpg), grid, [int(cv2.IMWRITE_JPEG_QUALITY), 88])

make_sheet(shot_paths[0:8], PREV / "v6_html_slides_01_08.jpg")
make_sheet(shot_paths[8:15], PREV / "v6_html_slides_09_15.jpg")
print(f"V6_SHOWCASE_ALL_DONE elapsed={time.time()-t0:.1f}s", flush=True)
