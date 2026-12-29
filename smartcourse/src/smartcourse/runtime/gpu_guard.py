"""Fail-closed single-GPU admission, non-preemption, and OOM prevention guard.

Enforces three strict invariants before launching any GPU workload (Qwen4, CosyVoice 3, Vidu S3):
1. Fail-closed telemetry: if ``nvidia-smi`` fails, times out, returns corrupt output, or lacks
   the requested GPU index, execution MUST stop explicitly (never silently fall back to a preferred GPU).
2. Non-preemption: a GPU with external compute processes (including host processes outside container
   PID namespace), elevated compute utilization, or unexplained occupied VRAM is rejected even when
   substantial free VRAM (e.g., ~40 GiB) remains.
3. Same-card peak + co-resident + headroom accounting: evaluates actual free VRAM and total card
   capacity against ``workload_peak_mib + co_resident_mib + safety_margin_mib`` on the SAME single
   physical GPU (honoring the project single-machine single-GPU rule).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


class GpuAdmissionError(RuntimeError):
    """Base error raised when GPU admission blocks execution."""

    def __init__(self, message: str, *, decision: "GpuAdmissionDecision | None" = None) -> None:
        super().__init__(message)
        self.decision = decision


class GpuTelemetryUnavailableError(GpuAdmissionError):
    """Raised when nvidia-smi telemetry is unavailable, timed out, or unparseable."""


class GpuPreemptionBlockedError(GpuAdmissionError):
    """Raised when the target GPU is occupied by external compute processes."""


class GpuOomRiskError(GpuAdmissionError):
    """Raised when free VRAM or card capacity cannot safely fit peak + co-resident + headroom."""


@dataclass
class ComputeAppInfo:
    gpu_uuid: str
    pid: int
    process_name: str
    used_mib: int
    is_own_process: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GpuSnapshot:
    index: int
    uuid: str
    util_gpu_pct: int
    util_mem_pct: int
    mem_used_mib: int
    mem_free_mib: int
    mem_total_mib: int
    compute_apps: list[ComputeAppInfo] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["compute_apps"] = [a.to_dict() for a in self.compute_apps]
        return d


@dataclass
class WorkloadVramEstimate:
    workload: str
    clip_dur_s: float
    workload_peak_mib: int
    planned_co_resident_mib: int
    observed_own_resident_mib: int
    safety_margin_mib: int
    required_free_mib: int
    total_card_peak_mib: int
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GpuAdmissionDecision:
    admitted: bool
    selected_gpu: str | None
    requested_gpu: str
    workload: str
    reason_code: str
    message: str
    vram_estimate: dict[str, Any] | None = None
    target_gpu_snapshot: dict[str, Any] | None = None
    all_gpus_checked: list[dict[str, Any]] = field(default_factory=list)
    timestamp_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: Path | str) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return p


# Conservative single-GPU VRAM profiles (MiB) calibrated to Miyun H100 80GB measurements:
# - qwen4_strata (q4_lite + vision + expert cache): ~57.2 GiB observed on Miyun nankai_repair_v14/v15
#   (free VRAM dropped from 81,559 MiB to 24,400 MiB -> 57,159 MiB occupied).
# - cosyvoice3: ~12 GiB peak + 4 GiB margin -> fits alongside Qwen4 on one H100 (57.5 + 12 + 4.1 = 73.6 GiB <= 81.5 GiB).
# - vidu_s3: ~28 GiB base + 1.2 GiB/s frames + 6.1 GiB margin -> cannot safely co-reside with Qwen4 on 80 GiB H100.
WORKLOAD_VRAM_PROFILES: dict[str, dict[str, int]] = {
    "qwen4_strata": {
        "base_peak_mib": 57500,
        "per_sec_mib": 0,
        "safety_margin_mib": 4096,
    },
    "cosyvoice3": {
        "base_peak_mib": 12000,
        "per_sec_mib": 0,
        "safety_margin_mib": 4096,
    },
    "vidu_s3": {
        "base_peak_mib": 28000,
        "per_sec_mib": 1200,
        "safety_margin_mib": 6144,
    },
    "manim_cairo": {
        "base_peak_mib": 0,
        "per_sec_mib": 0,
        "safety_margin_mib": 0,
    },
}


def estimate_workload_vram_mib(
    workload: str,
    *,
    clip_dur_s: float = 16.0,
    co_resident_workloads: list[str] | None = None,
    observed_own_resident_mib: int = 0,
    safety_margin_override_mib: int | None = None,
) -> WorkloadVramEstimate:
    """Compute required free VRAM and total single-card peak VRAM including co-resident models."""
    prof = WORKLOAD_VRAM_PROFILES.get(workload)
    if prof is None:
        raise ValueError(f"Unsupported GPU workload profile: {workload!r}")
    eff_dur = max(0.0, float(clip_dur_s))
    peak_mib = int(round(prof["base_peak_mib"] + prof["per_sec_mib"] * eff_dur))
    margin_mib = int(safety_margin_override_mib) if safety_margin_override_mib is not None else int(prof["safety_margin_mib"])
    co_res_mib = 0
    co_names: list[str] = []
    for cw in co_resident_workloads or []:
        if cw == workload:
            continue
        cprof = WORKLOAD_VRAM_PROFILES.get(cw)
        if cprof is not None:
            co_res_mib += int(cprof["base_peak_mib"])
            co_names.append(cw)
    unloaded_co_res_mib = max(0, co_res_mib - int(observed_own_resident_mib))
    req_free = peak_mib + unloaded_co_res_mib + margin_mib
    tot_peak = max(int(observed_own_resident_mib), co_res_mib) + peak_mib + margin_mib
    note = (
        f"workload={workload}(peak={peak_mib}MiB, dur={eff_dur:.1f}s), "
        f"planned_co_resident={co_names or 'none'}({co_res_mib}MiB, unloaded={unloaded_co_res_mib}MiB), "
        f"observed_own_resident={observed_own_resident_mib}MiB, margin={margin_mib}MiB"
    )
    return WorkloadVramEstimate(
        workload=workload,
        clip_dur_s=round(eff_dur, 2),
        workload_peak_mib=peak_mib,
        planned_co_resident_mib=co_res_mib,
        observed_own_resident_mib=int(observed_own_resident_mib),
        safety_margin_mib=margin_mib,
        required_free_mib=req_free,
        total_card_peak_mib=tot_peak,
        notes=note,
    )


def _parse_int_field(raw: str, field_name: str) -> int:
    s = str(raw or "").strip()
    # Strip optional unit suffixes if nvidia-smi outputs them
    for suf in ("MiB", "%"):
        if s.endswith(suf):
            s = s[: -len(suf)].strip()
    if not s or s.upper() in ("N/A", "[N/A]", "[NOT SUPPORTED]", "[UNKNOWN ERROR]"):
        raise GpuTelemetryUnavailableError(f"Missing or unsupported nvidia-smi field {field_name!r}: {raw!r}")
    try:
        return int(round(float(s)))
    except ValueError as exc:
        raise GpuTelemetryUnavailableError(f"Unparseable nvidia-smi field {field_name!r}: {raw!r}") from exc


def query_gpu_telemetry(
    *,
    timeout_s: float = 8.0,
    allowed_own_pids: set[int] | None = None,
) -> list[GpuSnapshot]:
    """Query live GPU utilization, VRAM, and compute processes via nvidia-smi (fail-closed)."""
    own_pids = set(allowed_own_pids or set())
    own_pids.add(os.getpid())

    try:
        gpu_out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=index,uuid,utilization.gpu,utilization.memory,memory.used,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
        )
    except Exception as exc:
        raise GpuTelemetryUnavailableError(f"nvidia-smi GPU query failed: {exc}") from exc

    gpus: list[GpuSnapshot] = []
    by_uuid: dict[str, GpuSnapshot] = {}
    for ln in gpu_out.splitlines():
        s = ln.strip()
        if not s:
            continue
        parts = [p.strip() for p in s.split(",")]
        if len(parts) != 7:
            raise GpuTelemetryUnavailableError(f"Unexpected nvidia-smi GPU CSV format ({len(parts)} cols): {s!r}")
        idx = _parse_int_field(parts[0], "index")
        uuid = parts[1]
        if not uuid:
            raise GpuTelemetryUnavailableError(f"Empty GPU uuid on index {idx}")
        snap = GpuSnapshot(
            index=idx,
            uuid=uuid,
            util_gpu_pct=_parse_int_field(parts[2], "utilization.gpu"),
            util_mem_pct=_parse_int_field(parts[3], "utilization.memory"),
            mem_used_mib=_parse_int_field(parts[4], "memory.used"),
            mem_free_mib=_parse_int_field(parts[5], "memory.free"),
            mem_total_mib=_parse_int_field(parts[6], "memory.total"),
        )
        gpus.append(snap)
        by_uuid[uuid] = snap

    if not gpus:
        raise GpuTelemetryUnavailableError("nvidia-smi returned zero GPU rows")

    try:
        app_out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-compute-apps=gpu_uuid,pid,process_name,used_memory",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
        )
    except Exception as exc:
        raise GpuTelemetryUnavailableError(f"nvidia-smi compute-apps query failed: {exc}") from exc

    for ln in app_out.splitlines():
        s = ln.strip()
        if not s:
            continue
        parts = [p.strip() for p in s.split(",")]
        if len(parts) < 4:
            raise GpuTelemetryUnavailableError(f"Unexpected nvidia-smi compute-apps CSV format: {s!r}")
        guuid = parts[0]
        pid = _parse_int_field(parts[1], "pid")
        used_mib = _parse_int_field(parts[-1], "used_memory")
        pname = ",".join(parts[2:-1]).strip()
        is_own = pid in own_pids
        app = ComputeAppInfo(
            gpu_uuid=guuid,
            pid=pid,
            process_name=pname,
            used_mib=used_mib,
            is_own_process=is_own,
        )
        if guuid in by_uuid:
            by_uuid[guuid].compute_apps.append(app)

    gpus.sort(key=lambda g: g.index)
    return gpus


def compute_safe_vidu_chunk_s(
    gpu_snap: GpuSnapshot,
    *,
    co_resident_workloads: list[str] | None = None,
    max_cap_s: float = 18.0,
    min_viable_s: float = 4.0,
) -> float:
    """Derive maximum safe single-pass Vidu S3 chunk duration from actual same-card free VRAM."""
    prof = WORKLOAD_VRAM_PROFILES["vidu_s3"]
    co_mib = sum(
        int(WORKLOAD_VRAM_PROFILES[cw]["base_peak_mib"])
        for cw in (co_resident_workloads or [])
        if cw in WORKLOAD_VRAM_PROFILES and cw != "vidu_s3"
    )
    avail_for_frames = int(gpu_snap.mem_free_mib) - int(prof["base_peak_mib"]) - int(prof["safety_margin_mib"]) - co_mib
    if avail_for_frames < int(prof["per_sec_mib"] * min_viable_s):
        return 0.0
    max_s = avail_for_frames / float(max(1, prof["per_sec_mib"]))
    return round(max(min_viable_s, min(float(max_cap_s), max_s)), 1)


def evaluate_single_gpu(
    snap: GpuSnapshot,
    *,
    workload: str,
    clip_dur_s: float = 16.0,
    co_resident_workloads: list[str] | None = None,
    max_idle_util_pct: int = 10,
    max_idle_used_mib: int = 1500,
    safety_margin_override_mib: int | None = None,
    allow_shared_gpu: bool = False,
    observed_external_delta_mib: int = 0,
    min_shared_fluctuation_buffer_mib: int = 4096,
) -> tuple[bool, str, str, WorkloadVramEstimate]:
    """Evaluate whether a single physical GPU can safely host ``workload`` without preemption or OOM.

    When ``allow_shared_gpu=False`` (default), any external compute process or active utilization blocks admission.
    When ``allow_shared_gpu=True``, shared VRAM coexistence is permitted ONLY when live telemetry confirms
    ``mem_free_mib >= workload_peak + unloaded_co_resident + safety_margin + shared_fluctuation_buffer``,
    leaving an untouched safety buffer for co-located host workloads and preventing OOM.
    """
    external_apps = [a for a in snap.compute_apps if not a.is_own_process]
    own_apps = [a for a in snap.compute_apps if a.is_own_process]
    own_res_mib = sum(int(a.used_mib) for a in own_apps)
    ext_res_mib = sum(int(a.used_mib) for a in external_apps)

    eff_margin = safety_margin_override_mib
    shared_fluct_buf = 0
    if allow_shared_gpu and (external_apps or (not own_apps and snap.mem_used_mib > max_idle_used_mib)):
        shared_fluct_buf = max(int(min_shared_fluctuation_buffer_mib), 2 * max(0, int(observed_external_delta_mib)))
        base_m = (
            int(safety_margin_override_mib)
            if safety_margin_override_mib is not None
            else int(WORKLOAD_VRAM_PROFILES.get(workload, {}).get("safety_margin_mib", 4096))
        )
        eff_margin = base_m + shared_fluct_buf

    est = estimate_workload_vram_mib(
        workload,
        clip_dur_s=clip_dur_s,
        co_resident_workloads=co_resident_workloads,
        observed_own_resident_mib=own_res_mib,
        safety_margin_override_mib=eff_margin,
    )

    if workload == "manim_cairo":
        return True, "cpu_workload_no_gpu_required", "CPU Manim workload requires zero GPU VRAM.", est

    if not allow_shared_gpu:
        if external_apps:
            ext_desc = ", ".join(f"pid={a.pid}({a.process_name},{a.used_mib}MiB)" for a in external_apps)
            return (
                False,
                "external_compute_process_present",
                (
                    f"GPU {snap.index} blocked (non-preemption): external compute app(s) active [{ext_desc}], "
                    f"util={snap.util_gpu_pct}%, used={snap.mem_used_mib}/{snap.mem_total_mib}MiB, free={snap.mem_free_mib}MiB."
                ),
                est,
            )

        if not own_apps and snap.util_gpu_pct > max_idle_util_pct:
            return (
                False,
                "external_gpu_compute_busy",
                (
                    f"GPU {snap.index} blocked (non-preemption): compute utilization {snap.util_gpu_pct}% "
                    f"exceeds idle limit {max_idle_util_pct}% with no owned process registered."
                ),
                est,
            )

        if not own_apps and snap.mem_used_mib > max_idle_used_mib:
            return (
                False,
                "unexplained_vram_occupied",
                (
                    f"GPU {snap.index} blocked (non-preemption): {snap.mem_used_mib}MiB VRAM occupied "
                    f"(>{max_idle_used_mib}MiB idle limit) by untracked host process."
                ),
                est,
            )

    if snap.mem_free_mib < est.required_free_mib:
        shortfall = est.required_free_mib - snap.mem_free_mib
        return (
            False,
            "insufficient_free_vram_for_peak_and_margin",
            (
                f"GPU {snap.index} blocked (OOM risk): free={snap.mem_free_mib}MiB < required={est.required_free_mib}MiB "
                f"(shortfall={shortfall}MiB, shared={allow_shared_gpu}, ext_used={ext_res_mib}MiB, ext_delta={observed_external_delta_mib}MiB; {est.notes})."
            ),
            est,
        )

    total_with_ext = est.total_card_peak_mib + (ext_res_mib if allow_shared_gpu else 0)
    if total_with_ext > snap.mem_total_mib:
        overflow = total_with_ext - snap.mem_total_mib
        return (
            False,
            "exceeds_total_gpu_capacity_with_coresident",
            (
                f"GPU {snap.index} blocked (OOM risk): total_peak_with_resident={total_with_ext}MiB "
                f"> total={snap.mem_total_mib}MiB (overflow={overflow}MiB, shared={allow_shared_gpu}; {est.notes})."
            ),
            est,
        )

    headroom = snap.mem_free_mib - est.required_free_mib
    mode_tag = "shared_oom_safe" if (allow_shared_gpu and external_apps) else "admitted"
    return (
        True,
        mode_tag,
        (
            f"GPU {snap.index} admitted ({mode_tag}) for {workload}: free={snap.mem_free_mib}MiB >= required={est.required_free_mib}MiB "
            f"(extra_headroom={headroom}MiB, shared_fluct_buf={shared_fluct_buf}MiB, own_apps={len(own_apps)}, ext_apps={len(external_apps)}, util={snap.util_gpu_pct}%)."
        ),
        est,
    )


def admit_single_gpu_workload(
    *,
    requested_gpu: str,
    workload: str,
    clip_dur_s: float = 16.0,
    co_resident_workloads: list[str] | None = None,
    allowed_own_pids: set[int] | None = None,
    allow_gpu_switch: bool = False,
    allow_shared_gpu: bool = False,
    vram_stability_samples: int = 2,
    vram_sample_interval_s: float = 1.0,
    min_shared_fluctuation_buffer_mib: int = 4096,
    telemetry_provider: Callable[[], list[GpuSnapshot]] | None = None,
    save_report_path: Path | str | None = None,
    safety_margin_override_mib: int | None = None,
) -> GpuAdmissionDecision:
    """Fail-closed single-GPU admission gate. Raises ``GpuAdmissionError`` if blocked.

    By default ``allow_gpu_switch=False`` and ``allow_shared_gpu=False`` so all stages stay strictly
    on ONE idle physical GPU. When ``allow_shared_gpu=True`` is explicitly enabled, multi-sample VRAM
    stability is measured and admission succeeds ONLY if free VRAM comfortably exceeds
    ``workload_peak + unloaded_co_resident + safety_margin + shared_fluctuation_buffer``.
    """
    req_idx_str = str(requested_gpu).split(",")[0].strip()
    if not req_idx_str.isdigit():
        dec = GpuAdmissionDecision(
            admitted=False,
            selected_gpu=None,
            requested_gpu=str(requested_gpu),
            workload=workload,
            reason_code="invalid_gpu_index",
            message=f"Invalid requested GPU index: {requested_gpu!r}",
        )
        if save_report_path:
            dec.save(save_report_path)
        raise GpuTelemetryUnavailableError(dec.message, decision=dec)
    req_idx = int(req_idx_str)

    def _fetch_snaps() -> list[GpuSnapshot]:
        return (
            telemetry_provider()
            if telemetry_provider is not None
            else query_gpu_telemetry(allowed_own_pids=allowed_own_pids)
        )

    try:
        n_samp = max(1, int(vram_stability_samples)) if (allow_shared_gpu and telemetry_provider is None) else 1
        snap_rounds: list[list[GpuSnapshot]] = []
        for s_i in range(n_samp):
            snap_rounds.append(_fetch_snaps())
            if s_i + 1 < n_samp and vram_sample_interval_s > 0:
                time.sleep(float(vram_sample_interval_s))
        snaps = snap_rounds[-1]
    except GpuTelemetryUnavailableError as exc:
        dec = GpuAdmissionDecision(
            admitted=False,
            selected_gpu=None,
            requested_gpu=req_idx_str,
            workload=workload,
            reason_code="telemetry_unavailable",
            message=f"GPU admission blocked (fail-closed): {exc}",
        )
        if save_report_path:
            dec.save(save_report_path)
        raise GpuTelemetryUnavailableError(dec.message, decision=dec) from exc
    except Exception as exc:
        dec = GpuAdmissionDecision(
            admitted=False,
            selected_gpu=None,
            requested_gpu=req_idx_str,
            workload=workload,
            reason_code="telemetry_exception",
            message=f"GPU admission blocked due to telemetry exception: {exc}",
        )
        if save_report_path:
            dec.save(save_report_path)
        raise GpuTelemetryUnavailableError(dec.message, decision=dec) from exc

    if not snaps:
        dec = GpuAdmissionDecision(
            admitted=False,
            selected_gpu=None,
            requested_gpu=req_idx_str,
            workload=workload,
            reason_code="telemetry_empty",
            message="GPU admission blocked: telemetry returned no GPUs.",
        )
        if save_report_path:
            dec.save(save_report_path)
        raise GpuTelemetryUnavailableError(dec.message, decision=dec)

    by_idx = {s.index: s for s in snaps}
    if req_idx not in by_idx:
        dec = GpuAdmissionDecision(
            admitted=False,
            selected_gpu=None,
            requested_gpu=req_idx_str,
            workload=workload,
            reason_code="requested_gpu_not_found",
            message=f"GPU admission blocked: requested GPU {req_idx} not in telemetry indices {sorted(by_idx)}.",
            all_gpus_checked=[s.to_dict() for s in snaps],
        )
        if save_report_path:
            dec.save(save_report_path)
        raise GpuTelemetryUnavailableError(dec.message, decision=dec)

    def _stabilized_snap(idx: int) -> tuple[GpuSnapshot, int]:
        samples_i = [s for rnd in snap_rounds for s in rnd if s.index == idx]
        latest = samples_i[-1]
        if len(samples_i) <= 1:
            return latest, 0
        min_free = min(s.mem_free_mib for s in samples_i)
        max_used = max(s.mem_used_mib for s in samples_i)
        min_used = min(s.mem_used_mib for s in samples_i)
        delta_mib = max(0, max_used - min_used)
        cons = GpuSnapshot(
            index=latest.index,
            uuid=latest.uuid,
            util_gpu_pct=max(s.util_gpu_pct for s in samples_i),
            util_mem_pct=max(s.util_mem_pct for s in samples_i),
            mem_used_mib=max_used,
            mem_free_mib=min_free,
            mem_total_mib=latest.mem_total_mib,
            compute_apps=latest.compute_apps,
        )
        return cons, delta_mib

    target_snap, target_delta = _stabilized_snap(req_idx)
    ok, code, msg, est = evaluate_single_gpu(
        target_snap,
        workload=workload,
        clip_dur_s=clip_dur_s,
        co_resident_workloads=co_resident_workloads,
        safety_margin_override_mib=safety_margin_override_mib,
        allow_shared_gpu=allow_shared_gpu,
        observed_external_delta_mib=target_delta,
        min_shared_fluctuation_buffer_mib=min_shared_fluctuation_buffer_mib,
    )
    if ok:
        dec = GpuAdmissionDecision(
            admitted=True,
            selected_gpu=str(req_idx),
            requested_gpu=req_idx_str,
            workload=workload,
            reason_code=code,
            message=msg,
            vram_estimate=est.to_dict(),
            target_gpu_snapshot=target_snap.to_dict(),
            all_gpus_checked=[target_snap.to_dict()],
        )
        if save_report_path:
            dec.save(save_report_path)
        return dec

    checked_summaries: list[dict[str, Any]] = [
        {**target_snap.to_dict(), "admitted": False, "reason_code": code, "message": msg}
    ]
    if allow_gpu_switch:
        candidates = sorted((s for s in snaps if s.index != req_idx), key=lambda s: s.mem_free_mib, reverse=True)
        for cand in candidates:
            c_snap, c_delta = _stabilized_snap(cand.index)
            c_ok, c_code, c_msg, c_est = evaluate_single_gpu(
                c_snap,
                workload=workload,
                clip_dur_s=clip_dur_s,
                co_resident_workloads=co_resident_workloads,
                safety_margin_override_mib=safety_margin_override_mib,
                allow_shared_gpu=allow_shared_gpu,
                observed_external_delta_mib=c_delta,
                min_shared_fluctuation_buffer_mib=min_shared_fluctuation_buffer_mib,
            )
            checked_summaries.append(
                {**c_snap.to_dict(), "admitted": c_ok, "reason_code": c_code, "message": c_msg}
            )
            if c_ok:
                dec = GpuAdmissionDecision(
                    admitted=True,
                    selected_gpu=str(c_snap.index),
                    requested_gpu=req_idx_str,
                    workload=workload,
                    reason_code=("admitted_alternate_shared_gpu" if allow_shared_gpu else "admitted_alternate_idle_gpu"),
                    message=f"Requested GPU {req_idx} blocked ({code}); admitted GPU {c_snap.index}: {c_msg}",
                    vram_estimate=c_est.to_dict(),
                    target_gpu_snapshot=c_snap.to_dict(),
                    all_gpus_checked=checked_summaries,
                )
                if save_report_path:
                    dec.save(save_report_path)
                return dec

    dec = GpuAdmissionDecision(
        admitted=False,
        selected_gpu=None,
        requested_gpu=req_idx_str,
        workload=workload,
        reason_code=code,
        message=msg,
        vram_estimate=est.to_dict(),
        target_gpu_snapshot=target_snap.to_dict(),
        all_gpus_checked=checked_summaries,
    )
    if save_report_path:
        dec.save(save_report_path)
    if code in ("external_compute_process_present", "external_gpu_compute_busy", "unexplained_vram_occupied"):
        raise GpuPreemptionBlockedError(msg, decision=dec)
    raise GpuOomRiskError(msg, decision=dec)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed single-GPU admission and OOM guard")
    parser.add_argument("--gpu", default="0", help="Target physical GPU index")
    parser.add_argument("--workload", choices=sorted(WORKLOAD_VRAM_PROFILES.keys()), default="vidu_s3")
    parser.add_argument("--clip-dur-s", type=float, default=16.0)
    parser.add_argument("--co-resident", action="append", default=[], help="Co-resident workload on same GPU")
    parser.add_argument("--allow-gpu-switch", action="store_true")
    parser.add_argument("--allow-shared-gpu", action="store_true", help="Permit safe shared-VRAM coexistence with stability buffer")
    parser.add_argument("--save-report", default="")
    args = parser.parse_args(argv)
    try:
        dec = admit_single_gpu_workload(
            requested_gpu=args.gpu,
            workload=args.workload,
            clip_dur_s=args.clip_dur_s,
            co_resident_workloads=list(args.co_resident or []),
            allow_gpu_switch=bool(args.allow_gpu_switch),
            allow_shared_gpu=bool(args.allow_shared_gpu),
            save_report_path=(args.save_report or None),
        )
        print(json.dumps(dec.to_dict(), ensure_ascii=False, indent=2))
        return 0
    except GpuAdmissionError as exc:
        payload = exc.decision.to_dict() if exc.decision else {"admitted": False, "message": str(exc)}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
