#!/usr/bin/env python3
"""Mac-to-HIT Frontier Orchestrator: Antigravity (`agy`) / Gemini Hydrogen Authoring + HIT RTX 4090 Production.

Zero local Qwen3.6-35B-A3B! Splits work cleanly across both machines:
  - HIT Server (10.70.29.46:30005, RTX 4090 48 GB + 64 CPU cores):
      Stage 1: PPTX OOXML + LibreOffice/PyMuPDF extraction
      Stage 2b: Headless Skia 22%/55%/85% mechanism rendering & motion checks
      Stage 3: Local CosyVoice 3 (calm professor OR zero-shot custom teacher voice clone)
      Stage 4: Native sm_89 Vidu S3 + 3-backend matting (`birefnet_vitmatte` | `birefnet` | `rvm`)
      Stage 5: Full Synced Base Lecture 1080p24 render (sub-beat sync + 5+1 Visual Cues + bespoke mechanisms)
      Stage 6: Continuous-Teacher Live Danmaku Q&A render + seamless base-lecture splicing
  - Local Mac Workstation (Antigravity `agy` / Gemini Hydrogen via proxy):
      Stage 2a: Full-deck `storyboard.json`, bespoke Skia mechanism Python code (`animations/*.py`),
                course-grounded `qa_plan.json`, and Gemini 4 Hydrogen visual audit & rewrite loop!
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartcourse_film_proto/src"))
sys.path.insert(0, str(ROOT / "live_qa_proto"))

from frontier_director import author_full_storyboard, author_qa_plan
from mechanism_visual_gate import ensure_verified_mechanism


def _ssh_base(sock: str, host: str, port: str) -> list[str]:
    return ["ssh", "-S", sock, "-o", "BatchMode=yes", "-p", port, host]


def _run_ssh(sock: str, host: str, port: str, remote_cmd: str) -> None:
    subprocess.run(_ssh_base(sock, host, port) + [remote_cmd], check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="Orchestrate Antigravity/Hydrogen authoring locally + HIT RTX 4090 rendering remotely")
    ap.add_argument("--pptx", type=Path, required=True, help="Local .pptx file")
    ap.add_argument("--slug", required=True, help="Short course slug (e.g. demo_prob)")
    ap.add_argument("--course-tag", default="高校专业课")
    ap.add_argument("--course-code", default="SMARTCOURSE")
    ap.add_argument("--director-backend", choices=["agy", "gemini", "openai_compat"], default="agy")
    ap.add_argument("--director-model", default=None)
    ap.add_argument("--voice-preset", choices=["serious_female", "serious_male"], default="serious_female")
    ap.add_argument("--teacher-voice-wav", type=Path, default=None)
    ap.add_argument("--teacher-voice-text", default="")
    ap.add_argument("--matte-backend", choices=["rvm", "birefnet", "birefnet_vitmatte"], default="birefnet_vitmatte")
    ap.add_argument("--n-qa", type=int, default=3)
    ap.add_argument("--skip-vidu", action="store_true", help="Skip Vidu S3 digital human generation while running all other stages end-to-end")
    ap.add_argument("--pause-qwen", action="store_true")
    ap.add_argument("--ssh-sock", default="/Users/Apple/.ssh/zhike-mooc-full-20261128.sock")
    ap.add_argument("--ssh-host", default="root@10.70.29.46")
    ap.add_argument("--ssh-port", default="30005")
    args = ap.parse_args()

    local_work = ROOT / "live_qa_proto/work_all12/hit_jobs" / args.slug
    local_work.mkdir(parents=True, exist_ok=True)
    remote_work = f"/root/fh2/smartcourse/film_qa_v2/work/{args.slug}"

    # 1. Stage 1 on HIT (extract PPTX & reference PNGs)
    print(f"[ORCH 1/4] Uploading {args.pptx.name} & running Stage 1 extraction on HIT...", flush=True)
    _run_ssh(args.ssh_sock, args.ssh_host, args.ssh_port, f"mkdir -p '{remote_work}/input'")
    subprocess.run(
        ["scp", "-o", f"ControlPath={args.ssh_sock}", "-o", "BatchMode=yes", "-P", args.ssh_port, str(args.pptx), f"{args.ssh_host}:{remote_work}/input/{args.pptx.name}"],
        check=True,
    )
    _run_ssh(
        args.ssh_sock, args.ssh_host, args.ssh_port,
        f"source /root/fh2/smartcourse/film_qa_v2/env.sh && CUDA_VISIBLE_DEVICES='' "
        f"\"$FILM_V2_PYTHON\" -u \"$FILM_V2_ROOT/repo/live_qa_proto/hit_offline_pipeline.py\" "
        f"--pptx '{remote_work}/input/{args.pptx.name}' --work-dir '{remote_work}' "
        f"--course-slug '{args.slug}' --course-tag '{args.course_tag}' --course-code '{args.course_code}' "
        f"--director-backend agent_handoff --n-qa {args.n_qa}",
    )

    # Pull extracted deck + slide PNGs locally for Frontier / Antigravity / Hydrogen authoring
    p_pull = subprocess.Popen(
        _ssh_base(args.ssh_sock, args.ssh_host, args.ssh_port) + [f"tar -cf - -C '{remote_work}' extracted"],
        stdout=subprocess.PIPE,
    )
    subprocess.run(["tar", "-xf", "-", "-C", str(local_work)], stdin=p_pull.stdout, check=True)
    assert p_pull.wait() == 0

    # Remap extracted slide_png paths to local_work for local visual inspection
    deck_json = local_work / "extracted/extracted_deck.json"
    deck = json.loads(deck_json.read_text(encoding="utf-8"))
    for sl in deck.get("slides", []):
        if sl.get("slide_png"):
            sl["slide_png"] = str(local_work / "extracted/slide_pngs" / Path(sl["slide_png"]).name)
        for im in sl.get("embedded_images", []):
            im["path"] = str(local_work / "extracted/embedded_images" / Path(im["path"]).name)

    # 2. Stage 2 locally via Antigravity (`agy`) / Gemini Hydrogen (ZERO Qwen3.6!)
    print(f"[ORCH 2/4] Authoring full storyboard, bespoke Skia mechanisms & Q&A via {args.director_backend} (ZERO Qwen3.6)...", flush=True)
    sb_path = author_full_storyboard(
        deck, local_work, backend=args.director_backend, model=args.director_model,
        course_slug=args.slug, course_tag=args.course_tag, course_code=args.course_code,
    )
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    qa_path = author_qa_plan(
        deck, sb, local_work, backend=args.director_backend, model=args.director_model, n_qa=args.n_qa,
    )

    # Author & strictly verify (22%/55%/85% + Frontier/Hydrogen vision + auto-rewrite, NO FALLBACK!) every custom mechanism
    anim_dir = local_work / "animations"
    anim_dir.mkdir(parents=True, exist_ok=True)
    deck_by_page = {int(s["visible_page"]): s for s in deck["slides"]}
    for sl in sb.get("slides", []):
        if sl.get("template") != "custom_mechanism":
            continue
        pn = int(sl["page"])
        mid = str(sl.get("mechanism_id") or f"{args.slug}_p{pn:02d}_mech")
        mpath = anim_dir / f"{mid}.py"
        d_sl = deck_by_page.get(pn, {"visible_page": pn, "title": sl.get("headline", ""), "texts": []})
        sl_verify = {**sl, "total_slides": len(sb.get("slides", [])), "course_code": args.course_code}
        ensure_verified_mechanism(
            sl_verify, d_sl, mpath, theme_id=sb.get("theme_id", "math_obsidian"),
            verify_dir=local_work / "mech_verify", backend=args.director_backend, model=args.director_model,
        )
        # Store remote path for HIT execution
        sl["mechanism_module"] = f"{remote_work}/animations/{mpath.name}"
    sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3. Upload verified storyboard + bespoke mechanism code + Q&A plan (+ optional teacher voice WAV) to HIT
    print(f"[ORCH 3/4] Uploading verified storyboard, animations & Q&A plan to HIT...", flush=True)
    tar_items = ["storyboard.json", "qa_plan.json", "animations"]
    p_push = subprocess.Popen(["tar", "-cf", "-", "-C", str(local_work)] + tar_items, stdout=subprocess.PIPE)
    subprocess.run(
        _ssh_base(args.ssh_sock, args.ssh_host, args.ssh_port) + [f"tar -xf - -C '{remote_work}'"],
        stdin=p_push.stdout,
        check=True,
    )
    assert p_push.wait() == 0

    voice_flags = f"--voice-preset '{args.voice_preset}'"
    if args.teacher_voice_wav and args.teacher_voice_wav.is_file():
        r_wav = f"{remote_work}/input/{args.teacher_voice_wav.name}"
        subprocess.run(
            ["scp", "-o", f"ControlPath={args.ssh_sock}", "-o", "BatchMode=yes", "-P", args.ssh_port, str(args.teacher_voice_wav), f"{args.ssh_host}:{r_wav}"],
            check=True,
        )
        voice_flags += f" --teacher-voice-wav '{r_wav}' --teacher-voice-text {json.dumps(args.teacher_voice_text, ensure_ascii=False)}"

    # 4. Run Stages 3-6 on HIT RTX 4090 + 64-core CPU
    print(f"[ORCH 4/4] Running HIT CosyVoice 3 + {'[SKIP VIDU]' if args.skip_vidu else f'sm_89 Vidu S3 + {args.matte_backend}'} + Full Synced Film & Live Q&A Splice...", flush=True)
    pq = "--pause-qwen" if args.pause_qwen else ""
    sv = "--skip-vidu" if args.skip_vidu else ""
    _run_ssh(
        args.ssh_sock, args.ssh_host, args.ssh_port,
        f"source /root/fh2/smartcourse/film_qa_v2/env.sh && "
        f"\"$FILM_V2_PYTHON\" -u \"$FILM_V2_ROOT/repo/live_qa_proto/hit_offline_pipeline.py\" "
        f"--pptx '{remote_work}/input/{args.pptx.name}' --work-dir '{remote_work}' "
        f"--course-slug '{args.slug}' --course-tag '{args.course_tag}' --course-code '{args.course_code}' "
        f"--director-backend prebuilt --matte-backend '{args.matte_backend}' {voice_flags} {pq} {sv} --keep-raw",
    )
    out_local = local_work / "delivered"
    out_local.mkdir(parents=True, exist_ok=True)
    for r_file in (
        f"{remote_work}/{args.slug}_live_danmaku_qa_1080p24.mp4",
        f"{remote_work}/{args.slug}_qa_highlights_1080p24.mp4",
        f"{remote_work}/base_film/{args.slug}_base_synced_vidu_1080p24.mp4",
        f"{remote_work}/pipeline_summary.json",
    ):
        subprocess.run(
            ["scp", "-o", f"ControlPath={args.ssh_sock}", "-o", "BatchMode=yes", "-P", args.ssh_port, f"{args.ssh_host}:{r_file}", f"{out_local}/"],
            check=False,
        )
    print(f"[ORCH COMPLETE] Delivered final 1080p24 videos locally to: {out_local}", flush=True)


if __name__ == "__main__":
    main()
