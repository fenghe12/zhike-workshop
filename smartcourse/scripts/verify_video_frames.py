#!/usr/bin/env python3
"""Verify rendered lecture MP4, gate JSONs, and extract visual inspection frames."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def probe_mp4(mp4_path: Path) -> dict[str, object]:
    pr = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,width,height,nb_frames,duration",
            "-of",
            "json",
            str(mp4_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(pr.stdout)
    v_st = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a_st = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    v_dur = float(v_st.get("duration") or data.get("format", {}).get("duration") or 0.0)
    a_dur = float(a_st.get("duration") or 0.0)
    return {
        "width": int(v_st.get("width") or 0),
        "height": int(v_st.get("height") or 0),
        "nb_frames": int(v_st.get("nb_frames") or 0),
        "video_dur_s": round(v_dur, 2),
        "audio_dur_s": round(a_dur, 2),
        "av_diff_s": round(abs(v_dur - a_dur), 3),
        "size_mb": round(int(data.get("format", {}).get("size") or 0) / (1024 * 1024), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit SmartCourse session outputs and extract inspection frames.")
    parser.add_argument("session_dir", help="Local session output directory containing final_lecture.mp4 and turn_*/")
    parser.add_argument("--num-frames", type=int, default=8, help="Number of evenly spaced inspection frames")
    args = parser.parse_args()

    sdir = Path(args.session_dir).resolve()
    mp4 = sdir / "final_lecture.mp4"
    if not mp4.is_file():
        print(f"[ERROR] Missing video: {mp4}", file=sys.stderr)
        return 1

    meta = probe_mp4(mp4)
    print(f"[MP4] {mp4.name} | {meta['width']}x{meta['height']} | frames={meta['nb_frames']} | v={meta['video_dur_s']}s a={meta['audio_dur_s']}s (diff={meta['av_diff_s']}s) | {meta['size_mb']} MB")

    gate_ok = True
    tot_pt = 0.0
    tot_ct = 0.0
    for td in sorted(p for p in sdir.glob("turn_*") if p.is_dir() and (p / "artifact.json").is_file()):
        art = json.loads((td / "artifact.json").read_text(encoding="utf-8"))
        mr = art.get("metrics_runtime", {})
        tot_pt += float(mr.get("prompt_tokens", 0))
        tot_ct += float(mr.get("completion_tokens", 0))
        pre = json.loads((td / "pre_render_gate.json").read_text(encoding="utf-8")) if (td / "pre_render_gate.json").is_file() else {}
        mp = json.loads((td / "manim_post_gate.json").read_text(encoding="utf-8")) if (td / "manim_post_gate.json").is_file() else {}
        vp = json.loads((td / "vidu_post_gate.json").read_text(encoding="utf-8")) if (td / "vidu_post_gate.json").is_file() else {}
        for g in (pre, mp, vp):
            if g and not g.get("passed", True):
                gate_ok = False
        gaze = vp.get("checks", {}).get("gaze_stability", {})
        print(
            f"  {td.name} | act={art.get('teaching_action'):16s} | eng={art.get('engine'):15s} | fb={mr.get('fallback_used')} "
            f"| pre={pre.get('passed')} | manim={mp.get('passed')} | vidu_post={vp.get('passed')} {gaze}"
        )

    print(f"[TOKENS] prompt={tot_pt:.0f}, completion={tot_ct:.0f}, all_gates_passed={gate_ok}")

    frames_dir = sdir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    dur = float(meta["video_dur_s"])
    sample_ts = [2.4]
    if dur > 12.0:
        step = (dur - 7.0) / float(max(1, args.num_frames - 2))
        for i in range(args.num_frames - 2):
            sample_ts.append(round(5.5 + i * step, 1))
    sample_ts.append(round(max(1.0, dur - 2.0), 1))

    for idx, ts in enumerate(sample_ts, start=1):
        out_png = frames_dir / f"check_{idx:02d}_{ts:.1f}s.png"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", str(ts), "-i", str(mp4), "-frames:v", "1", str(out_png)],
            check=True,
            stdin=subprocess.DEVNULL,
        )
    print(f"[FRAMES] Extracted {len(sample_ts)} PNG frames into {frames_dir}")
    return 0 if gate_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
