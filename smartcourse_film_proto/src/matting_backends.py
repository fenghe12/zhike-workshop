#!/usr/bin/env python3
"""Interchangeable video matting backends for SmartCourse digital-human teacher clips.

All three backends share the exact same interface (`BaseVideoMattingBackend.matte_frames`)
and output clean `(foreground_rgb_u8_frames, alpha_u8_frames)` pairs that plug seamlessly
into `remote_vidu_worker.py` and `teacher_compositor.py`:

- ``rvm``               : Robust Video Matting ResNet50 (downsample_ratio=0.4 -> 576x1008; fastest, ~15s / 12s clip)
- ``birefnet``          : BiRefNet-matting (1024x1024 -> native 768x1344 + rim decontamination; ~81s / 12s clip)
- ``birefnet_vitmatte`` : BiRefNet-matting auto-trimap + ViTMatte-Small (native 768x1344 + rim decontamination; highest quality, ~156s / 12s clip)
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from PIL import Image

FH_ROOT = Path("/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh")
HIT_ROOT = Path("/root/fh2/smartcourse")

_RVM_CANDIDATES = [
    HIT_ROOT / "v2-runtime/m4-avatar/models/matting/rvm_resnet50_fp32.torchscript",
    FH_ROOT / "smartcourse_qwen4_live_20261227/assets_bundle/assets/m4-avatar/models/matting/rvm_resnet50_fp32.torchscript",
]
_HF_CACHE_CANDIDATES = [
    HIT_ROOT / "film_qa_v2/hf_cache",
    FH_ROOT / "smartcourse_film_proto_20261228/matte_ab_proto_20261230/hf_cache",
]

DEFAULT_RVM_MODEL = next((p for p in _RVM_CANDIDATES if p.is_file()), _RVM_CANDIDATES[0])
DEFAULT_HF_CACHE = next((p for p in _HF_CACHE_CANDIDATES if p.is_dir()), _HF_CACHE_CANDIDATES[0])

_LOCAL_BIREFNET_DIR = HIT_ROOT / "film_qa_v2/models/BiRefNet-matting"
_LOCAL_VITMATTE_DIR = HIT_ROOT / "film_qa_v2/models/vitmatte-small-composition-1k"
DEFAULT_BIREFNET_REPO = str(_LOCAL_BIREFNET_DIR) if (_LOCAL_BIREFNET_DIR / "model.safetensors").is_file() else "ZhengPeng7/BiRefNet-matting"
DEFAULT_VITMATTE_REPO = str(_LOCAL_VITMATTE_DIR) if (_LOCAL_VITMATTE_DIR / "model.safetensors").is_file() else "hustvl/vitmatte-small-composition-1k"

VALID_BACKENDS = ("rvm", "birefnet", "birefnet_vitmatte")


def ensure_persistent_hf_cache(cache_dir: Path | None = None) -> Path:
    """Point HuggingFace caches strictly to persistent shared volume storage (never /tmp)."""
    cdir = Path(cache_dir) if cache_dir is not None else Path(os.environ.get("HF_HOME", str(DEFAULT_HF_CACHE)))
    cdir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(cdir))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(cdir / "hub"))
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    return cdir


def decontaminate_fg_rim(rgb_u8: np.ndarray, alpha_f: np.ndarray, edge_px: float = 2.0, iters: int = 7) -> np.ndarray:
    """Extend clean interior foreground RGB outward over semi-transparent rims to eliminate light-gray halos."""
    rgb_f = rgb_u8.astype(np.float32)
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    solid = (alpha_f >= 0.94).astype(np.uint8)
    core = cv2.erode(solid, k3, iterations=1).astype(np.float32)
    cur_rgb = rgb_f * core[:, :, None]
    cur_w = core.copy()
    for _ in range(iters):
        sr = cv2.GaussianBlur(cur_rgb, (5, 5), 1.2, borderType=cv2.BORDER_REPLICATE)
        sw = cv2.GaussianBlur(cur_w, (5, 5), 1.2, borderType=cv2.BORDER_REPLICATE)
        valid = (cur_w < 0.5) & (sw > 1e-4)
        if valid.any():
            cur_rgb[valid] = sr[valid] / sw[valid, None]
            cur_w[valid] = 1.0
    cur_rgb = np.where(cur_w[:, :, None] > 0.5, cur_rgb, rgb_f)
    dist_in = cv2.distanceTransform(solid, cv2.DIST_L2, 5)
    keep = np.clip((dist_in - edge_px) / 1.5, 0.0, 1.0)[:, :, None]
    clean = rgb_f * keep + cur_rgb * (1.0 - keep)
    return np.clip(clean + 0.5, 0, 255).astype(np.uint8)


class BaseVideoMattingBackend(ABC):
    """Uniform interface shared by all interchangeable matting backends."""

    name: str = "base"

    def __init__(self, device: torch.device):
        self.device = device

    @abstractmethod
    def matte_frames(self, frames_rgb: list[np.ndarray]) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """Run video matting on RGB uint8 frames and return (fgr_rgb_u8_list, alpha_u8_list)."""

    def offload_to_cpu(self) -> None:
        """Free GPU VRAM temporarily (e.g., before spawning a Vidu S3 generation subprocess)."""
        torch.cuda.empty_cache()

    def move_to_device(self) -> None:
        """Restore weights to target CUDA device."""


class RvmMattingBackend(BaseVideoMattingBackend):
    """Fast recurrent RVM ResNet50 matting (default 0.4x -> 576x1008; matches legacy baseline)."""

    name = "rvm"

    def __init__(
        self,
        device: torch.device,
        model_path: Path | str = DEFAULT_RVM_MODEL,
        downsample_ratio: float = 0.4,
        output_size: tuple[int, int] | None = (576, 1008),
        **_ignored: Any,
    ):
        super().__init__(device)
        self.model_path = Path(model_path)
        self.downsample_ratio = float(downsample_ratio)
        self.output_size = output_size
        self.model: Any = None

    def _ensure_loaded(self) -> None:
        if self.model is None:
            self.model = torch.jit.load(str(self.model_path), map_location=self.device).eval()
        else:
            self.model.to(self.device).eval()

    def offload_to_cpu(self) -> None:
        if self.model is not None:
            self.model.to("cpu")
        torch.cuda.empty_cache()

    def move_to_device(self) -> None:
        self._ensure_loaded()

    def matte_frames(self, frames_rgb: list[np.ndarray]) -> tuple[list[np.ndarray], list[np.ndarray]]:
        self._ensure_loaded()
        rec = [None, None, None, None]
        fgr_out: list[np.ndarray] = []
        pha_out: list[np.ndarray] = []
        with torch.inference_mode():
            for fr in frames_rgb:
                ten = torch.from_numpy(fr).to(device=self.device, dtype=torch.float32).permute(2, 0, 1).unsqueeze(0) / 255.0
                fgr, pha, *rec = self.model(ten, *rec, downsample_ratio=self.downsample_ratio)
                alpha = np.clip((pha[0, 0].clamp(0.0, 1.0).cpu().numpy() - 0.08) / 0.86, 0.0, 1.0)
                fg = (fgr[0].permute(1, 2, 0).clamp(0.0, 1.0).cpu().numpy() * 255.0 + 0.5).astype(np.uint8)
                al_u8 = (alpha * 255.0 + 0.5).astype(np.uint8)
                if self.output_size is not None and (fg.shape[1], fg.shape[0]) != self.output_size:
                    ow, oh = self.output_size
                    fg = cv2.resize(fg, (ow, oh), interpolation=cv2.INTER_AREA)
                    al_u8 = cv2.resize(al_u8, (ow, oh), interpolation=cv2.INTER_AREA)
                fgr_out.append(fg)
                pha_out.append(al_u8)
        return fgr_out, pha_out


class BiRefNetMattingBackend(BaseVideoMattingBackend):
    """High-resolution BiRefNet-matting (1024x1024 bf16 -> native 768x1344 + rim decontamination)."""

    name = "birefnet"

    def __init__(
        self,
        device: torch.device,
        repo_id: str = DEFAULT_BIREFNET_REPO,
        cache_dir: Path | None = None,
        batch_size: int = 8,
        output_size: tuple[int, int] | None = None,
        local_files_only: bool = False,
    ):
        super().__init__(device)
        self.repo_id = repo_id
        self.cache_dir = ensure_persistent_hf_cache(cache_dir)
        self.batch_size = max(1, int(batch_size))
        self.output_size = output_size
        self.local_files_only = local_files_only
        self.model: Any = None

    def _ensure_loaded(self) -> None:
        if self.model is None:
            from transformers import AutoModelForImageSegmentation

            self.model = AutoModelForImageSegmentation.from_pretrained(
                self.repo_id,
                trust_remote_code=True,
                local_files_only=self.local_files_only,
            ).to(self.device).eval()
        else:
            self.model.to(self.device).eval()

    def offload_to_cpu(self) -> None:
        if self.model is not None:
            self.model.to("cpu")
        torch.cuda.empty_cache()

    def move_to_device(self) -> None:
        self._ensure_loaded()

    def predict_alphas(self, frames_rgb: list[np.ndarray]) -> list[np.ndarray]:
        self._ensure_loaded()
        h, w = frames_rgb[0].shape[:2]
        mean = torch.tensor([0.485, 0.456, 0.406], device=self.device).view(1, 3, 1, 1)
        std = torch.tensor([0.229, 0.224, 0.225], device=self.device).view(1, 3, 1, 1)
        alphas: list[np.ndarray] = []
        with torch.inference_mode(), torch.amp.autocast("cuda", dtype=torch.bfloat16):
            for i in range(0, len(frames_rgb), self.batch_size):
                batch_np = [cv2.resize(f, (1024, 1024), interpolation=cv2.INTER_LINEAR) for f in frames_rgb[i : i + self.batch_size]]
                x = torch.from_numpy(np.stack(batch_np)).to(self.device, non_blocking=True).permute(0, 3, 1, 2).float() / 255.0
                x = (x - mean) / std
                preds = self.model(x)[-1].sigmoid().float().cpu().numpy()
                for p in preds:
                    al = cv2.resize(p[0], (w, h), interpolation=cv2.INTER_LINEAR)
                    alphas.append(np.clip(al, 0.0, 1.0))
        return alphas

    def matte_frames(self, frames_rgb: list[np.ndarray]) -> tuple[list[np.ndarray], list[np.ndarray]]:
        alphas = self.predict_alphas(frames_rgb)
        fgr_out: list[np.ndarray] = []
        pha_out: list[np.ndarray] = []
        for fr, al in zip(frames_rgb, alphas):
            fg = decontaminate_fg_rim(fr, al, edge_px=2.0, iters=7)
            al_u8 = np.clip(al * 255.0 + 0.5, 0, 255).astype(np.uint8)
            if self.output_size is not None and (fg.shape[1], fg.shape[0]) != self.output_size:
                ow, oh = self.output_size
                fg = cv2.resize(fg, (ow, oh), interpolation=cv2.INTER_AREA)
                al_u8 = cv2.resize(al_u8, (ow, oh), interpolation=cv2.INTER_AREA)
            fgr_out.append(fg)
            pha_out.append(al_u8)
        return fgr_out, pha_out


class BiRefNetViTMatteBackend(BaseVideoMattingBackend):
    """Best-quality two-stage matting: BiRefNet-matting auto-trimap -> ViTMatte-Small at native 768x1344."""

    name = "birefnet_vitmatte"

    def __init__(
        self,
        device: torch.device,
        biref_repo_id: str = DEFAULT_BIREFNET_REPO,
        vitmatte_repo_id: str = DEFAULT_VITMATTE_REPO,
        cache_dir: Path | None = None,
        batch_size: int = 8,
        fg_erode: int = 11,
        bg_erode: int = 15,
        output_size: tuple[int, int] | None = None,
        local_files_only: bool = False,
    ):
        super().__init__(device)
        self.cache_dir = ensure_persistent_hf_cache(cache_dir)
        self.biref = BiRefNetMattingBackend(
            device=device,
            repo_id=biref_repo_id,
            cache_dir=self.cache_dir,
            batch_size=batch_size,
            local_files_only=local_files_only,
        )
        self.vitmatte_repo_id = vitmatte_repo_id
        self.fg_erode = int(fg_erode)
        self.bg_erode = int(bg_erode)
        self.output_size = output_size
        self.local_files_only = local_files_only
        self.vm_proc: Any = None
        self.vm_model: Any = None

    def _ensure_loaded(self) -> None:
        self.biref._ensure_loaded()
        if self.vm_model is None:
            from transformers import VitMatteForImageMatting, VitMatteImageProcessor

            self.vm_proc = VitMatteImageProcessor.from_pretrained(
                self.vitmatte_repo_id, local_files_only=self.local_files_only
            )
            self.vm_model = VitMatteForImageMatting.from_pretrained(
                self.vitmatte_repo_id, local_files_only=self.local_files_only
            ).to(self.device).eval()
        else:
            self.vm_model.to(self.device).eval()

    def offload_to_cpu(self) -> None:
        self.biref.offload_to_cpu()
        if self.vm_model is not None:
            self.vm_model.to("cpu")
        torch.cuda.empty_cache()

    def move_to_device(self) -> None:
        self._ensure_loaded()

    def matte_frames(self, frames_rgb: list[np.ndarray]) -> tuple[list[np.ndarray], list[np.ndarray]]:
        self._ensure_loaded()
        coarse_alphas = self.biref.predict_alphas(frames_rgb)
        h, w = frames_rgb[0].shape[:2]
        k_fg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (self.fg_erode, self.fg_erode))
        k_bg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (self.bg_erode, self.bg_erode))

        fgr_out: list[np.ndarray] = []
        pha_out: list[np.ndarray] = []
        with torch.inference_mode(), torch.amp.autocast("cuda", dtype=torch.bfloat16):
            for fr, ca in zip(frames_rgb, coarse_alphas):
                sure_fg = cv2.erode((ca > 0.92).astype(np.uint8), k_fg)
                sure_bg = cv2.erode((ca < 0.08).astype(np.uint8), k_bg)
                trimap = np.full((h, w), 128, dtype=np.uint8)
                trimap[sure_fg > 0] = 255
                trimap[sure_bg > 0] = 0

                inp = self.vm_proc(images=Image.fromarray(fr), trimaps=Image.fromarray(trimap), return_tensors="pt")
                inp = {k: v.to(self.device) for k, v in inp.items()}
                al = self.vm_model(**inp).alphas[0, 0, :h, :w].float().clamp(0.0, 1.0).cpu().numpy()

                fg = decontaminate_fg_rim(fr, al, edge_px=2.0, iters=7)
                al_u8 = np.clip(al * 255.0 + 0.5, 0, 255).astype(np.uint8)
                if self.output_size is not None and (fg.shape[1], fg.shape[0]) != self.output_size:
                    ow, oh = self.output_size
                    fg = cv2.resize(fg, (ow, oh), interpolation=cv2.INTER_AREA)
                    al_u8 = cv2.resize(al_u8, (ow, oh), interpolation=cv2.INTER_AREA)
                fgr_out.append(fg)
                pha_out.append(al_u8)
        return fgr_out, pha_out


MATTING_BACKENDS: dict[str, type[BaseVideoMattingBackend]] = {
    "rvm": RvmMattingBackend,
    "birefnet": BiRefNetMattingBackend,
    "birefnet_vitmatte": BiRefNetViTMatteBackend,
}


def create_matting_backend(name: str, device: torch.device, **kwargs: Any) -> BaseVideoMattingBackend:
    """Instantiate any registered matting backend by name ('rvm' | 'birefnet' | 'birefnet_vitmatte')."""
    key = name.strip().lower()
    if key not in MATTING_BACKENDS:
        raise ValueError(f"Unknown matte backend {name!r}; expected one of {VALID_BACKENDS}")
    return MATTING_BACKENDS[key](device=device, **kwargs)
