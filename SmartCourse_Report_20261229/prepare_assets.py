#!/usr/bin/env python3
"""Prepare zero-copy APFS hardlinked media, lightweight poster thumbnails, and structured timeline JSON for SmartCourse_Report_20261229."""
from __future__ import annotations

import concurrent.futures
import json
import os
import pathlib
import re
import subprocess
from typing import Any

ROOT = pathlib.Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
OUT_DIR = ROOT / "SmartCourse_Report_20261229"
MEDIA_DIR = OUT_DIR / "media"
POSTER_DIR = OUT_DIR / "posters"

COURSES_META = [
    {
        "slug": "01_stanax",
        "sync_slug": "01_stanford_interactive_graphics",
        "code": "CS 106AX",
        "school": "斯坦福大学",
        "title": "Interactive Graphics 交互式图形编程",
        "discipline": "计算机图形与前端交互",
        "theme_zh": "深海科技青蓝",
        "vA_file": "01_stanax_tech_vidu_1080p24.mp4",
        "vB_file": "01_stanax_tech_synced_vidu_1080p24.mp4",
    },
    {
        "slug": "02_prob",
        "sync_slug": "02_uw_conditional_prob_ch1",
        "code": "STAT / CSE 312",
        "school": "华盛顿大学",
        "title": "Conditional Probability 条件概率与贝叶斯",
        "discipline": "概率论与数理统计",
        "theme_zh": "曜石金数理黑",
        "vA_file": "02_prob_obsidian_vidu_1080p24.mp4",
        "vB_file": "02_prob_obsidian_synced_vidu_1080p24.mp4",
    },
    {
        "slug": "03_wpi",
        "sync_slug": "03_wpi_present_data",
        "code": "DATA VIS",
        "school": "伍斯特理工学院",
        "title": "Presenting Data Effectively 高效数据呈现",
        "discipline": "数据科学与可视化",
        "theme_zh": "学术暖米编辑风",
        "vA_file": "03_wpi_editorial_vidu_1080p24.mp4",
        "vB_file": "03_wpi_editorial_synced_vidu_1080p24.mp4",
    },
    {
        "slug": "04_ill",
        "sync_slug": "04_uiuc_type_systems",
        "code": "CS 421",
        "school": "伊利诺伊大学 UIUC",
        "title": "Type Systems 类型系统与多态推导",
        "discipline": "程序设计语言理论",
        "theme_zh": "皇家紫罗兰形式逻辑",
        "vA_file": "04_ill_violet_vidu_1080p24.mp4",
        "vB_file": "04_ill_violet_synced_vidu_1080p24.mp4",
    },
    {
        "slug": "05_oregon",
        "sync_slug": "05_oregon_cis441_graphics",
        "code": "CIS 441",
        "school": "俄勒冈大学",
        "title": "Introduction to 3D Computer Graphics 三维图形学",
        "discipline": "三维渲染与几何流水线",
        "theme_zh": "深海科技青蓝",
        "vA_file": "05_oregon_tech_vidu_1080p24.mp4",
        "vB_file": "05_oregon_tech_synced_vidu_1080p24.mp4",
    },
    {
        "slug": "06_astro",
        "sync_slug": "06_berkeley_astro_cmb",
        "code": "ASTRO C228",
        "school": "加州大学伯克利分校",
        "title": "Cosmic Microwave Background 宇宙微波背景辐射",
        "discipline": "天体物理与早期宇宙学",
        "theme_zh": "深空星云靛蓝",
        "vA_file": "06_astro_cosmos_vidu_1080p24.mp4",
        "vB_file": "06_astro_cosmos_synced_vidu_1080p24.mp4",
    },
    {
        "slug": "07_texas",
        "sync_slug": "07_texas_black_holes",
        "code": "AST 309N",
        "school": "德州大学奥斯汀分校",
        "title": "Black Holes: Observation & Supermassive Nuclei 黑洞观测",
        "discipline": "致密天体与观测天文学",
        "theme_zh": "深空星云靛蓝",
        "vA_file": "07_texas_cosmos_vidu_1080p24.mp4",
        "vB_file": "07_texas_cosmos_synced_vidu_1080p24.mp4",
    },
    {
        "slug": "08_bio",
        "sync_slug": "08_bio_grain_rselected",
        "code": "EEB 304",
        "school": "生态与进化生物学系",
        "title": "Environmental Grain & r/K Selection 环境粒度与生活史",
        "discipline": "宏观生态与种群演化",
        "theme_zh": "森系翡翠生态绿",
        "vA_file": "08_bio_emerald_vidu_1080p24.mp4",
        "vB_file": "08_bio_emerald_synced_vidu_1080p24.mp4",
    },
]


def hardlink_file(src: pathlib.Path, rel_dst: str) -> str:
    dst = MEDIA_DIR / rel_dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    os.link(src, dst)
    return f"media/{rel_dst}"


def probe_duration(mp4: pathlib.Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(mp4),
        ]
    ).decode().strip()
    return round(float(out), 2)


def detect_scene_cuts(mp4: pathlib.Path, dur_s: float, expected_slides: int) -> list[float]:
    """Detect slide cut timestamps in concatenated sync_engine master MP4."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(mp4),
        "-vf",
        "fps=4,select='gt(scene,0.22)',showinfo",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    times = [0.0]
    for line in proc.stderr.splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            t = round(float(m.group(1)), 2)
            if t - times[-1] >= 6.0 and t < dur_s - 4.0:
                times.append(t)
    return times


def extract_poster(job: tuple[pathlib.Path, pathlib.Path, float]) -> str:
    mp4, poster_path, t_sec = job
    poster_path.parent.mkdir(parents=True, exist_ok=True)
    if poster_path.exists() and poster_path.stat().st_size > 1000:
        return f"posters/{poster_path.name}"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{t_sec:.2f}",
            "-i",
            str(mp4),
            "-frames:v",
            "1",
            "-vf",
            "scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2",
            "-q:v",
            "4",
            str(poster_path),
        ],
        check=True,
    )
    return f"posters/{poster_path.name}"


def find_latest_sync_film_clips(slug: str) -> list[tuple[str, pathlib.Path]]:
    """Find the latest audited seg1 and seg2 MP4s across audit_clips_v6..audit_clips."""
    dirs = [
        ROOT / "dev/sync_film/audit_clips_v6",
        ROOT / "dev/sync_film/audit_clips_v5",
        ROOT / "dev/sync_film/audit_clips_v4",
        ROOT / "dev/sync_film/audit_clips_v3",
        ROOT / "dev/sync_film/audit_clips_v2",
        ROOT / "dev/sync_film/audit_clips",
    ]
    found: dict[str, tuple[str, pathlib.Path]] = {}
    for d in dirs:
        if not d.is_dir():
            continue
        ver = d.name.replace("audit_clips_", "") if "_" in d.name[6:] else "v1"
        if d.name == "audit_clips":
            ver = "v1"
        elif d.name.startswith("audit_clips_"):
            ver = d.name.split("audit_clips_")[1]
        for p in sorted(d.glob(f"{slug}__*.mp4")):
            seg_key = "seg1" if "__seg1" in p.name else "seg2"
            if seg_key not in found:
                found[seg_key] = (ver, p)
    return [found[k] for k in sorted(found.keys())]


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    POSTER_DIR.mkdir(parents=True, exist_ok=True)

    poster_jobs: list[tuple[pathlib.Path, pathlib.Path, float]] = []

    # Load consolidated Gemini audit for sync_film
    audit_vB_path = ROOT / "dev/sync_film/reports/gemini_mp4_audit_all8_final_consolidated.json"
    audit_vB_data = json.loads(audit_vB_path.read_text(encoding="utf-8")) if audit_vB_path.exists() else {}
    audit_vB_notes: dict[str, dict[str, Any]] = {}
    for c_entry in audit_vB_data.get("courses", []):
        for cv in c_entry.get("clip_verdicts", []):
            audit_vB_notes[cv["clip_file"]] = cv

    # Load sync_engine r3 summary & audit
    se_r3_summary = json.loads((ROOT / "dev/sync_engine/outputs_all8/reports/all8_summary_r3.json").read_text(encoding="utf-8"))
    se_r3_by_course = {x["course"]: x for x in se_r3_summary.get("render_summaries", [])}
    se_audit_r3_raw = json.loads((ROOT / "dev/sync_engine/outputs_all8/reports/gemini_mp4_audit_r3.json").read_text(encoding="utf-8"))
    se_audit_notes: dict[str, dict[str, Any]] = {}
    for entry in se_audit_r3_raw:
        for cv in entry.get("clip_verdicts", []):
            se_audit_notes[cv["clip_file"]] = cv

    courses_out: list[dict[str, Any]] = []
    all_mechanisms: list[dict[str, Any]] = []
    vB_audit_clips_out: list[dict[str, Any]] = []

    for idx, cm in enumerate(COURSES_META):
        slug = cm["slug"]
        sync_slug = cm["sync_slug"]

        vA_src = ROOT / "smartcourse_film_proto/videos_vidu_final" / cm["vA_file"]
        vB_src = ROOT / "dev/sync_film/videos_synced" / cm["vB_file"]
        v1_src = ROOT / "dev/sync_engine/outputs_all8/masters" / f"{sync_slug}_master.mp4"

        vA_rel = hardlink_file(vA_src, f"film_vA/{cm['vA_file']}")
        vB_rel = hardlink_file(vB_src, f"film_vB/{cm['vB_file']}")
        v1_rel = hardlink_file(v1_src, f"sync_v1_masters/{sync_slug}_master.mp4")

        sb = json.loads((ROOT / f"smartcourse_film_proto/runs/{slug}/storyboard.json").read_text(encoding="utf-8"))
        rt = json.loads((ROOT / f"smartcourse_film_proto/runs/{slug}/out_vidu/render_timeline.json").read_text(encoding="utf-8"))
        ss = json.loads((ROOT / f"dev/sync_film/runs/{slug}/sync_schedule.json").read_text(encoding="utf-8"))
        gsp_path = ROOT / f"smartcourse_film_proto/runs/{slug}/out_vidu/vidu_clips/gesture_sync_plan.json"
        gsp = json.loads(gsp_path.read_text(encoding="utf-8")) if gsp_path.exists() else {"host_clips": []}

        intro_s = float(rt.get("intro_dur_s", 3.2))
        outro_s = float(rt.get("outro_dur_s", 3.5))
        total_dur_s = float(rt["total_dur_s"])

        vidu_pages = {
            int(p.stem.split("_s")[1].split("_")[0])
            for p in (ROOT / f"smartcourse_film_proto/runs/{slug}/out_vidu/vidu_clips").glob("vidu_s*_fgr.mp4")
        }
        gsp_by_page = {int(hc["page"]): hc for hc in gsp.get("host_clips", [])}
        sb_by_page = {int(s["page"]): s for s in sb["slides"]}
        ss_by_page = {int(s["page"]): s for s in ss["slides"]}

        # Poster frame at Slide 1 Vidu host (+5.2s) for vA, and Slide 2 or first rich cue slide for vB, and t=4.0s for v1
        p_vA = POSTER_DIR / f"{slug}_vA.jpg"
        p_vB = POSTER_DIR / f"{slug}_vB.jpg"
        p_v1 = POSTER_DIR / f"{slug}_v1.jpg"
        t_vB_poster = intro_s + (rt["slides"][1]["start_s"] + 6.0 if len(rt["slides"]) > 1 else 5.0)
        poster_jobs.append((vA_src, p_vA, min(total_dur_s - 1.0, intro_s + 4.5)))
        poster_jobs.append((vB_src, p_vB, min(total_dur_s - 1.0, t_vB_poster)))

        v1_dur_s = probe_duration(v1_src)
        poster_jobs.append((v1_src, p_v1, min(v1_dur_s - 1.0, 4.0)))

        # Build slide rail segments & smart landmarks for vA & vB (shared audio clock!)
        segments: list[dict[str, Any]] = [
            {
                "kind": "intro",
                "page": 0,
                "start_s": 0.0,
                "end_s": round(intro_s, 2),
                "title": "学科主题动态片头",
                "template": "intro_bumper",
            }
        ]

        landmarks: list[dict[str, Any]] = [
            {"label": "片头动画", "time_s": 0.4, "tag": "intro"}
        ]

        cue_highlights_added = 0
        vidu_bookmarks_added = 0

        for s_rt in rt["slides"]:
            pg = int(s_rt["page"])
            s_sb = sb_by_page.get(pg, {})
            s_ss = ss_by_page.get(pg, {})
            tmpl = s_sb.get("template", "concept_cards")
            abs_start = round(intro_s + float(s_rt["start_s"]), 2)
            abs_end = round(intro_s + float(s_rt["end_s"]), 2)
            is_vidu = pg in vidu_pages
            is_mech = tmpl == "custom_mechanism"

            kind = "mechanism" if is_mech else ("vidu" if is_vidu else ("figure" if tmpl == "figure_focus" else "template"))
            headline = s_sb.get("headline", f"第 {pg} 页")
            items_ss = s_ss.get("items", [])
            cues_cnt = sum(1 for it in items_ss if it.get("has_cue"))

            gest_summary = ""
            if is_vidu and pg in gsp_by_page:
                g_names = [f"{g['gesture_code']} {g['gesture_name_zh']}" for g in gsp_by_page[pg].get("gestures", [])[:2]]
                gest_summary = " → ".join(g_names)

            segments.append(
                {
                    "kind": kind,
                    "page": pg,
                    "start_s": abs_start,
                    "end_s": abs_end,
                    "title": headline[:42],
                    "template": tmpl,
                    "cues_cnt": cues_cnt,
                    "gestures": gest_summary,
                    "subtitle": (s_rt.get("beat_texts") or [""])[0][:70],
                }
            )

            # Landmarks selection:
            # 1) Opening Vidu host, a middle Vidu chapter anchor, and closing Vidu summary
            if is_vidu:
                if pg == 1:
                    landmarks.append({"label": f"P{pg} 数字人开场", "time_s": round(abs_start + 1.2, 2), "tag": "vidu"})
                    vidu_bookmarks_added += 1
                elif pg == len(rt["slides"]):
                    landmarks.append({"label": f"P{pg} 数字人总结", "time_s": round(abs_start + 1.2, 2), "tag": "vidu"})
                elif vidu_bookmarks_added < 2:
                    landmarks.append({"label": f"P{pg} 数字人串讲", "time_s": round(abs_start + 1.2, 2), "tag": "vidu"})
                    vidu_bookmarks_added += 1

            # 2) Every Custom Mechanism (all 16!)
            if is_mech:
                short_h = headline.split("：")[0][:14] if "：" in headline else headline[:14]
                landmarks.append({"label": f"P{pg} 机理·{short_h}", "time_s": round(abs_start + 1.5, 2), "tag": "mech"})
                all_mechanisms.append(
                    {
                        "course_idx": idx,
                        "slug": slug,
                        "school": cm["school"],
                        "course_title": cm["title"],
                        "page": pg,
                        "headline": headline,
                        "start_s": abs_start,
                        "focus_s": round(abs_start + 2.2, 2),
                        "end_s": abs_end,
                        "dur_s": round(abs_end - abs_start, 2),
                        "subtitle": " / ".join(s_rt.get("beat_texts", [])[:2])[:96],
                    }
                )

            # 3) Representative 5+1 Sub-Beat Cue moments (up to 3 distinct templates per course)
            if not is_mech and not is_vidu and cues_cnt >= 2 and cue_highlights_added < 3:
                first_cue = next((it for it in items_ss if it.get("has_cue")), None)
                cue_offset = float(first_cue["cue_start_s"]) if first_cue else 2.0
                tmpl_label = {
                    "figure_focus": "原图子块渐亮",
                    "formula_derivation": "公式荧光引导",
                    "flow_pipeline": "流程分句聚光",
                    "dual_mapping": "双栏对照引导",
                    "comparison_matrix": "矩阵分句高亮",
                    "concept_cards": "卡片分句展开",
                }.get(tmpl, "分句视觉引导")
                landmarks.append(
                    {
                        "label": f"P{pg} {tmpl_label}",
                        "time_s": round(abs_start + cue_offset + 0.15, 2),
                        "tag": "cue",
                    }
                )
                cue_highlights_added += 1

        segments.append(
            {
                "kind": "outro",
                "page": len(rt["slides"]) + 1,
                "start_s": round(total_dur_s - outro_s, 2),
                "end_s": round(total_dur_s, 2),
                "title": "课程小结动态片尾",
                "template": "outro_bumper",
            }
        )
        landmarks.append({"label": "片尾动画", "time_s": round(max(0.0, total_dur_s - outro_s + 0.4), 2), "tag": "outro"})
        landmarks.sort(key=lambda x: x["time_s"])

        # Build sync_engine Version 1 landmarks from feedback_records.json + scene cuts / proportional reveal durations
        fb_path = ROOT / f"dev/sync_engine/outputs_all8/reports/{sync_slug}/feedback_records.json"
        fb_records = json.loads(fb_path.read_text(encoding="utf-8")) if fb_path.exists() else []
        # Measure actual per-slide clip durations where present, fallback to last_reveal_end_s + 4.5s normalized to v1_dur_s
        raw_weights: list[float] = []
        actual_known: dict[int, float] = {}
        audit_c_dir = ROOT / f"dev/sync_engine/outputs_all8/audit_clips/{sync_slug}"
        for r in fb_records:
            sn = int(r["slide_num"])
            cand_st = audit_c_dir / "studio_vidu" / f"slide_{sn:02d}_studio_vidu.mp4"
            cand_fs = audit_c_dir / "slides_rendered" / f"slide_{sn:02d}_fullscreen.mp4"
            if sn == 1 and cand_st.exists():
                actual_known[sn] = probe_duration(cand_st)
            elif cand_fs.exists():
                actual_known[sn] = probe_duration(cand_fs)
            est = float(r.get("final_programmatic_metrics", {}).get("last_reveal_end_s", 18.0) or 18.0) + 5.0
            raw_weights.append(max(10.0, est))

        known_sum = sum(actual_known.values())
        unknown_indices = [i for i, r in enumerate(fb_records) if int(r["slide_num"]) not in actual_known]
        rem_dur = max(0.0, v1_dur_s - known_sum)
        unk_weight_sum = sum(raw_weights[i] for i in unknown_indices) or 1.0

        v1_slides: list[dict[str, Any]] = []
        cur_t = 0.0
        for i, r in enumerate(fb_records):
            sn = int(r["slide_num"])
            if sn in actual_known:
                d_s = actual_known[sn]
            else:
                d_s = rem_dur * (raw_weights[i] / unk_weight_sum)
            v1_slides.append(
                {
                    "slide_num": sn,
                    "title": str(r.get("title_text", f"Slide {sn}"))[:36],
                    "start_s": round(cur_t, 2),
                    "end_s": round(min(v1_dur_s, cur_t + d_s), 2),
                    "step_count": r.get("step_count", 1),
                    "cue_count": r.get("cue_count", 0),
                    "ssim": round(float(r.get("final_programmatic_metrics", {}).get("final_vs_orig_ssim", 1.0)), 4),
                    "status": r.get("status", "passed"),
                }
            )
            cur_t += d_s

        # Refine v1 landmarks using detected scene cuts for crisp jump accuracy
        cuts = detect_scene_cuts(v1_src, v1_dur_s, len(fb_records))
        v1_landmarks: list[dict[str, Any]] = [{"label": "P1 Vidu演播室首锚", "time_s": 0.8}]
        if len(v1_slides) >= 2:
            # Snap estimated slide starts to nearest detected ffmpeg scene cut within +-6s
            for vs in v1_slides[1:]:
                nearest = min(cuts, key=lambda c: abs(c - vs["start_s"])) if cuts else vs["start_s"]
                if abs(nearest - vs["start_s"]) <= 7.5:
                    vs["start_s"] = nearest
            chosen_indices = sorted({1, len(v1_slides) // 3, (2 * len(v1_slides)) // 3, len(v1_slides) - 1})
            for ci in chosen_indices:
                if 1 <= ci < len(v1_slides):
                    vs = v1_slides[ci]
                    short_t = vs["title"][:12] or f"第{vs['slide_num']}页"
                    v1_landmarks.append(
                        {
                            "label": f"P{vs['slide_num']} {short_t}",
                            "time_s": round(vs["start_s"] + 1.0, 2),
                        }
                    )

        # Latest audited seg1 & seg2 clips for Version B
        for ver_tag, clip_p in find_latest_sync_film_clips(slug):
            rel_clip = hardlink_file(clip_p, f"film_vB_clips/{clip_p.name}")
            clip_dur = probe_duration(clip_p)
            p_clip = POSTER_DIR / f"vBclip_{clip_p.stem}.jpg"
            poster_jobs.append((clip_p, p_clip, min(clip_dur * 0.45, 5.0)))
            cv_info = audit_vB_notes.get(clip_p.name, {})
            vB_audit_clips_out.append(
                {
                    "slug": slug,
                    "school": cm["school"],
                    "course_title": cm["title"],
                    "filename": clip_p.name,
                    "seg_type": "开场数字人与首轮分句引导" if "seg1" in clip_p.name else "多版式 5+1 视觉引导与收尾",
                    "audit_round": ver_tag.upper(),
                    "file": rel_clip,
                    "poster": f"posters/{p_clip.name}",
                    "dur_s": clip_dur,
                    "size_mb": round(clip_p.stat().st_size / 1048576, 2),
                    "scores": cv_info.get("scores", {}),
                    "passed": cv_info.get("passed", True),
                }
            )

        se_sum = se_r3_by_course.get(sync_slug, {})
        courses_out.append(
            {
                "idx": idx,
                "slug": slug,
                "sync_slug": sync_slug,
                "code": cm["code"],
                "school": cm["school"],
                "title": cm["title"],
                "discipline": cm["discipline"],
                "theme_zh": cm["theme_zh"],
                "slides_count": len(rt["slides"]),
                "vidu_count": len(vidu_pages),
                "vidu_pages": sorted(vidu_pages),
                "mech_count": sum(1 for s in sb["slides"] if s.get("template") == "custom_mechanism"),
                "sync_items_count": int(ss.get("total_sync_items", 0)),
                "dur_s": round(total_dur_s, 2),
                "vA": {
                    "file": vA_rel,
                    "poster": f"posters/{p_vA.name}",
                    "size_mb": round(vA_src.stat().st_size / 1048576, 2),
                },
                "vB": {
                    "file": vB_rel,
                    "poster": f"posters/{p_vB.name}",
                    "size_mb": round(vB_src.stat().st_size / 1048576, 2),
                },
                "v1": {
                    "file": v1_rel,
                    "poster": f"posters/{p_v1.name}",
                    "dur_s": v1_dur_s,
                    "size_mb": round(v1_src.stat().st_size / 1048576, 2),
                    "slides_rendered": se_sum.get("slides", len(v1_slides)),
                    "min_ssim": se_sum.get("min_ssim", 1.0),
                    "counts": se_sum.get("counts", {}),
                    "landmarks": v1_landmarks,
                    "slides": v1_slides,
                },
                "segments": segments,
                "landmarks": landmarks,
            }
        )

    # Sync Engine V1 Previews (6 clips) + R3 Audited Clips (14 clips)
    v1_special_clips: list[dict[str, Any]] = []
    preview_labels = {
        "01_stanford_p01_studio_vidu_v4.mp4": ("斯坦福 CS 106AX · P1", "Vidu 演播室首锚 + 原页擦除与手绘下划线"),
        "01_stanford_p07_code_v4.mp4": ("斯坦福 CS 106AX · P7", "JavaScript 闭包代码逐语句显露与精确定位框"),
        "01_stanford_p12_native_v4.mp4": ("斯坦福 CS 106AX · P12", "原生 OOXML <p:timing> 动画序列状态还原"),
        "02_uw_p15_table_formula_v4.mp4": ("华盛顿大学概率论 · P15", "条件概率表格与公式词级荧光扫掠同步"),
        "03_wpi_p03_flowchart_v4.mp4": ("伍斯特理工数据呈现 · P3", "流程图分步擦除显露与软边聚光压暗"),
        "06_berkeley_p08_complex_fig_v4.mp4": ("伯克利宇宙学 · P8", "高密度 CMB 演化原图内部子模块渐亮"),
    }
    for mp4_p in sorted((ROOT / "dev/sync_engine/previews").glob("*.mp4")):
        rel_f = hardlink_file(mp4_p, f"sync_v1_previews/{mp4_p.name}")
        dur = probe_duration(mp4_p)
        p_jpg = POSTER_DIR / f"v1prev_{mp4_p.stem}.jpg"
        poster_jobs.append((mp4_p, p_jpg, min(dur * 0.5, 4.5)))
        c_tag, desc = preview_labels.get(mp4_p.name, (mp4_p.stem, "原 PPT 保真版面 5+1 视觉引导预览"))
        v1_special_clips.append(
            {
                "group": "v4_preview",
                "title": c_tag,
                "desc": desc,
                "file": rel_f,
                "poster": f"posters/{p_jpg.name}",
                "dur_s": dur,
                "size_mb": round(mp4_p.stat().st_size / 1048576, 2),
                "landmarks": [
                    {"label": "起始渐进显露", "time_s": 0.5},
                    {"label": "核心 5+1 引导", "time_s": round(dur * 0.42, 2)},
                    {"label": "呼吸退隐回原页", "time_s": round(max(0.5, dur - 2.2), 2)},
                ],
            }
        )

    for mp4_p in sorted((ROOT / "dev/sync_engine/outputs_all8/audit_clips_r3").glob("*.mp4")):
        rel_f = hardlink_file(mp4_p, f"sync_v1_r3/{mp4_p.name}")
        dur = probe_duration(mp4_p)
        p_jpg = POSTER_DIR / f"v1r3_{mp4_p.stem}.jpg"
        poster_jobs.append((mp4_p, p_jpg, min(dur * 0.5, 4.5)))
        cv_info = se_audit_notes.get(mp4_p.name, {})
        parts = mp4_p.stem.split("__")
        v1_special_clips.append(
            {
                "group": "r3_audit",
                "title": f"{parts[0]} · {parts[1] if len(parts)>1 else ''}",
                "desc": "R3 原版面复检片段（Vidu 首锚或高密度原页 5+1 同步）",
                "file": rel_f,
                "poster": f"posters/{p_jpg.name}",
                "dur_s": dur,
                "size_mb": round(mp4_p.stat().st_size / 1048576, 2),
                "passed": cv_info.get("passed", True),
                "landmarks": [
                    {"label": "段落起点", "time_s": 0.4},
                    {"label": "同步焦点", "time_s": round(dur * 0.45, 2)},
                    {"label": "终态还原", "time_s": round(max(0.4, dur - 2.0), 2)},
                ],
            }
        )

    # Early Visual Cue Prototype Showcase
    proto_mp4 = ROOT / "smartcourse_sync_proto/output/visual_cue_showcase_1080p24.mp4"
    proto_rel = hardlink_file(proto_mp4, "sync_proto/visual_cue_showcase_1080p24.mp4")
    proto_dur = probe_duration(proto_mp4)
    p_proto = POSTER_DIR / "proto_visual_cue_showcase.jpg"
    poster_jobs.append((proto_mp4, p_proto, 4.0))
    proto_showcase = {
        "title": "早期整页推镜与多基元视觉引导原型（smartcourse_sync_proto）",
        "file": proto_rel,
        "poster": f"posters/{p_proto.name}",
        "dur_s": proto_dur,
        "size_mb": round(proto_mp4.stat().st_size / 1048576, 2),
        "landmarks": [
            {"label": "S1 M-P神经元聚光与擦除", "time_s": 0.5},
            {"label": "S2 JS代码执行条引导", "time_s": 16.5},
            {"label": "S3 CMB天体图放大镜弹层", "time_s": 33.0},
            {"label": "S4 多图对照与贝塞尔桥接", "time_s": 49.0},
        ],
    }

    # Dec 26 Reference Baseline Deliverables (9 videos)
    dec26_specs = [
        ("su_unified_v6", "苏老师《神经网络基础》统一流程 V6（9页+追问）", ROOT / "fh/smartcourse/deliverables/unified_v2_production/su_ch4_9slides_unified_v6/final_lecture.mp4"),
        ("su_v20", "苏老师《神经网络基础》V20 完整成片", ROOT / "fh/smartcourse/deliverables/videos/01_neural_networks_su_ch4_9slides_1080p.mp4"),
        ("nankai_v26", "南开大学《质点力学·矢量与坐标》24页复验片 V26", ROOT / "fh/smartcourse/deliverables/unified_v2_production/nankai_physics_24slides_repair_v26/final_lecture.mp4"),
        ("studio_a_linalg", "新演播室 A（男教师·深色左站位）矩阵乘法与线性变换", ROOT / "fh/smartcourse/deliverables/new_studios_20261226/linalg_studio_a_male_v2/final_lecture.mp4"),
        ("studio_b_opt", "新演播室 B（女教师·浅色右站位）最优化与梯度下降", ROOT / "fh/smartcourse/deliverables/new_studios_20261226/opt_gd_studio_b_female_v1/final_lecture.mp4"),
        ("dev_gd", "五学科基线 · 梯度下降 V22", ROOT / "fh/smartcourse/deliverables/videos/02_optimization_grad_descent_1080p.mp4"),
        ("dev_la", "五学科基线 · 线性代数矩阵乘法 V19", ROOT / "fh/smartcourse/deliverables/videos/03_linear_algebra_matmul_1080p.mp4"),
        ("dev_bayes", "五学科基线 · 贝叶斯条件概率 V19", ROOT / "fh/smartcourse/deliverables/videos/04_probability_bayes_1080p.mp4"),
        ("dev_dp", "五学科基线 · 0/1 背包动态规划 V20", ROOT / "fh/smartcourse/deliverables/videos/05_algorithms_knapsack_1080p.mp4"),
    ]
    dec26_videos: list[dict[str, Any]] = []
    for key, label, src_p in dec26_specs:
        if not src_p.exists():
            continue
        rel_f = hardlink_file(src_p, f"dec26_baseline/{key}.mp4")
        dur = probe_duration(src_p)
        p_jpg = POSTER_DIR / f"dec26_{key}.jpg"
        poster_jobs.append((src_p, p_jpg, min(dur * 0.15, 6.5)))
        dec26_videos.append(
            {
                "key": key,
                "title": label,
                "file": rel_f,
                "poster": f"posters/{p_jpg.name}",
                "dur_s": dur,
                "size_mb": round(src_p.stat().st_size / 1048576, 2),
                "landmarks": [
                    {"label": "教师开场", "time_s": 5.0},
                    {"label": "课件与板书展开", "time_s": round(dur * 0.32, 2)},
                    {"label": "追问与动态演算", "time_s": round(dur * 0.62, 2)},
                    {"label": "总结收尾", "time_s": round(max(1.0, dur - 12.0), 2)},
                ],
            }
        )

    print(f"Extracting {len(poster_jobs)} poster thumbnails in parallel...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(extract_poster, poster_jobs))

    payload = {
        "summary": {
            "courses_count": 8,
            "visible_slides": sum(c["slides_count"] for c in courses_out),
            "vidu_clips_total": sum(c["vidu_count"] for c in courses_out),
            "mechanisms_total": len(all_mechanisms),
            "sync_items_total": sum(c["sync_items_count"] for c in courses_out),
            "vA_total_min": round(sum(c["dur_s"] for c in courses_out) / 60.0, 2),
            "vB_total_min": round(sum(c["dur_s"] for c in courses_out) / 60.0, 2),
            "v1_total_min": round(sum(c["v1"]["dur_s"] for c in courses_out) / 60.0, 2),
            "v1_slides_rendered": sum(c["v1"]["slides_rendered"] for c in courses_out),
            "total_embedded_videos": (
                len(courses_out) * 3
                + len(vB_audit_clips_out)
                + len(v1_special_clips)
                + 1
                + len(dec26_videos)
            ),
        },
        "courses": courses_out,
        "mechanisms": all_mechanisms,
        "vB_audit_clips": vB_audit_clips_out,
        "v1_special_clips": v1_special_clips,
        "proto_showcase": proto_showcase,
        "dec26_videos": dec26_videos,
    }

    out_json = OUT_DIR / "report_data.json"
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Saved report_data.json successfully. Summary:", json.dumps(payload["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
