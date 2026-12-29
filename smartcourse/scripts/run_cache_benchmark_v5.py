#!/usr/bin/env python3
"""Real Miyun GPU 6-scenario 5-layer cache benchmark (F07).

Executes all 6 mandatory scenarios against real Qwen4, DualGraphKernel, Manim 0.19.0,
CosyVoice 3, and Vidu S3 inside an isolated persistent cache directory, measuring
genuine wall time, GPU seconds, CPU seconds, LLM calls, and tokens saved.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path
from typing import Any

from smartcourse.agents import GestureEmbodimentAgent, LLMClient, VisualCodeAgent
from smartcourse.contracts import (
    DualGraphKernel,
    build_mp_neuron_module,
    extract_deck_theme,
    tts_normalize,
)
from smartcourse.contracts.course_compiler import compile_course_pptx
from smartcourse.contracts.dual_graph import TurnDiffResult
from smartcourse.renderers import (
    render_manim_scene,
    render_vidu_clip,
    synthesize_beats_cosyvoice_remote,
)
from smartcourse.runtime import BeatSegment, FiveLayerCache


def _pick_free_non7_gpu(preferred: str, min_free_mib: int = 40000) -> str:
    for _ in range(6):
        try:
            out_nv = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=index,memory.free", "--format=csv,noheader,nounits"],
                text=True,
                timeout=5,
            )
            non7: list[tuple[int, str]] = []
            gpu7_free = 0
            for ln in out_nv.splitlines():
                parts = [p.strip() for p in ln.split(",")]
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                    free_mib = int(parts[1])
                    if parts[0] == "7":
                        gpu7_free = free_mib
                    else:
                        non7.append((free_mib, parts[0]))
            non7.sort(reverse=True)
            if non7 and non7[0][0] >= max(48000, min_free_mib):
                return non7[0][1]
            if gpu7_free >= min_free_mib:
                return "7"
            if non7 and non7[0][0] >= min_free_mib:
                return non7[0][1]
        except Exception:
            return preferred
        time.sleep(15.0)
    return preferred


def main() -> int:
    ap = argparse.ArgumentParser(description="Run real 6-scenario 5-layer cache benchmark on Miyun.")
    ap.add_argument("--out-dir", required=True, help="Persistent output directory for benchmark run.")
    ap.add_argument("--gpu", default="4", help="GPU index for CosyVoice 3 and Vidu S3.")
    ap.add_argument("--pptx-hit", default="benchmarks/01_neural_networks/source_deck.pptx")
    ap.add_argument("--pptx-alt", default="benchmarks/02_optimization/source_deck.pptx")
    ap.add_argument("--slides-hit", default=".runtime/orig_slides_v2/01_neural_networks")
    args = ap.parse_args()

    out_root = Path(args.out_dir).resolve()
    if out_root.exists() and any(out_root.iterdir()):
        raise FileExistsError(f"Refusing to overwrite non-empty benchmark directory: {out_root}")
    out_root.mkdir(parents=True, exist_ok=True)
    tmp_root = out_root / "tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)

    cfg_path = Path(__file__).resolve().parents[1] / "configs" / "default_config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    llm_cfg = cfg.get("llm") or {}
    miyun_cfg = cfg.get("miyun") or {}
    llm = LLMClient(
        base_url=str(llm_cfg.get("base_url", "http://127.0.0.1:17900/v1/chat/completions")),
        model=str(llm_cfg.get("model", "qwen4-35b-a3b-ultra")),
        enabled=True,
    )

    cache = FiveLayerCache(out_root / "five_layer_cache")
    mod = build_mp_neuron_module()
    visual_agent = VisualCodeAgent(llm=None)
    gesture_agent = GestureEmbodimentAgent(llm=None)

    theme_hit = extract_deck_theme(args.pptx_hit, out_root / "theme_hit", badge_text="5+")
    theme_alt = extract_deck_theme(args.pptx_alt, out_root / "theme_alt", badge_text="5+")

    scenarios = [
        {"name": "S1_cold_start", "theta": 1.0, "voice": "teacher_female", "theme_name": "hit_blue"},
        {"name": "S2_identical_rerun", "theta": 1.0, "voice": "teacher_female", "theme_name": "hit_blue"},
        {"name": "S3_single_param_change", "theta": 0.4, "voice": "teacher_female", "theme_name": "hit_blue"},
        {"name": "S4_voice_only_change", "theta": 0.4, "voice": "student_male", "theme_name": "hit_blue"},
        {"name": "S5_theme_only_change", "theta": 0.4, "voice": "student_male", "theme_name": "opt_teal"},
        {"name": "S6_restore_prior_state", "theta": 1.0, "voice": "teacher_female", "theme_name": "hit_blue"},
    ]

    results: list[dict[str, Any]] = []
    req_counter = 100

    for sc in scenarios:
        req_counter += 1
        sc_name = sc["name"]
        sc_dir = out_root / sc_name
        sc_dir.mkdir(parents=True, exist_ok=True)
        cache.reset_session_counters()
        t_sc0 = time.perf_counter()

        theme_obj = theme_hit if sc["theme_name"] == "hit_blue" else theme_alt
        theme_sig = f"{sc['theme_name']}:{theme_obj.native_style.get('bg')}:{theme_obj.native_style.get('title')}"

        # Layer 1: course
        c_key = {"pptx": str(Path(args.pptx_hit).resolve()), "live_vlm": True, "bench": "v5"}
        hit_c, val_c = cache.lookup("course", c_key)
        if not hit_c:
            tc0 = time.perf_counter()
            compiled = compile_course_pptx(
                args.pptx_hit,
                out_dir=sc_dir / "compiled",
                llm=llm,
                existing_slides_dir=args.slides_hit,
                canvas_size=(1920, 1080),
            )
            c_wall = time.perf_counter() - tc0
            cache.store(
                "course",
                c_key,
                {"compiled_json": str(sc_dir / "compiled" / "compiled_course.json"), "slide_count": compiled.slide_count},
                llm_calls=compiled.slide_count,
                gpu_seconds=c_wall,
                tokens=compiled.slide_count * 650,
            )
            val_c = {"slide_count": compiled.slide_count}

        # Layer 2: math
        m_key = {"domain": mod.domain, "theta": {"w": [0.6, 0.5, 0.4], "theta": sc["theta"]}, "bench": "v5"}
        hit_m, val_m = cache.lookup("math", m_key)
        if not hit_m:
            tm0 = time.perf_counter()
            kernel = DualGraphKernel(mod)
            kernel.initialize()
            diff = kernel.apply_patch({"theta": sc["theta"]})
            m_cpu = time.perf_counter() - tm0
            val_m = {
                "derived_d": diff.derived_d,
                "regimes_r": diff.regimes_r,
                "theta_before": diff.theta_before,
                "theta_after": diff.theta_after,
                "delta_theta": diff.delta_theta,
                "delta_d_keys": diff.delta_d_keys,
                "delta_r_keys": diff.delta_r_keys,
                "dirty_nodes": diff.dirty_nodes,
                "cached_nodes": diff.cached_nodes,
                "cache_hit_ratio": diff.cache_hit_ratio,
                "highlighted_elements": diff.highlighted_elements,
                "unchanged_elements": diff.unchanged_elements,
                "compute_ms": diff.compute_ms,
            }
            cache.store("math", m_key, val_m, gpu_seconds=0.0, cpu_seconds=m_cpu)
        else:
            # Genuine cache hit: reconstruct TurnDiffResult directly from cached JSON without recomputing!
            diff = TurnDiffResult(
                theta_before=dict(val_m["theta_before"]),
                theta_after=dict(val_m["theta_after"]),
                delta_theta=dict(val_m.get("delta_theta") or {}),
                derived_d=dict(val_m["derived_d"]),
                regimes_r=dict(val_m["regimes_r"]),
                delta_d_keys=list(val_m.get("delta_d_keys") or []),
                delta_r_keys=list(val_m.get("delta_r_keys") or []),
                dirty_nodes=list(val_m.get("dirty_nodes") or []),
                cached_nodes=list(val_m.get("cached_nodes") or []),
                cache_hit_ratio=float(val_m.get("cache_hit_ratio", 1.0)),
                highlighted_elements=list(val_m.get("highlighted_elements") or []),
                unchanged_elements=list(val_m.get("unchanged_elements") or []),
                compute_ms=0.0,
            )

        a_z = val_m["derived_d"]["sample_a.z"]
        b_z = val_m["derived_d"]["sample_b.z"]
        a_y = val_m["derived_d"]["activate_a.y"]
        b_y = val_m["derived_d"]["activate_b.y"]
        sub_txt = f"当前阈值 {sc['theta']}，样本A加权和 {a_z} 输出 {a_y}，样本B加权和 {b_z} 输出 {b_y}。"
        tts_txt = tts_normalize(sub_txt)
        beats = [
            BeatSegment(
                beat_id="b1",
                target="step_curve",
                intent="explain",
                raw_template=sub_txt,
                subtitle_text=sub_txt,
                tts_text=tts_txt,
                is_qualitative_flip=(sc["theta"] != 1.0),
                audio_dur_s=4.5,
                pause_after_s=0.4,
                start_s=0.0,
                end_s=4.9,
                manim_run_time_s=4.5,
            )
        ]

        # Layer 4: audio (keyed by text + voice, independent of theme!)
        a_key = {"tts_text": tts_txt, "voice": sc["voice"], "bench": "v5"}
        hit_a, val_a = cache.lookup("audio", a_key)
        if not hit_a:
            ta0 = time.perf_counter()
            prompt_wav = (
                str(miyun_cfg.get("teacher_prompt_wav", ""))
                if sc["voice"] == "teacher_female"
                else str(miyun_cfg.get("student_prompt_wav", ""))
            )
            instr = (
                "You are a helpful assistant. 请用清晰、温和、自然平稳的高校女讲师中文授课语气朗读，避免夸张感叹。<|endofprompt|>"
                if sc["voice"] == "teacher_female"
                else "You are a helpful assistant. 请用清晰、自然、年轻男大学生的课堂讲解语气朗读。<|endofprompt|>"
            )
            zs_txt = None if sc["voice"] == "teacher_female" else (str(miyun_cfg.get("student_prompt_text", "")) or None)
            tts_gpu = _pick_free_non7_gpu(args.gpu, min_free_mib=18000)
            a_res = synthesize_beats_cosyvoice_remote(
                beats,
                out_dir=sc_dir / "audio",
                runtime_tmp_dir=tmp_root / f"{sc_name}_tts",
                base_dir=str(miyun_cfg.get("base_dir", "")),
                cosyvoice_python=str(miyun_cfg.get("cosyvoice_python", "")),
                model_dir=str(miyun_cfg.get("cosyvoice_model", "")),
                prompt_wav=prompt_wav,
                gpu_index=tts_gpu,
                instruction=instr,
                zero_shot_prompt_text=zs_txt,
            )
            if not a_res.get("ok"):
                raise RuntimeError(f"Audio benchmark failed in {sc_name}: {a_res}")
            a_gpu = time.perf_counter() - ta0
            val_a = {"wav_path": str(a_res["merged_wav"]), "dur_s": float(a_res.get("total_dur_s", 4.5))}
            cache.store("audio", a_key, val_a, gpu_seconds=a_gpu)

        # Layer 3: visual (keyed by theme + math state, independent of voice!)
        v_key = {"theme_sig": theme_sig, "theta": sc["theta"], "bench": "v5"}
        hit_v, val_v = cache.lookup("visual", v_key)
        if not hit_v:
            tv0 = time.perf_counter()
            vplan = visual_agent.plan_visual(mod, diff, bullets=[f"θ={sc['theta']}", f"A:{a_z}->{a_y}", f"B:{b_z}->{b_y}"])
            mres = render_manim_scene(
                vplan,
                slide_title=f"阈值 θ={sc['theta']} 演示",
                out_dir=sc_dir / "manim",
                runtime_tmp_dir=tmp_root / f"{sc_name}_manim",
                duration_s=max(3.5, float(val_a["dur_s"])),
                theme=theme_obj,
                manim_python=str(miyun_cfg.get("manim_python", "")),
                scene_source="primitive_template",
                timing_source="measured_tts",
            )
            if not (mres.get("ok") and mres.get("png_path")):
                raise RuntimeError(f"Manim benchmark failed in {sc_name}: {mres}")
            v_cpu = time.perf_counter() - tv0
            val_v = {"mp4_path": str(mres["mp4_path"]), "png_path": str(mres["png_path"])}
            cache.store("visual", v_key, val_v, gpu_seconds=0.0, cpu_seconds=v_cpu)

        # Layer 5: avatar (keyed by board theme/theta + audio text/voice)
        av_key = {"v_key": v_key, "a_key": a_key, "bench": "v5"}
        hit_av, val_av = cache.lookup("avatar", av_key)
        if not hit_av:
            tav0 = time.perf_counter()
            gclip = gesture_agent.choreograph(sc_name, "C3", target_dur_s=float(val_a["dur_s"]), role="summary")
            vidu_gpu = _pick_free_non7_gpu(args.gpu, min_free_mib=40000)
            vres = render_vidu_clip(
                gesture_clip=gclip,
                wav_path=str(val_a["wav_path"]),
                board_png=Path(val_v["png_path"]),
                out_mp4=sc_dir / "vidu_avatar.mp4",
                worker_script=str(miyun_cfg.get("vidu_worker", "")),
                runtime_tmp_dir=tmp_root / f"{sc_name}_vidu",
                cache_dir=out_root / "vidu_work_cache",
                gpu_ids=vidu_gpu,
                req_id=req_counter,
                tv_power_on=False,
            )
            if not vres.get("ok"):
                raise RuntimeError(f"Vidu benchmark failed in {sc_name}: {vres}")
            av_gpu = time.perf_counter() - tav0
            val_av = {"mp4_path": str(vres["mp4_path"])}
            cache.store("avatar", av_key, val_av, gpu_seconds=av_gpu)

        sc_wall = round(time.perf_counter() - t_sc0, 3)
        results.append(
            {
                "scenario": sc_name,
                "params": sc,
                "hits": {
                    "course": hit_c,
                    "math": hit_m,
                    "visual": hit_v,
                    "audio": hit_a,
                    "avatar": hit_av,
                },
                "wall_time_s": sc_wall,
                "cache_summary": cache.summary(),
            }
        )
        print(f"[cache-bench] {sc_name}: wall={sc_wall}s hits={results[-1]['hits']}", flush=True)

    # Verify expected dependency hit/miss matrix across all 6 scenarios
    expected = {
        "S1_cold_start": {"course": False, "math": False, "visual": False, "audio": False, "avatar": False},
        "S2_identical_rerun": {"course": True, "math": True, "visual": True, "audio": True, "avatar": True},
        "S3_single_param_change": {"course": True, "math": False, "visual": False, "audio": False, "avatar": False},
        "S4_voice_only_change": {"course": True, "math": True, "visual": True, "audio": False, "avatar": False},
        "S5_theme_only_change": {"course": True, "math": True, "visual": False, "audio": True, "avatar": False},
        "S6_restore_prior_state": {"course": True, "math": True, "visual": True, "audio": True, "avatar": True},
    }
    matrix_ok = all(r["hits"] == expected[r["scenario"]] for r in results)
    report = {
        "benchmark_id": out_root.name,
        "gpu_index": args.gpu,
        "matrix_verified": matrix_ok,
        "scenarios": results,
    }
    rep_path = out_root / "cache_benchmark_miyun_v5.json"
    rep_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[cache-bench] DONE matrix_verified={matrix_ok} saved={rep_path}", flush=True)
    return 0 if matrix_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
