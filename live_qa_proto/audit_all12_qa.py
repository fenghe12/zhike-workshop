#!/usr/bin/env python3
"""Deep Quantitative & Visual Quality Audit Gate for All 12 Interactive Live-Danmaku Q&A Courses.

For EVERY course, checks:
1. Stream integrity via ffprobe (1920x1080, 24fps, 48kHz AAC) + full ffmpeg error-free decode.
2. Teacher closed-mouth listening vs active speaking face close-ups (`audit_all12/{slug}_faces.jpg`)
   and quantitative mouth-region pixel motion (`mouth_MAD_speak > mouth_MAD_listen`).
3. Karaoke anti-collision pop-zoom + dynamic PPT board Beat 0 & Beat 1 animation vitality + splice
   continuity (`audit_all12/{slug}_boards_karaoke.jpg` + `board_beat0_mad`, `board_beat1_mad`).
4. Combined 12-course cross-course overview sheet (`audit_all12/all12_overview_sheet.jpg`).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import wave
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
OUT_DIR = ROOT / "live_qa_proto/out_all12"
TMP_DIR = ROOT / "live_qa_proto/work_all12/tmp"
TTS_DIR = ROOT / "live_qa_proto/work_all12/tts"
AUDIT_DIR = OUT_DIR / "audit_all12"


def _wav_dur(p: Path) -> float | None:
    if not p.is_file():
        return None
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _grab(mp4: Path, t: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(mp4))
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0)
    ok, fr = cap.read()
    cap.release()
    return fr if ok else np.zeros((1080, 1920, 3), np.uint8)


def audit_course(slug: str) -> dict[str, Any]:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    tl = json.loads((OUT_DIR / "timelines" / f"{slug}_timeline.json").read_text(encoding="utf-8"))
    full_mp4 = Path(tl["full_video"])
    hi_mp4 = Path(tl["highlights_video"])

    # 1. Stream & full decode verification
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_name,width,height,r_frame_rate,sample_rate", "-of", "json", str(full_mp4)],
            text=True,
        )
    )
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(hi_mp4), "-f", "null", "-"], check=True)
    v_st = next(s for s in probe["streams"] if s["codec_name"] == "h264")
    a_st = next(s for s in probe["streams"] if s["codec_name"] == "aac")
    spec_ok = (v_st["width"] == 1920 and v_st["height"] == 1080 and v_st["r_frame_rate"] == "24/1" and a_st["sample_rate"] == "48000")

    face_rows = []
    board_rows = []
    ep_metrics = []
    hero_tile = None

    for ep in tl["qa_timeline"]:
        qid = ep["id"]
        ep_mp4 = TMP_DIR / f"{qid}_episode.mp4"
        src = ep_mp4 if ep_mp4.is_file() else full_mp4
        off = 0.0 if ep_mp4.is_file() else ep["abs_start_s"]
        l_dur = ep["teacher_open_s"] - ep["abs_start_s"]
        b_s = ep["answer_board_s"] - ep["abs_start_s"]
        b_e = ep["teacher_close_s"] - ep["abs_start_s"]
        tot = ep["abs_end_s"] - ep["abs_start_s"]

        # Face close-up strip (Listening vs Open Speaking vs Middle Dynamic Board Beat0/Beat1 vs Closing)
        b_dur = max(2.0, b_e - b_s)
        ans0_d = _wav_dur(TTS_DIR / f"{qid}_ans0.wav")
        b0_dur = min(b_dur * 0.78, max(2.0, (ans0_d + 0.25))) if ans0_d else (0.50 * b_dur)
        b1_dur = max(2.0, b_dur - b0_dur)

        f_tiles = []
        for lbl, dt, x_shift in [
            (f"{qid} L@1.6s", 1.6, 0), (f"{qid} L@-0.3s", max(0.6, l_dur - 0.3), 0),
            (f"{qid} Open", l_dur + 0.8, 0),
            (f"{qid} BoardB0", b_s + 0.45 * b0_dur, 54),
            (f"{qid} BoardB1", b_s + b0_dur + 0.45 * b1_dur, 54),
            (f"{qid} Close", b_e + 2.0, 0),
        ]:
            x0 = 1460 + x_shift
            crop = _grab(src, off + dt)[110:450, x0 : min(1920, x0 + 340)]
            crop = cv2.resize(crop, (200, 200), interpolation=cv2.INTER_AREA)
            cv2.rectangle(crop, (0, 0), (155, 22), (10, 20, 40), -1)
            cv2.putText(crop, lbl, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (255, 255, 255), 1, cv2.LINE_AA)
            f_tiles.append(crop)
        face_rows.append(np.hstack(f_tiles))

        # Quantitative mouth motion (listen vs open speak vs middle-board explain) & board vitality (Beat 0 & Beat 1)
        l_fs = [_grab(src, off + 0.9 + k * 0.4)[240:330, 1560:1680].astype(np.float32) for k in range(min(8, int((l_dur - 1.3) / 0.4)))]
        s_fs = [_grab(src, off + l_dur + 0.5 + k * 0.4)[240:330, 1560:1680].astype(np.float32) for k in range(7)]
        e_fs = [_grab(src, off + b_s + 1.0 + k * 0.4)[240:330, 1614:1734].astype(np.float32) for k in range(8)]
        l_mad = float(np.mean([np.mean(np.abs(l_fs[k + 1] - l_fs[k])) for k in range(len(l_fs) - 1)])) if len(l_fs) > 1 else 0.0
        s_mad = float(np.mean([np.mean(np.abs(s_fs[k + 1] - s_fs[k])) for k in range(len(s_fs) - 1)])) if len(s_fs) > 1 else 0.0
        e_mad = float(np.mean([np.mean(np.abs(e_fs[k + 1] - e_fs[k])) for k in range(len(e_fs) - 1)])) if len(e_fs) > 1 else 0.0

        b0_a = _grab(src, off + b_s + 0.20 * b0_dur).astype(np.float32)
        b0_b = _grab(src, off + b_s + 0.76 * b0_dur).astype(np.float32)
        b1_a = _grab(src, off + b_s + b0_dur + 0.22 * b1_dur).astype(np.float32)
        b1_b = _grab(src, off + b_s + b0_dur + 0.82 * b1_dur).astype(np.float32)
        # Measure board vitality strictly on the left 1340px dynamic stage (x=56..1396, y=222..898) so teacher motion doesn't inflate board score!
        mad_b0 = float(np.mean(np.abs(b0_b[222:898, 44:1312] - b0_a[222:898, 44:1312])))
        mad_b1 = float(np.mean(np.abs(b1_b[222:898, 44:1312] - b1_a[222:898, 44:1312])))
        mad_sw = float(np.mean(np.abs(b1_a[222:898, 44:1312] - b0_b[222:898, 44:1312])))

        # Visual row: Karaoke Danmaku | Board Beat 0 | Board Beat 1 | Close Takeaway
        k_fr = _grab(src, off + min(3.0, l_dur * 0.45))
        if hero_tile is None:
            hero_tile = cv2.resize(k_fr, (480, 270), interpolation=cv2.INTER_AREA)
            cv2.rectangle(hero_tile, (0, 0), (260, 24), (10, 20, 40), -1)
            cv2.putText(hero_tile, f"{slug} ({ep['template']})", (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA)

        v_tiles = []
        for lbl, im in [
            (f"{qid} Danmaku", k_fr),
            (f"{qid} Beat0 ({ep['template'][:10]})", b0_b.astype(np.uint8)),
            (f"{qid} Beat1", b1_b.astype(np.uint8)),
            (f"{qid} Close", _grab(src, off + min(tot - 1.2, b_e + 2.5))),
        ]:
            sm = cv2.resize(im, (480, 270), interpolation=cv2.INTER_AREA)
            cv2.rectangle(sm, (0, 0), (250, 22), (10, 20, 40), -1)
            cv2.putText(sm, lbl, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (255, 255, 255), 1, cv2.LINE_AA)
            v_tiles.append(sm)
        board_rows.append(np.hstack(v_tiles))

        ep_metrics.append({
            "id": qid, "template": ep["template"],
            "mouth_mad_listen": round(l_mad, 2), "mouth_mad_speak": round(s_mad, 2),
            "mouth_mad_explain": round(e_mad, 2),
            "listen_quieter_than_speak": (s_mad > l_mad and e_mad > l_mad),
            "board_mad_b0": round(mad_b0, 2), "board_mad_switch": round(mad_sw, 2), "board_mad_b1": round(mad_b1, 2),
            "board_animated": (mad_b0 >= 0.12 and mad_b1 >= 0.12 and mad_sw >= 4.0),
        })

    faces_jpg = AUDIT_DIR / f"{slug}_faces.jpg"
    boards_jpg = AUDIT_DIR / f"{slug}_boards_karaoke.jpg"
    cv2.imwrite(str(faces_jpg), np.vstack(face_rows), [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    cv2.imwrite(str(boards_jpg), np.vstack(board_rows), [int(cv2.IMWRITE_JPEG_QUALITY), 90])

    all_ok = spec_ok and all(m["listen_quieter_than_speak"] and m["board_animated"] for m in ep_metrics)
    res = {
        "slug": slug, "spec_ok": spec_ok, "all_gates_pass": all_ok,
        "faces_jpg": str(faces_jpg), "boards_jpg": str(boards_jpg),
        "episodes": ep_metrics, "hero_tile": hero_tile,
    }
    print(f"[AUDIT {'PASS' if all_ok else 'WARN'}] {slug}: spec={spec_ok} | eps={[(m['id'], m['mouth_mad_listen'], m['mouth_mad_speak'], m['board_mad_b0'], m['board_mad_b1']) for m in ep_metrics]}", flush=True)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--courses", default="")
    args = ap.parse_args()

    tl_dir = OUT_DIR / "timelines"
    slugs = [s.strip() for s in args.courses.split(",") if s.strip()] if args.courses else sorted(p.stem.replace("_timeline", "") for p in tl_dir.glob("*_timeline.json"))
    results = []
    heroes = []
    for sl in slugs:
        r = audit_course(sl)
        heroes.append(r.pop("hero_tile"))
        results.append(r)

    if heroes:
        cols = 4
        while len(heroes) % cols != 0:
            heroes.append(np.zeros((270, 480, 3), np.uint8))
        grid = np.vstack([np.hstack(heroes[i : i + cols]) for i in range(0, len(heroes), cols)])
        cv2.imwrite(str(AUDIT_DIR / "all12_overview_sheet.jpg"), grid, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    (AUDIT_DIR / "master_audit_report.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    n_pass = sum(1 for r in results if r["all_gates_pass"])
    print(f"\nAUDIT SUMMARY: {n_pass}/{len(results)} courses passed all automated gates!", flush=True)


if __name__ == "__main__":
    main()
