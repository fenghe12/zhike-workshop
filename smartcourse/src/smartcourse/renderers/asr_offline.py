"""Offline ASR wrapper supporting real SenseVoice-Small-INT8 ONNX and faster-whisper."""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_SENSEVOICE_DIR = Path(
    os.environ.get(
        "SMARTCOURSE_SENSEVOICE_DIR",
        "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/"
        "smartcourse-digital-human-20261221/models/locraftapp/vidu-s3-avatar-mini-int4/asr/sensevoice-small-int8",
    )
)

DEFAULT_LEXICON = [
    (r"MP模型|M P 模型|m-p模型|恩皮模型", "M-P模型"),
    (r"玉值|预值|阈指|语值|域值|于值|法律值", "阈值"),
    (r"C塔|西塔|theta", "θ"),
    (r"全重|权中|泉重", "权重"),
    (r"加全和|佳权和", "加权和"),
    (r"激火函数|机活函数", "激活函数"),
    (r"B阻|b阻|逼组|B租", "B组"),
    (r"A阻|a阻", "A组"),
    (r"鸡活|集活", "激活"),
    (r"w\s*二|W\s*2", "w2"),
    (r"w\s*一|W\s*1", "w1"),
    (r"顺时速度", "瞬时速度"),
    (r"顺时速率", "瞬时速率"),
]

_SENSEVOICE_CACHE: dict[str, Any] = {}


def normalize_domain_lexicon(text: str, extra_rules: list[tuple[str, str]] | None = None) -> str:
    out = str(text or "").strip()
    for pat, repl in list(DEFAULT_LEXICON) + list(extra_rules or []):
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    return out


_CER_ZH_DIG = {"零": "0", "〇": "0", "一": "1", "二": "2", "两": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}


def _canon_for_cer(text: str) -> str:
    """Symmetrically normalize spoken Chinese decimals (零点六 -> 0.6) & punctuation so CER measures real speech errors, not ITN format diffs."""
    s = str(text or "").lower()
    s = re.sub(
        r"(负)?([零〇一二两三四五六七八九]+)点([零〇一二三四五六七八九]+)",
        lambda m: ("-" if m.group(1) else "")
        + "".join(_CER_ZH_DIG.get(c, c) for c in m.group(2))
        + "."
        + "".join(_CER_ZH_DIG.get(c, c) for c in m.group(3)),
        s,
    )
    s = s.replace("等于", "=").replace("逗号", "")
    return re.sub(r"[\s，。？！、：；,.?!:;“”\"'（）()\[\]\-—]", "", s)


def char_error_rate(reference: str, hypothesis: str) -> float:
    a, b = _canon_for_cer(reference), _canon_for_cer(hypothesis)
    if not a:
        return 0.0
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        dp[i][0] = i
    for j in range(len(b) + 1):
        dp[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return round(dp[len(a)][len(b)] / float(len(a)), 4)


def _mel_filterbank(sr: int = 16000, n_fft: int = 512, n_mels: int = 80, f_min: float = 20.0, f_max: float = 8000.0) -> np.ndarray:
    h2m = lambda f: 1127.0 * np.log(1.0 + f / 700.0)
    m2h = lambda m: 700.0 * (np.exp(m / 1127.0) - 1.0)
    bins = np.floor((n_fft + 1) * m2h(np.linspace(h2m(f_min), h2m(f_max), n_mels + 2)) / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        fl, fc, fr = bins[m - 1], bins[m], bins[m + 1]
        if fc > fl:
            fb[m - 1, fl:fc] = (np.arange(fl, fc) - fl) / float(fc - fl)
        if fr > fc:
            fb[m - 1, fc:fr] = (fr - np.arange(fc, fr)) / float(fr - fc)
    return fb


class SenseVoiceONNX:
    """Real CPU SenseVoice-Small-INT8 recognizer using Kaldi 80-mel fbank + LFR + ONNXRuntime."""

    def __init__(self, model_dir: Path | str = DEFAULT_SENSEVOICE_DIR) -> None:
        import onnxruntime as ort  # type: ignore[import-untyped]

        mdir = Path(model_dir)
        onnx_path = mdir / "model.int8.onnx"
        tokens_path = mdir / "tokens.txt"
        self.sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
        meta = self.sess.get_modelmeta().custom_metadata_map
        self.lfr_m = int(meta.get("lfr_window_size", 7))
        self.lfr_n = int(meta.get("lfr_window_shift", 6))
        self.neg_mean = np.array([float(v) for v in meta["neg_mean"].split(",")], dtype=np.float32)
        self.inv_std = np.array([float(v) for v in meta["inv_stddev"].split(",")], dtype=np.float32)
        self.lang_zh = int(meta.get("lang_zh", 3))
        self.lang_auto = int(meta.get("lang_auto", 0))
        self.with_itn = int(meta.get("with_itn", 14))
        self.tokens: dict[int, str] = {}
        for line in tokens_path.read_text(encoding="utf-8").splitlines():
            ps = line.strip().split()
            if len(ps) >= 2:
                self.tokens[int(ps[-1])] = ps[0]
        self.fb = _mel_filterbank()

    def _transcribe_single_chunk(self, wav_f32: np.ndarray, *, lang: str = "zh") -> str:
        x = wav_f32.astype(np.float32) * 32768.0
        if len(x) < 400:
            x = np.pad(x, (0, 400 - len(x)))
        nf = 1 + (len(x) - 400) // 160
        frs = np.lib.stride_tricks.sliding_window_view(x, 400)[::160][:nf].copy()
        frs -= frs.mean(axis=1, keepdims=True)
        frs[:, 1:] -= 0.97 * frs[:, :-1]
        frs[:, 0] *= 0.03
        frs *= ((0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(400) / 399.0)) ** 0.85).astype(np.float32)
        spec = np.fft.rfft(frs, n=512, axis=1)
        feat = np.log(np.maximum((spec.real ** 2 + spec.imag ** 2) @ self.fb.T, 1e-10)).astype(np.float32)
        n_t = feat.shape[0]
        t_lfr = int(np.ceil(n_t / float(self.lfr_n)))
        fp = np.concatenate([np.repeat(feat[0:1], (self.lfr_m - 1) // 2, axis=0), feat], axis=0)
        tp = fp.shape[0]
        lf = np.zeros((t_lfr, self.lfr_m * 80), dtype=np.float32)
        for i in range(t_lfr):
            if self.lfr_m <= tp - i * self.lfr_n:
                lf[i] = fp[i * self.lfr_n : i * self.lfr_n + self.lfr_m].reshape(-1)
            else:
                pad = self.lfr_m - (tp - i * self.lfr_n)
                lf[i] = np.concatenate([fp[i * self.lfr_n :], np.repeat(fp[-1:], pad, axis=0)], axis=0).reshape(-1)
        lf = ((lf + self.neg_mean) * self.inv_std)[None, :, :].astype(np.float32)
        lang_id = self.lang_auto if lang == "auto" else self.lang_zh
        logits = self.sess.run(
            None,
            {
                "x": lf,
                "x_length": np.array([lf.shape[1]], dtype=np.int32),
                "language": np.array([lang_id], dtype=np.int32),
                "text_norm": np.array([self.with_itn], dtype=np.int32),
            },
        )[0][0]
        ids = np.argmax(logits, axis=-1).tolist()
        pieces: list[str] = []
        prev = -1
        for tid in ids:
            if tid != prev and tid != 0:
                tk = self.tokens.get(tid, "")
                if not (tk.startswith("<|") and tk.endswith("|>")):
                    pieces.append(tk.replace("\u2581", " "))
            prev = tid
        return re.sub(r"\s+", " ", "".join(pieces)).strip()

    def transcribe_pcm16k(self, wav_f32: np.ndarray, *, lang: str = "zh") -> str:
        """Transcribe arbitrary-length 16 kHz PCM cleanly by chunking audio >22s at low-energy silence valleys."""
        sr = 16000
        max_chunk = 22 * sr
        if len(wav_f32) <= max_chunk:
            return self._transcribe_single_chunk(wav_f32, lang=lang)
        chunks: list[np.ndarray] = []
        pos = 0
        n_total = len(wav_f32)
        win = int(0.16 * sr)
        step = int(0.08 * sr)
        while pos < n_total:
            if n_total - pos <= max_chunk:
                chunks.append(wav_f32[pos:])
                break
            lo = pos + int(14 * sr)
            hi = min(n_total - win, pos + max_chunk)
            best_split = hi
            best_rms = float("inf")
            for cand in range(lo, hi, step):
                seg = wav_f32[cand : cand + win]
                rms = float(np.sqrt(np.mean(seg * seg) + 1e-12))
                if rms < best_rms:
                    best_rms = rms
                    best_split = cand + win // 2
            chunks.append(wav_f32[pos:best_split])
            pos = best_split
        parts = [self._transcribe_single_chunk(c, lang=lang) for c in chunks if len(c) >= 400]
        return re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()


def _load_wav_16k_f32(path: Path) -> np.ndarray:
    raw = subprocess.check_output(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ar", "16000", "-ac", "1", "-f", "s16le", "-"],
        stdin=subprocess.DEVNULL,
    )
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe_offline_wav(
    wav_path: Path | str,
    cache_dir: Path | str,
    model_size: str = "tiny",
    initial_prompt: str = "人工智能神经网络M-P模型阈值权重加权和激活函数。",
    sensevoice_dir: Path | str | None = None,
    allow_fallback: bool = False,
    lang: str = "zh",
) -> dict[str, Any]:
    wp = Path(wav_path)
    if not wp.is_file():
        return {"ok": False, "text": "", "backend": "missing_wav", "error": f"WAV not found: {wp}"}

    sv_dir = Path(sensevoice_dir) if sensevoice_dir else DEFAULT_SENSEVOICE_DIR
    if (sv_dir / "model.int8.onnx").is_file() and (sv_dir / "tokens.txt").is_file():
        try:
            t0 = time.perf_counter()
            key = str(sv_dir.resolve())
            if key not in _SENSEVOICE_CACHE:
                _SENSEVOICE_CACHE[key] = SenseVoiceONNX(sv_dir)
            pcm = _load_wav_16k_f32(wp)
            raw_text = _SENSEVOICE_CACHE[key].transcribe_pcm16k(pcm, lang=lang)
            return {
                "ok": True,
                "raw_text": raw_text,
                "text": normalize_domain_lexicon(raw_text),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "backend": "sensevoice-small-int8-onnx",
            }
        except Exception as exc:
            sv_err = str(exc)
    else:
        sv_err = "sensevoice model files not found"

    if not allow_fallback:
        return {
            "ok": False,
            "raw_text": "",
            "text": "",
            "backend": "sensevoice_failed",
            "fallback_used": False,
            "error": sv_err,
        }

    cache_p = Path(cache_dir)
    cache_p.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(cache_p)
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-untyped]
    except ImportError:
        return {"ok": False, "text": "", "backend": "unavailable", "error": f"sensevoice: {sv_err}; faster-whisper not installed"}

    t0 = time.perf_counter()
    model = WhisperModel(model_size, device="cpu", compute_type="int8", download_root=str(cache_p))
    segs, info = model.transcribe(str(wp), language="zh", beam_size=3, vad_filter=False, initial_prompt=initial_prompt)
    raw_text = "".join(s.text for s in segs).strip()
    return {
        "ok": True,
        "raw_text": raw_text,
        "text": normalize_domain_lexicon(raw_text),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "backend": f"faster-whisper-{model_size}-cpu-int8",
        "lang_prob": round(float(getattr(info, "language_probability", 0.0)), 3),
    }
