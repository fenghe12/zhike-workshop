"""Head-to-head self-acceptance audit & Before/After visual QA generator:
Existing publication/01..08 vs New sync_v2/01..08 across all 8 university PPTX courses.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from universal_ground_and_repair import (
    UNSEEN_BASE,
    SYNC_V2_ROOT,
    box_area_ratio,
    check_and_repair_dates,
    detect_hidden_slides,
    detect_symbol_mismatch,
    find_pptx_for_course,
    parse_native,
    parse_real_ocr,
)
from visual_cue_engine import get_font

PLACEHOLDERS = {"第一镜头", "第二镜头", "镜头一", "镜头二", "概念", "标题"}


def ffprobe_video(mp4_path: Path) -> dict[str, Any]:
    pr = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,nb_frames,r_frame_rate,avg_frame_rate,duration",
            "-of", "json", str(mp4_path),
        ],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(pr.stdout)
    vst = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    ast = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    vdur = float(vst.get("duration") or data.get("format", {}).get("duration") or 0.0)
    adur = float(ast.get("duration") or 0.0)
    return {
        "width": int(vst.get("width") or 0),
        "height": int(vst.get("height") or 0),
        "r_frame_rate": vst.get("r_frame_rate"),
        "nb_frames": int(vst.get("nb_frames") or 0),
        "video_dur_s": round(vdur, 4),
        "audio_dur_s": round(adur, 4),
        "av_stream_diff_ms": round(abs(vdur - adur) * 1000.0, 2),
        "size_mb": round(int(data.get("format", {}).get("size") or 0) / (1024 * 1024), 2),
    }


def decode_full_check(mp4_path: Path) -> tuple[bool, str]:
    pr = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(mp4_path), "-f", "null", "-"],
        capture_output=True, text=True, timeout=240,
    )
    return pr.returncode == 0, pr.stderr.strip()[:400]


def extract_pcm_16k(path: Path) -> np.ndarray:
    raw = subprocess.check_output(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
        timeout=120,
    )
    return np.frombuffer(raw, np.int16)


def audit_track(cid: str, track: str) -> dict[str, Any]:
    pptx_p = find_pptx_for_course(cid)
    total_pptx, hidden_pages = detect_hidden_slides(pptx_p)
    hidden_set = set(hidden_pages)
    expected_visible = [p for p in range(1, total_pptx + 1) if p not in hidden_set]
    data_dir = UNSEEN_BASE / "publication" / cid / "data" / f"c{cid}"

    if track == "publication":
        mp4_p = UNSEEN_BASE / "publication" / cid / "output" / cid / "master.mp4"
        tl_p = UNSEEN_BASE / "publication" / cid / "output" / cid / "timeline.json"
        comp_tl_p = UNSEEN_BASE / "publication" / cid / "compiled" / f"c{cid}" / "timeline.json"
        voice_p = data_dir / "voice.wav"
    else:
        mp4_p = SYNC_V2_ROOT / "courses" / cid / "master.mp4"
        tl_p = SYNC_V2_ROOT / "courses" / cid / "timeline.json"
        comp_tl_p = tl_p
        voice_p = SYNC_V2_ROOT / "courses" / cid / "voice.wav"

    issues: list[dict[str, Any]] = []
    if not mp4_p.is_file() or not tl_p.is_file():
        return {"cid": cid, "track": track, "passed": False, "issues": [{"category": "MISSING_OUTPUT", "detail": str(mp4_p)}]}

    probe = ffprobe_video(mp4_p)
    dec_ok, dec_err = decode_full_check(mp4_p)
    if not dec_ok:
        issues.append({"category": "DECODE_ERROR", "page": 0, "detail": dec_err})
    if (probe["width"], probe["height"]) != (1920, 1080):
        issues.append({"category": "RESOLUTION_MISMATCH", "page": 0, "detail": f"{probe['width']}x{probe['height']}"})
    if probe["r_frame_rate"] != "24/1":
        issues.append({"category": "FPS_MISMATCH", "page": 0, "detail": str(probe["r_frame_rate"])})
    if probe["av_stream_diff_ms"] > 41.67:
        issues.append({"category": "AV_MUX_DRIFT", "page": 0, "detail": f"{probe['av_stream_diff_ms']}ms"})

    tl = json.loads(tl_p.read_text(encoding="utf-8"))
    comp_tl = json.loads(comp_tl_p.read_text(encoding="utf-8"))
    comp_by_p = {int(pg["page"]): pg for pg in comp_tl.get("pages", [])}

    if probe["nb_frames"] != int(tl.get("frames", -1)):
        issues.append({"category": "FRAME_COUNT_MISMATCH", "page": 0, "detail": f"mp4={probe['nb_frames']} vs tl={tl.get('frames')}"})

    # Audio-visual correlation check
    av_corr, av_delta_ms = None, None
    if voice_p.is_file():
        a_mp4 = extract_pcm_16k(mp4_p)
        a_ref = extract_pcm_16k(voice_p)
        av_delta_ms = round(abs(len(a_mp4) - len(a_ref)) / 16.0, 2)
        n = min(len(a_mp4), len(a_ref))
        if n > 0:
            af = a_mp4[:n:2].astype(float)
            rf = a_ref[:n:2].astype(float)
            denom = float(np.linalg.norm(af) * np.linalg.norm(rf))
            av_corr = round(float((af @ rf) / denom), 6) if denom > 0 else 0.0
            if av_corr < 0.95:
                issues.append({"category": "AUDIO_MISMATCH", "page": 0, "detail": f"corr={av_corr}"})
        if av_delta_ms > 41.67:
            issues.append({"category": "AV_DURATION_DRIFT", "page": 0, "detail": f"{av_delta_ms}ms"})

    pages = tl.get("pages", [])
    actual_pages = [int(pg["page"]) for pg in pages]
    included_hidden = sorted(set(actual_pages) & hidden_set)
    for hp in included_hidden:
        issues.append({"category": "HIDDEN_SLIDE_INCLUDED", "page": hp, "detail": f"Hidden slide p{hp} included"})
    missing_vis = sorted(set(expected_visible) - set(actual_pages))
    if missing_vis:
        issues.append({"category": "MISSING_VISIBLE_PAGES", "page": missing_vis[0], "detail": f"Missing {missing_vis[:10]}"})

    max_area = 0.0
    cue_count = 0
    for pg in pages:
        pn = int(pg["page"])
        cpg = comp_by_p.get(pn, pg)
        w, h = cpg.get("size", [2267, 1700])
        ocr_items = parse_real_ocr(data_dir / f"{pn}.ocr.json", w, h)
        _, _, native_objs = parse_native(data_dir / f"{pn}.native.json", w, h)
        beats = cpg.get("beats", [])

        # Viewport clipping check
        for sh in pg.get("shots", []):
            if sh.get("layout") != "original":
                issues.append({"category": "VIEWPORT_CLIPPING_RISK", "page": pn, "detail": str(sh)})

        # Date mismatch check
        for bi, b in enumerate(beats):
            sub = str(b.get("subtitle", ""))
            _, dreps = check_and_repair_dates(ocr_items, native_objs, sub)
            if dreps:
                issues.append({"category": "FACTUAL_DATE_MISMATCH", "page": pn, "detail": f"beat {bi}: {dreps}"})

        meas_by_id = {m["id"]: m for m in pg.get("measurements", [])}
        events = pg.get("events", [])
        if not events:
            issues.append({"category": "NO_VISUAL_CUE", "page": pn, "detail": "0 events"})

        for ev in events:
            cue_count += 1
            eid = ev["id"]
            box = ev["box"]
            ar = box_area_ratio(box, w, h)
            max_area = max(max_area, ar)
            concept = str(ev.get("concept", "")).strip()

            if concept in PLACEHOLDERS:
                issues.append({"category": "PLACEHOLDER_CONCEPT_TITLE", "page": pn, "detail": f"{eid}: {concept}"})
            if abs(float(ev["on"]) - float(ev["time"])) > 0.45 or float(ev["off"]) <= float(ev["on"]) + 0.24:
                issues.append({"category": "CUE_SYNC_DRIFT", "page": pn, "detail": f"{eid}: on={ev['on']} t={ev['time']} off={ev['off']}"})
            if not (0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h):
                issues.append({"category": "OUT_OF_BOUNDS_BOX", "page": pn, "detail": f"{eid}: {box} vs {[w,h]}"})
            if box[3] < 0.05 * h or box[1] > 0.945 * h:
                issues.append({"category": "HEADER_FOOTER_MISPOINT", "page": pn, "detail": f"{eid}: {box}"})
            if ar >= 0.75:
                issues.append({"category": "OVERSIZED_CUE_BOX", "page": pn, "detail": f"{eid}: area={ar:.3f} box={box}"})
            elif ar >= 0.45:
                issues.append({"category": "COARSE_CUE_BOX_GT45", "page": pn, "detail": f"{eid}: area={ar:.3f} box={box}"})

            bi = int(ev.get("beat", 0))
            b_sub = str(beats[bi].get("subtitle", "")) if 0 <= bi < len(beats) else ""
            sym_mis = detect_symbol_mismatch(ev, b_sub, ocr_items)
            if sym_mis is not None:
                issues.append({"category": "SYMBOL_MISMATCH", "page": pn, "detail": f"{eid}: want={sym_mis['want']} got={sym_mis['got']}"})

            m = meas_by_id.get(eid)
            if m:
                if int(m.get("changed", 0)) <= 0:
                    issues.append({"category": "INVISIBLE_CUE", "page": pn, "detail": eid})
                if int(m.get("stroke_overlap") or 0) > 0:
                    issues.append({"category": "STROKE_OCCLUSION", "page": pn, "detail": f"{eid}: {m.get('stroke_overlap')}"})
                if len(m.get("rect", [])) == 4 and m["rect"][3] > 965:
                    issues.append({"category": "SUBTITLE_BAND_OVERLAP", "page": pn, "detail": f"{eid}: ry2={m['rect'][3]}"})

    cat_counts: dict[str, int] = {}
    for iss in issues:
        cat_counts[iss["category"]] = cat_counts.get(iss["category"], 0) + 1

    hard_cats = {
        "MISSING_OUTPUT", "DECODE_ERROR", "RESOLUTION_MISMATCH", "FPS_MISMATCH",
        "AV_MUX_DRIFT", "FRAME_COUNT_MISMATCH", "AUDIO_MISMATCH", "AV_DURATION_DRIFT",
        "HIDDEN_SLIDE_INCLUDED", "MISSING_VISIBLE_PAGES", "VIEWPORT_CLIPPING_RISK",
        "FACTUAL_DATE_MISMATCH", "NO_VISUAL_CUE", "PLACEHOLDER_CONCEPT_TITLE",
        "CUE_SYNC_DRIFT", "OUT_OF_BOUNDS_BOX", "HEADER_FOOTER_MISPOINT",
        "OVERSIZED_CUE_BOX", "COARSE_CUE_BOX_GT45", "SYMBOL_MISMATCH",
        "INVISIBLE_CUE", "STROKE_OCCLUSION", "SUBTITLE_BAND_OVERLAP",
    }
    hard_fails = [x for x in issues if x["category"] in hard_cats]
    return {
        "cid": cid,
        "track": track,
        "probe": probe,
        "decode_ok": dec_ok,
        "av_corr": av_corr,
        "av_delta_ms": av_delta_ms,
        "pages": len(pages),
        "included_hidden": len(included_hidden),
        "cue_count": cue_count,
        "max_area_ratio": round(max_area, 4),
        "issue_counts": cat_counts,
        "hard_fail_count": len(hard_fails),
        "passed": len(hard_fails) == 0,
        "sample_issues": hard_fails[:12],
    }


def extract_frame_at(mp4_path: Path, time_s: float) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(mp4_path))
    if not cap.isOpened():
        return None
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(time_s * 24.0))))
    ok, img = cap.read()
    cap.release()
    return img if ok else None


def find_event_mid_time(tl_path: Path, page: int, ev_idx: int) -> float | None:
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    for pg in tl.get("pages", []):
        if int(pg["page"]) == page:
            evs = pg.get("events", [])
            if ev_idx < len(evs):
                ev = evs[ev_idx]
                return float(pg["start_s"]) + 0.5 * (float(ev["on"]) + float(ev["off"]))
            return 0.5 * (float(pg["start_s"]) + float(pg["end_s"]))
    return None


def make_before_after_sheet(pairs: list[tuple[str, int, int, str]], out_jpg: Path) -> None:
    """Create side-by-side Before (Existing publication) vs After (New sync_v2) visual QA contact sheet."""
    tw, th = 720, 405
    hdr_h = 34
    pad = 12
    cols = 2
    rows = len(pairs)
    W = cols * tw + (cols + 1) * pad
    H = rows * (th + hdr_h) + (rows + 1) * pad + 44
    sheet = Image.new("RGB", (W, H), (18, 22, 30))
    dr = ImageDraw.Draw(sheet)
    f_title = get_font(22)
    f_hdr = get_font(17)
    dr.text((pad, 10), "Left: Existing publication (Codex)    |    Right: New Sync v2 Visual Cue Engine", font=f_title, fill=(241, 245, 249))

    for ri, (cid, page, ev_idx, caption) in enumerate(pairs):
        y_top = 44 + pad + ri * (th + hdr_h + pad)
        pub_mp4 = UNSEEN_BASE / "publication" / cid / "output" / cid / "master.mp4"
        pub_tl = UNSEEN_BASE / "publication" / cid / "output" / cid / "timeline.json"
        v2_mp4 = SYNC_V2_ROOT / "courses" / cid / "master.mp4"
        v2_tl = SYNC_V2_ROOT / "courses" / cid / "timeline.json"

        t_pub = find_event_mid_time(pub_tl, page, ev_idx)
        t_v2 = find_event_mid_time(v2_tl, page, ev_idx)
        fr_pub = extract_frame_at(pub_mp4, t_pub) if t_pub is not None else None
        fr_v2 = extract_frame_at(v2_mp4, t_v2) if t_v2 is not None else None

        for ci, (tag, fr, t_s) in enumerate([
            (f"OLD publication/{cid} p{page} ({caption})", fr_pub, t_pub),
            (f"NEW sync_v2/{cid} p{page} ({caption})", fr_v2, t_v2),
        ]):
            x_left = pad + ci * (tw + pad)
            col_bg = (127, 29, 29) if ci == 0 else (6, 95, 70)
            dr.rectangle((x_left, y_top, x_left + tw, y_top + hdr_h), fill=col_bg)
            t_str = f"t={t_s:.1f}s" if t_s is not None else "N/A"
            dr.text((x_left + 10, y_top + 6), f"{tag} [{t_str}]", font=f_hdr, fill=(248, 250, 252))
            if fr is not None:
                im_r = Image.fromarray(cv2.cvtColor(cv2.resize(fr, (tw, th), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB))
                sheet.paste(im_r, (x_left, y_top + hdr_h))

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_jpg), quality=88)
    print(f"[QA SHEET] Wrote {out_jpg} ({out_jpg.stat().st_size // 1024} KB)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cids", default="01,02,03,04,05,06,07,08")
    args = ap.parse_args()
    cids = [x.strip().zfill(2) for x in args.cids.split(",") if x.strip()]

    report: dict[str, Any] = {"courses": {}, "summary": {}}
    pub_pass = 0
    v2_pass = 0
    for cid in cids:
        r_pub = audit_track(cid, "publication")
        r_v2 = audit_track(cid, "sync_v2")
        if r_pub["passed"]:
            pub_pass += 1
        if r_v2["passed"]:
            v2_pass += 1
        report["courses"][cid] = {"publication": r_pub, "sync_v2": r_v2}
        print(
            f"[AUDIT c{cid}] OLD pub: pass={r_pub['passed']} hard_fails={r_pub['hard_fail_count']} {r_pub['issue_counts']}  ||  "
            f"NEW v2: pass={r_v2['passed']} hard_fails={r_v2['hard_fail_count']} av_corr={r_v2['av_corr']} "
            f"av_ms={r_v2['av_delta_ms']} max_ar={r_v2['max_area_ratio']} {r_v2['issue_counts']}",
            flush=True,
        )

    report["summary"] = {
        "total_courses": len(cids),
        "publication_passed": pub_pass,
        "sync_v2_passed": v2_pass,
    }
    rep_p = SYNC_V2_ROOT / "head_to_head_audit.json"
    rep_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SUMMARY] publication={pub_pass}/{len(cids)} passed  |  sync_v2={v2_pass}/{len(cids)} passed -> {rep_p}", flush=True)

    # Generate Before/After visual QA contact sheets for visual inspection
    qa_dir = SYNC_V2_ROOT / "qa_sheets"
    defect_pairs = [
        ("02", 15, 1, "oversized matrix cue"),
        ("03", 50, 1, "clipped oval wine chart"),
        ("05", 82, 1, "Screen Space Diagram"),
        ("05", 119, 1, "far plane f vs n"),
        ("05", 141, 0, "May 3rd date fix"),
        ("06", 1, 0, "dark bg contrast"),
        ("06", 8, 1, "dual panel Diffusion Cut off"),
        ("07", 16, 0, "CFHT observatory photo"),
    ]
    make_before_after_sheet(defect_pairs, qa_dir / "qa_defects_before_after.jpg")

    course_pairs = [
        ("01", 7, 0, "Stanford CS106AX code"),
        ("02", 62, 0, "UW CSE312 formulas"),
        ("03", 13, 0, "Rutgers CS210 scatter"),
        ("04", 67, 0, "UCSD CSE130 type rules"),
        ("05", 129, 0, "UOregon CIS441 view"),
        ("06", 3, 1, "UCB Astro CMB spectrum"),
        ("07", 21, 0, "Cornell Astro M32"),
        ("08", 2, 1, "JMU Bio spatial scale"),
    ]
    make_before_after_sheet(course_pairs, qa_dir / "qa_all8_before_after.jpg")


if __name__ == "__main__":
    main()
