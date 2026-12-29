"""1080p/720p FFmpeg lecture video composer aligned with render_profile.json."""
from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from smartcourse.contracts.pptx_theme import DeckTheme, hex_to_rgb, pick_cjk_font
from smartcourse.renderers.pillow_renderer import build_subtitle_pill_overlay

SR = 16000


def _load_profile(profile_path: Path | str | None) -> dict[str, Any]:
    if profile_path and Path(profile_path).is_file():
        return json.loads(Path(profile_path).read_text(encoding="utf-8"))
    return {
        "default_preset": "offline_hd",
        "container_fps": 24,
        "presets": {
            "offline_hd": {
                "output_resolution": [1920, 1080],
                "video_codec": "libx264",
                "video_preset": "medium",
                "video_crf": 14,
            }
        },
    }


def composite_tv_onto_frame(
    studio_rgb: np.ndarray,
    slide_png: Path | str,
    screen_inner_rect_1080p: tuple[int, int, int, int] = (118, 183, 1029, 563),
) -> np.ndarray:
    """Direct crisp PNG compositing into the studio presentation TV wall."""
    out = studio_rgb.copy()
    fh, fw = out.shape[:2]
    sx = fw / 1920.0
    sy = fh / 1080.0
    x, y, w, h = screen_inner_rect_1080p
    x0, y0 = int(round(x * sx)), int(round(y * sy))
    tw, th = int(round(w * sx)), int(round(h * sy))
    if tw <= 4 or th <= 4 or x0 + tw > fw or y0 + th > fh:
        return out
    sl = Image.open(slide_png).convert("RGB").resize((tw, th), Image.LANCZOS)
    out[y0 : y0 + th, x0 : x0 + tw] = np.array(sl, dtype=np.uint8)
    return out


def _refine_academic_tone(rgb: tuple[int, int, int], *, is_dark_bg: bool = False) -> tuple[int, int, int]:
    """Preserve the PPTX's exact hue while softly taming harsh neon saturation for clean academic typography."""
    import colorsys

    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    if is_dark_bg:
        s_out = min(s, 0.58)
        v_out = max(v, 0.78)
    else:
        s_out = min(s, 0.72) if s > 0.78 else s
        v_out = min(v, 0.62) if (s > 0.75 and v > 0.65) else v
    nr, ng, nb = colorsys.hsv_to_rgb(h, s_out, v_out)
    return (int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255)))


def _build_card_backdrop(
    w: int,
    h: int,
    bg: tuple[int, int, int],
    primary: tuple[int, int, int],
) -> Image.Image:
    """Build a refined soft tonal backdrop derived strictly from the uploaded PPTX's own background & primary color."""
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    r2 = np.clip((xx * xx * 0.72 + yy * yy) / 1.55, 0.0, 1.0)
    bg_lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    tint_strength = 0.08 if bg_lum >= 235.0 else (0.055 if bg_lum >= 120.0 else 0.14)
    mix = (r2 * tint_strength)[..., None]
    bg_arr = np.array(bg, dtype=np.float32)[None, None, :]
    pr_arr = np.array(primary, dtype=np.float32)[None, None, :]
    rgb = np.clip(bg_arr * (1.0 - mix) + pr_arr * mix, 0, 255).astype(np.uint8)
    return Image.fromarray(rgb, mode="RGB").convert("RGBA")


def _render_aa_emblem(
    size_px: int,
    *,
    primary: tuple[int, int, int],
    title_c: tuple[int, int, int],
    arc_progress: float,
    inner_progress: float,
    alpha_scale: float,
) -> Image.Image:
    """Render a 3x supersampled anti-aliased universal academic crest colored strictly by the uploaded PPTX palette."""
    ss = 3
    dim = max(48, int(size_px))
    big = dim * ss
    ov = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cx = cy = big // 2
    r_outer = int(big * 0.37)
    la = max(0, min(255, int(round(255 * alpha_scale))))
    if la <= 1:
        return ov.resize((dim, dim), Image.LANCZOS)

    halo_r = int(r_outer * 1.14)
    d.ellipse((cx - halo_r, cy - halo_r, cx + halo_r, cy + halo_r), fill=primary + (int(la * 0.08),))
    d.ellipse(
        (cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer),
        fill=(255, 255, 255, int(la * 0.96)),
        outline=primary + (int(la * 0.85),),
        width=max(4, int(big * 0.015)),
    )
    arc_r = int(r_outer * 1.075)
    ang_end = int(-90 + 360 * max(0.0, min(1.0, arc_progress)))
    d.arc(
        (cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r),
        start=-90,
        end=ang_end,
        fill=title_c + (la,),
        width=max(4, int(big * 0.013)),
    )

    sc = r_outer / 100.0
    u = max(0.0, min(1.0, inner_progress))
    bw = int(52 * sc * (0.4 + 0.6 * u))
    by_top = cy - int(4 * sc)
    by_bot = cy + int(34 * sc)
    lw = max(4, int(4.2 * sc))
    left_poly = [
        (cx, by_top + int(8 * sc)),
        (cx - bw, by_top - int(4 * sc)),
        (cx - bw, by_bot - int(6 * sc)),
        (cx, by_bot + int(6 * sc)),
    ]
    right_poly = [
        (cx, by_top + int(8 * sc)),
        (cx + bw, by_top - int(4 * sc)),
        (cx + bw, by_bot - int(6 * sc)),
        (cx, by_bot + int(6 * sc)),
    ]
    soft_fill = tuple(min(255, int(255 * 0.86 + c * 0.14)) for c in primary)
    d.polygon(left_poly, fill=soft_fill + (int(la * 0.92),), outline=primary + (la,))
    d.polygon(right_poly, fill=(255, 255, 255, int(la * 0.96)), outline=primary + (la,))
    d.line(left_poly + [left_poly[0]], fill=primary + (la,), width=lw)
    d.line(right_poly + [right_poly[0]], fill=primary + (la,), width=lw)
    if u > 0.35:
        pl_a = int(la * min(1.0, (u - 0.35) / 0.65) * 0.55)
        for frac in (0.38, 0.64):
            ly = int(by_top + (by_bot - by_top) * frac)
            d.line([(cx - int(bw * 0.72), ly - int(4 * sc)), (cx - int(bw * 0.22), ly + int(2 * sc))], fill=title_c + (pl_a,), width=max(2, int(2.4 * sc)))
            d.line([(cx + int(bw * 0.22), ly + int(2 * sc)), (cx + int(bw * 0.72), ly - int(4 * sc))], fill=title_c + (pl_a,), width=max(2, int(2.4 * sc)))
    sy = cy - int(36 * sc + 8 * sc * (1.0 - u))
    sr = int(17 * sc * (0.5 + 0.5 * u))
    sr_in = max(3, int(sr * 0.36))
    star_pts = [
        (cx, sy - sr),
        (cx + sr_in, sy - sr_in),
        (cx + sr, sy),
        (cx + sr_in, sy + sr_in),
        (cx, sy + sr),
        (cx - sr_in, sy + sr_in),
        (cx - sr, sy),
        (cx - sr_in, sy - sr_in),
    ]
    d.polygon(star_pts, fill=title_c + (la,))

    return ov.resize((dim, dim), Image.LANCZOS)


def render_intro_card_mp4(
    out_mp4: Path | str,
    title: str,
    subtitle: str,
    theme: DeckTheme | None = None,
    dur_s: float = 4.2,
    resolution: tuple[int, int] = (1920, 1080),
    fps: int = 24,
    footer_text: str = "",
) -> Path:
    """Pure PPT-adaptive opening animation (zero per-course branches; 100% derived from uploaded DeckTheme)."""
    w, h = resolution
    s = h / 1080.0
    ns = theme.native_style if theme else {}
    sc_cfg = theme.get_style_contract() if theme is not None else {}
    bg = hex_to_rgb(ns.get("bg", "#F4F6F9"))
    is_dark_bg = (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) < 115.0
    raw_primary = hex_to_rgb(ns.get("chrome_primary", ns.get("title", "#1E3A8A")))
    raw_title = hex_to_rgb(ns.get("title", ns.get("chrome_primary", "#1E3A8A")))
    primary = _refine_academic_tone(raw_primary, is_dark_bg=is_dark_bg)
    title_c = _refine_academic_tone(raw_title, is_dark_bg=is_dark_bg)
    ink = hex_to_rgb(ns.get("ink", "#F5F7FA" if is_dark_bg else "#111111"))
    muted = hex_to_rgb(ns.get("footer_gray", "#CBD5E1" if is_dark_bg else "#535353"))

    has_dual_ribbons = bool(sc_cfg.get("has_dual_top_ribbons", False))

    def _eo(u: float) -> float:
        u = max(0.0, min(1.0, u))
        return 1.0 - (1.0 - u) ** 3

    def _eio(u: float) -> float:
        u = max(0.0, min(1.0, u))
        return 0.5 - 0.5 * math.cos(math.pi * u)

    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    nf = max(1, int(round(dur_s * fps)))
    backdrop_base = _build_card_backdrop(w, h, bg, primary)

    ff = subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out_p),
        ],
        stdin=subprocess.PIPE,
    )
    assert ff.stdin is not None
    f_badge = pick_cjk_font(max(16, int(round(25 * s))), bold=True)
    f_kicker = pick_cjk_font(max(15, int(round(22 * s))), bold=False)
    f_title = pick_cjk_font(max(36, int(round(74 * s))), bold=True)
    f_sub = pick_cjk_font(max(20, int(round(34 * s))), bold=False)
    f_foot = pick_cjk_font(max(16, int(round(25 * s))), bold=False)

    rib_left = (theme.ribbons.get("left") if (theme and isinstance(theme.ribbons, dict)) else "") or title.split("：")[0][:18].strip()
    rib_right = (theme.ribbons.get("right") if (theme and isinstance(theme.ribbons, dict)) else "") or "智课工坊 · SmartCourse"
    tag = (
        str(footer_text).strip()
        or (theme.ribbons.get("footer") if (theme and isinstance(theme.ribbons, dict)) else "")
        or str(ns.get("footer_text") or "")
        or "智课工坊  ·  SmartCourse"
    )

    for fi in range(nf):
        t = fi / float(fps)
        canvas = backdrop_base.copy()
        d = ImageDraw.Draw(canvas)

        # 1. Deck-faithful top chrome strictly driven by measured PPTX master geometry
        u_rib = _eo(t / 0.72)
        if has_dual_ribbons:
            rib_w = int(round(w * 0.344 * u_rib))
            rib_h = max(28, int(round(56 * s)))
            d.rectangle((0, 0, rib_w, rib_h), fill=raw_primary + (255,))
            d.rectangle((w - rib_w, 0, w, rib_h), fill=raw_primary + (255,))
            if u_rib > 0.65:
                a_rt = int(255 * _eo((u_rib - 0.65) / 0.35))
                ov_t = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                dt = ImageDraw.Draw(ov_t)
                dt.text((int(64 * s), int(12 * s)), rib_left, font=f_badge, fill=(255, 255, 255, a_rt))
                dt.text((w - int(64 * s) - dt.textlength(rib_right, font=f_badge), int(12 * s)), rib_right, font=f_badge, fill=(255, 255, 255, a_rt))
                canvas.alpha_composite(ov_t)
        else:
            bar_half = int(round((w * 0.44) * u_rib))
            bar_h = max(5, int(round(7 * s)))
            d.rectangle((w // 2 - bar_half, 0, w // 2 + bar_half, bar_h), fill=primary + (235,))
            d.rectangle((w // 2 - int(bar_half * 0.55), h - max(4, int(5 * s)), w // 2 + int(bar_half * 0.55), h), fill=primary + (115,))
            if u_rib > 0.35:
                ca = int(95 * _eo((u_rib - 0.35) / 0.65))
                ov_c = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                dc = ImageDraw.Draw(ov_c)
                m_x, m_y, clen = int(68 * s), int(56 * s), int(38 * s)
                for (bx, by, dx_c, dy_c) in (
                    (m_x, m_y, 1, 1),
                    (w - m_x, m_y, -1, 1),
                    (m_x, h - m_y, 1, -1),
                    (w - m_x, h - m_y, -1, -1),
                ):
                    dc.line([(bx, by), (bx + dx_c * clen, by)], fill=primary + (ca,), width=max(2, int(2 * s)))
                    dc.line([(bx, by), (bx, by + dy_c * clen)], fill=primary + (ca,), width=max(2, int(2 * s)))
                if u_rib > 0.65:
                    ta_k = int(195 * _eo((u_rib - 0.65) / 0.35))
                    dc.text((int(92 * s), int(64 * s)), rib_left, font=f_kicker, fill=muted + (ta_k,))
                    rw_k = dc.textlength(rib_right, font=f_kicker)
                    dc.text((w - int(92 * s) - rw_k, int(64 * s)), rib_right, font=f_kicker, fill=primary + (ta_k,))
                canvas.alpha_composite(ov_c)

        # 2. 3x Supersampled Universal Academic Emblem colored by the PPTX palette
        u_logo = _eo((t - 0.10) / 0.72)
        u_shift = _eio((t - 0.90) / 0.55)
        cx, cy = w // 2, int(round((492 - 156 * u_shift) * s))
        em_dim = int(round((300 - 68 * u_shift) * s))
        if u_logo > 0.01:
            em = _render_aa_emblem(
                em_dim,
                primary=primary,
                title_c=title_c,
                arc_progress=_eo((t - 0.10) / 0.68),
                inner_progress=_eo((t - 0.30) / 0.50),
                alpha_scale=u_logo,
            )
            canvas.alpha_composite(em, dest=(cx - em.width // 2, cy - em.height // 2))

        # 3. Title & underline fade + gentle upward float
        u_ttl = _eo((t - 0.95) / 0.75)
        if u_ttl > 0.01:
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            do = ImageDraw.Draw(ov)
            ta = int(255 * u_ttl)
            dy = int(28 * s * (1.0 - u_ttl))
            f_t_use = f_title
            tw = do.textlength(title, font=f_t_use)
            if tw > w * 0.84:
                f_t_use = pick_cjk_font(max(32, int(round(74 * s * (w * 0.84 / max(1.0, tw))))), bold=True)
                tw = do.textlength(title, font=f_t_use)
            do.text(((w - tw) / 2.0, int(488 * s) + dy), title, font=f_t_use, fill=title_c + (ta,))
            u_line = _eo((t - 1.25) / 0.55)
            lw = int(300 * s * u_line)
            if lw >= 2:
                do.rounded_rectangle((w // 2 - lw, int(594 * s), w // 2 + lw, int(599 * s)), radius=2, fill=primary + (ta,))
            canvas.alpha_composite(ov)

        # 4. Subtitle + extracted PPTX footer / instructor credit
        u_sub = _eo((t - 1.55) / 0.70)
        if u_sub > 0.01:
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            do = ImageDraw.Draw(ov)
            sa = int(255 * u_sub)
            dy = int(18 * s * (1.0 - u_sub))
            sw_t = do.textlength(subtitle, font=f_sub)
            do.text(((w - sw_t) / 2.0, int(636 * s) + dy), subtitle, font=f_sub, fill=ink + (sa,))
            tgw = do.textlength(tag, font=f_foot)
            do.text(((w - tgw) / 2.0, int(742 * s) + dy), tag, font=f_foot, fill=muted + (sa,))
            canvas.alpha_composite(ov)

        rgb = np.array(canvas.convert("RGB"), dtype=np.uint8)
        if t >= dur_s - 0.50:
            al = _eio((t - (dur_s - 0.50)) / 0.50)
            rgb = (rgb.astype(np.float32) * (1.0 - al) + np.array(bg, dtype=np.float32) * al).clip(0, 255).astype(np.uint8)
        ff.stdin.write(rgb.tobytes())

    ff.stdin.close()
    if ff.wait(timeout=120) != 0:
        raise RuntimeError("Intro card ffmpeg encoding failed")
    return out_p


def synth_outro_chime_wav(out_wav: Path | str, dur_s: float = 4.0, sr: int = SR) -> Path:
    """Synthesize a warm 3-note resolving major cadence chime matching the intro timbre."""
    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    n_samp = max(sr, int(round(dur_s * sr)))
    t = np.arange(n_samp, dtype=np.float32) / float(sr)

    def _note(freq: float, t0: float, decay: float, amp: float) -> np.ndarray:
        dt = np.maximum(0.0, t - t0)
        gate = (t >= t0).astype(np.float32)
        atk = np.minimum(1.0, dt / 0.06)
        sig = np.sin(2.0 * np.pi * freq * dt) + 0.25 * np.sin(4.0 * np.pi * freq * dt)
        return gate * atk * np.exp(-decay * dt) * sig * amp

    # Gentle resolving cadence: G4 -> E4 -> C4 + warm C5 harmonic pad
    mix = (
        _note(392.00, 0.10, 1.35, 0.30)
        + _note(329.63, 0.55, 1.20, 0.32)
        + _note(261.63, 1.00, 0.72, 0.42)
        + _note(523.25, 1.05, 0.85, 0.20)
    )
    fade_out = np.clip((dur_s - t) / 0.85, 0.0, 1.0)
    s16 = np.clip(mix * fade_out * 0.055 * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(out_p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(s16.tobytes())
    return out_p


def render_outro_card_mp4(
    out_mp4: Path | str,
    course_title: str,
    subtitle: str,
    takeaways: list[str] | None = None,
    theme: DeckTheme | None = None,
    closing_heading: str = "感谢观看  ·  本节完",
    dur_s: float = 4.0,
    resolution: tuple[int, int] = (1920, 1080),
    fps: int = 24,
    footer_text: str = "",
) -> Path:
    """Pure PPT-adaptive closing animation (zero per-course branches; 100% derived from uploaded DeckTheme)."""
    w, h = resolution
    s = h / 1080.0
    ns = theme.native_style if theme else {}
    sc_cfg = theme.get_style_contract() if theme is not None else {}
    bg = hex_to_rgb(ns.get("bg", "#F4F6F9"))
    is_dark_bg = (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) < 115.0
    raw_primary = hex_to_rgb(ns.get("chrome_primary", ns.get("title", "#1E3A8A")))
    raw_title = hex_to_rgb(ns.get("title", ns.get("chrome_primary", "#1E3A8A")))
    primary = _refine_academic_tone(raw_primary, is_dark_bg=is_dark_bg)
    title_c = _refine_academic_tone(raw_title, is_dark_bg=is_dark_bg)
    ink = hex_to_rgb(ns.get("ink", "#F5F7FA" if is_dark_bg else "#111111"))
    muted = hex_to_rgb(ns.get("footer_gray", "#CBD5E1" if is_dark_bg else "#535353"))
    curtain = (15, 24, 38)

    has_dual_ribbons = bool(sc_cfg.get("has_dual_top_ribbons", False))
    rib_left = (theme.ribbons.get("left") if (theme and isinstance(theme.ribbons, dict)) else "") or course_title.split("：")[0][:18].strip()
    rib_right = (theme.ribbons.get("right") if (theme and isinstance(theme.ribbons, dict)) else "") or "智课工坊 · SmartCourse"
    footer_tag = (
        str(footer_text).strip()
        or (theme.ribbons.get("footer") if (theme and isinstance(theme.ribbons, dict)) else "")
        or str(ns.get("footer_text") or "")
        or "智课工坊  ·  跨学科动态教学平台"
    )
    pills = [str(x).strip() for x in (takeaways or []) if str(x).strip()][:3]

    def _eo(u: float) -> float:
        u = max(0.0, min(1.0, u))
        return 1.0 - (1.0 - u) ** 3

    def _eio(u: float) -> float:
        u = max(0.0, min(1.0, u))
        return 0.5 - 0.5 * math.cos(math.pi * u)

    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    nf = max(1, int(round(dur_s * fps)))
    backdrop_base = _build_card_backdrop(w, h, bg, primary)

    ff = subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out_p),
        ],
        stdin=subprocess.PIPE,
    )
    assert ff.stdin is not None
    f_badge = pick_cjk_font(max(16, int(round(25 * s))), bold=True)
    f_kicker = pick_cjk_font(max(15, int(round(22 * s))), bold=False)
    f_title = pick_cjk_font(max(36, int(round(70 * s))), bold=True)
    f_sub = pick_cjk_font(max(20, int(round(32 * s))), bold=False)
    f_pill = pick_cjk_font(max(16, int(round(24 * s))), bold=True)
    f_foot = pick_cjk_font(max(16, int(round(25 * s))), bold=False)
    f_brand = pick_cjk_font(max(14, int(round(21 * s))), bold=False)

    for fi in range(nf):
        t = fi / float(fps)
        canvas = backdrop_base.copy()
        d = ImageDraw.Draw(canvas)

        # 1. Top chrome strictly derived from uploaded PPTX master geometry
        u_rib = _eo(t / 0.65)
        if has_dual_ribbons:
            rib_w = int(round(w * 0.344 * u_rib))
            rib_h = max(28, int(round(56 * s)))
            d.rectangle((0, 0, rib_w, rib_h), fill=raw_primary + (255,))
            d.rectangle((w - rib_w, 0, w, rib_h), fill=raw_primary + (255,))
            if u_rib > 0.55:
                a_rt = int(255 * _eo((u_rib - 0.55) / 0.45))
                ov_t = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                dt = ImageDraw.Draw(ov_t)
                dt.text((int(64 * s), int(12 * s)), rib_left, font=f_badge, fill=(255, 255, 255, a_rt))
                dt.text((w - int(64 * s) - dt.textlength(rib_right, font=f_badge), int(12 * s)), rib_right, font=f_badge, fill=(255, 255, 255, a_rt))
                r_cb = int(round(28 * s))
                cb_y = int(round(34 * s))
                dt.ellipse((w // 2 - r_cb, cb_y - r_cb, w // 2 + r_cb, cb_y + r_cb), fill=raw_primary + (a_rt,))
                end_lbl = "完"
                ew = dt.textlength(end_lbl, font=f_badge)
                dt.text((w // 2 - ew / 2.0, cb_y - int(15 * s)), end_lbl, font=f_badge, fill=(255, 255, 255, a_rt))
                canvas.alpha_composite(ov_t)
        else:
            bar_half = int(round((w * 0.44) * u_rib))
            bar_h = max(5, int(round(7 * s)))
            d.rectangle((w // 2 - bar_half, 0, w // 2 + bar_half, bar_h), fill=primary + (235,))
            if u_rib > 0.55:
                ta_k = int(195 * _eo((u_rib - 0.55) / 0.45))
                ov_c = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                dc = ImageDraw.Draw(ov_c)
                dc.text((int(92 * s), int(56 * s)), rib_left, font=f_kicker, fill=muted + (ta_k,))
                rw_k = dc.textlength(rib_right, font=f_kicker)
                dc.text((w - int(92 * s) - rw_k, int(56 * s)), rib_right, font=f_kicker, fill=primary + (ta_k,))
                canvas.alpha_composite(ov_c)

        # 2. 3x Supersampled AA Universal Academic Emblem colored by the PPTX palette
        u_logo = _eo((t - 0.12) / 0.70)
        if u_logo > 0.01:
            cx, cy = w // 2, int(round(268 * s))
            pulse = 1.0 + 0.025 * math.sin(max(0.0, t - 0.8) * 3.0)
            em_dim = int(round((200 + 36 * u_logo) * pulse * s))
            em = _render_aa_emblem(
                em_dim,
                primary=primary,
                title_c=title_c,
                arc_progress=_eo((t - 0.12) / 0.72),
                inner_progress=1.0,
                alpha_scale=u_logo,
            )
            canvas.alpha_composite(em, dest=(cx - em.width // 2, cy - em.height // 2))

        # 3. Closing headline + expanding divider rule
        u_ttl = _eo((t - 0.45) / 0.70)
        if u_ttl > 0.01:
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            do = ImageDraw.Draw(ov)
            ta = int(255 * u_ttl)
            dy = int(26 * s * (1.0 - u_ttl))
            tw = do.textlength(closing_heading, font=f_title)
            do.text(((w - tw) / 2.0, int(404 * s) + dy), closing_heading, font=f_title, fill=title_c + (ta,))
            u_line = _eo((t - 0.72) / 0.55)
            lw = int(340 * s * u_line)
            if lw >= 2:
                do.rectangle((w // 2 - lw, int(504 * s), w // 2 + lw, int(510 * s)), fill=primary + (ta,))
            canvas.alpha_composite(ov)

        # 4. Course recap line
        u_sub = _eo((t - 0.85) / 0.65)
        if u_sub > 0.01:
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            do = ImageDraw.Draw(ov)
            sa = int(255 * u_sub)
            dy = int(16 * s * (1.0 - u_sub))
            recap = f"{course_title}  ·  {subtitle}" if subtitle else course_title
            rw = do.textlength(recap, font=f_sub)
            do.text(((w - rw) / 2.0, int(540 * s) + dy), recap, font=f_sub, fill=ink + (sa,))
            canvas.alpha_composite(ov)

        # 5. Staggered takeaway pills (flat translucent badges aligned with deck accent)
        if pills and t >= 1.15:
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            do = ImageDraw.Draw(ov)
            pad_x = int(24 * s)
            pill_h = int(52 * s)
            gap = int(22 * s)
            pill_ws = [int(do.textlength(f"✓ {p}", font=f_pill)) + 2 * pad_x for p in pills]
            total_pw = sum(pill_ws) + gap * (len(pills) - 1)
            cur_x = (w - total_pw) / 2.0
            py = int(622 * s)
            for idx_p, (p_txt, pw) in enumerate(zip(pills, pill_ws)):
                up = _eo((t - (1.15 + idx_p * 0.18)) / 0.45)
                if up > 0.01:
                    pa = int(255 * up)
                    dy = int(14 * s * (1.0 - up))
                    do.rounded_rectangle(
                        (int(cur_x), py + dy, int(cur_x + pw), py + pill_h + dy),
                        radius=int(26 * s),
                        fill=(255, 255, 255, int(pa * 0.78)),
                        outline=primary + (int(pa * 0.85),),
                        width=max(2, int(2 * s)),
                    )
                    do.text((int(cur_x + pad_x), py + int(11 * s) + dy), f"✓ {p_txt}", font=f_pill, fill=title_c + (pa,))
                cur_x += pw + gap
            canvas.alpha_composite(ov)

        # 6. Lecturer credit + SmartCourse signature footer
        u_ft = _eo((t - 1.65) / 0.65)
        if u_ft > 0.01:
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            do = ImageDraw.Draw(ov)
            fa = int(255 * u_ft)
            dy = int(12 * s * (1.0 - u_ft))
            tgw = do.textlength(footer_tag, font=f_foot)
            do.text(((w - tgw) / 2.0, int(748 * s) + dy), footer_tag, font=f_foot, fill=muted + (fa,))
            brand = "智课工坊  ·  SmartCourse"
            bw = do.textlength(brand, font=f_brand)
            do.text(((w - bw) / 2.0, int(798 * s) + dy), brand, font=f_brand, fill=primary + (int(fa * 0.85),))
            canvas.alpha_composite(ov)

        # 7. Graceful curtain fade-out in final 0.85s
        rgb = np.array(canvas.convert("RGB"), dtype=np.uint8)
        if t >= dur_s - 0.85:
            al = _eio((t - (dur_s - 0.85)) / 0.85)
            rgb = (rgb.astype(np.float32) * (1.0 - al) + np.array(curtain, dtype=np.float32) * al).clip(0, 255).astype(np.uint8)
        ff.stdin.write(rgb.tobytes())

    ff.stdin.close()
    if ff.wait(timeout=120) != 0:
        raise RuntimeError("Outro card ffmpeg encoding failed")
    return out_p


def append_outro_to_mp4(
    existing_mp4: Path | str,
    out_mp4: Path | str,
    outro_mp4: Path | str,
    outro_wav: Path | str,
    tmp_dir: Path | str,
    bg_hex: str = "#D6DFE8",
    resolution: tuple[int, int] = (1920, 1080),
    fps: int = 24,
) -> dict[str, Any]:
    """Append an 8-frame dip transition + outro MP4 + resolving chime seamlessly onto an existing lecture MP4."""
    ex_p = Path(existing_mp4)
    out_p = Path(out_mp4)
    tmp_p = Path(tmp_dir)
    tmp_p.mkdir(parents=True, exist_ok=True)
    w, h = resolution
    bg_rgb = hex_to_rgb(bg_hex, (214, 223, 232))

    # Grab last frame of existing_mp4 and first frame of outro_mp4 for smooth 8-frame dip
    last_png = tmp_p / "prev_last.png"
    first_png = tmp_p / "outro_first.png"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-v", "error", "-sseof", "-0.12", "-i", str(ex_p), "-update", "1", "-frames:v", "1", str(last_png)],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(outro_mp4), "-frames:v", "1", str(first_png)],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    last_rgb = np.array(Image.open(last_png).convert("RGB").resize((w, h), Image.LANCZOS), dtype=np.uint8)
    first_rgb = np.array(Image.open(first_png).convert("RGB").resize((w, h), Image.LANCZOS), dtype=np.uint8)
    dip_frs = _dip_transition(last_rgb, first_rgb, bg_rgb, n_frames=8)

    outro_pcm = _read_wav_f32(outro_wav, 4.0)
    outro_dur = len(outro_pcm) / float(SR)
    outro_nf = max(1, int(round(outro_dur * fps)))
    outro_frs = read_mp4_frames_rgb(outro_mp4, outro_nf, (w, h))

    tail_video = tmp_p / "tail_video_only.mp4"
    tail_wav = tmp_p / "tail_audio.wav"
    tail_mux = tmp_p / "tail_mux.mp4"

    ff = subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(tail_video),
        ],
        stdin=subprocess.PIPE,
    )
    assert ff.stdin is not None
    for fr in dip_frs + outro_frs:
        ff.stdin.write(fr.tobytes())
    ff.stdin.close()
    if ff.wait(timeout=120) != 0:
        raise RuntimeError("Outro tail ffmpeg encoding failed")

    dip_sil = np.zeros(int(round(len(dip_frs) / float(fps) * SR)), dtype=np.float32)
    tail_pcm = np.concatenate([dip_sil, outro_pcm], axis=0)
    s16 = np.clip(tail_pcm * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(tail_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(s16.tobytes())

    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-i", str(tail_video), "-i", str(tail_wav),
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", str(SR), "-ac", "1",
            "-shortest", "-movflags", "+faststart", str(tail_mux),
        ],
        check=True,
        stdin=subprocess.DEVNULL,
    )

    tmp_out = tmp_p / f"{out_p.stem}_concat.mp4"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-i", str(ex_p), "-i", str(tail_mux),
            "-filter_complex", "[0:v]setsar=1[v0];[1:v]setsar=1[v1];[v0][0:a][v1][1:a]concat=n=2:v=1:a=1[v][a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-ar", str(SR), "-ac", "1",
            "-movflags", "+faststart", str(tmp_out),
        ],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_out.replace(out_p)
    pr = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,nb_frames,duration", "-of", "json", str(out_p)],
        check=True,
        capture_output=True,
        text=True,
    )
    probe = json.loads(pr.stdout)
    v_st = next((st for st in probe.get("streams", []) if st.get("codec_type") == "video"), {})
    a_st = next((st for st in probe.get("streams", []) if st.get("codec_type") == "audio"), {})
    return {
        "mp4_path": str(out_p),
        "resolution": [w, h],
        "fps": fps,
        "total_frames": int(v_st.get("nb_frames") or 0),
        "duration_s": round(float(v_st.get("duration") or probe.get("format", {}).get("duration") or 0.0), 2),
        "audio_duration_s": round(float(a_st.get("duration") or 0.0), 2),
    }


def read_mp4_frames_rgb(
    mp4_path: Path | str,
    target_frames: int,
    size: tuple[int, int],
    tv_png: Path | str | None = None,
    *,
    container_fps: float = 24.0,
    src_fps_hint: float | None = None,
) -> list[np.ndarray]:
    """Decode MP4 frames and map source FPS (e.g. 18 FPS Manim) accurately onto container FPS timeline (24 FPS)."""
    raw: list[np.ndarray] = []
    detected_fps: float = float(src_fps_hint) if src_fps_hint and src_fps_hint > 0 else 0.0
    try:
        import cv2

        cap = cv2.VideoCapture(str(mp4_path))
        cap_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if cap_fps > 1.0:
            detected_fps = cap_fps
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
            if rgb.shape[1] != size[0] or rgb.shape[0] != size[1]:
                rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA if rgb.shape[1] > size[0] else cv2.INTER_CUBIC)
            if tv_png is not None:
                rgb = composite_tv_onto_frame(rgb, tv_png)
            raw.append(rgb)
        cap.release()
    except ImportError:
        w, h = size
        pr = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-v", "error", "-i", str(mp4_path),
                "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
        )
        frame_bytes = w * h * 3
        buf = pr.stdout
        n = len(buf) // frame_bytes
        for i in range(n):
            arr = np.frombuffer(buf[i * frame_bytes : (i + 1) * frame_bytes], dtype=np.uint8).reshape((h, w, 3)).copy()
            if tv_png is not None:
                arr = composite_tv_onto_frame(arr, tv_png)
            raw.append(arr)
    if not raw:
        raise RuntimeError(f"Failed to read video frames from {mp4_path}")
    # True multi-FPS temporal mapping (e.g. 18 FPS rendered clip mapped cleanly onto 24 FPS container without speed-up!)
    if detected_fps > 1.0 and container_fps > 1.0 and abs(detected_fps - container_fps) > 0.25:
        out: list[np.ndarray] = []
        max_idx = len(raw) - 1
        for fi in range(target_frames):
            s_idx = min(max_idx, int(math.floor(fi * detected_fps / container_fps)))
            out.append(raw[s_idx])
        return out
    if len(raw) >= target_frames:
        return raw[:target_frames]
    return raw + [raw[-1].copy() for _ in range(target_frames - len(raw))]


def _dip_transition(last_rgb: np.ndarray, first_rgb: np.ndarray, bg_rgb: tuple[int, int, int], n_frames: int = 8) -> list[np.ndarray]:
    out: list[np.ndarray] = []
    half = max(1, n_frames // 2)
    bg_arr = np.array(bg_rgb, dtype=np.float32)
    for i in range(half):
        al = (i + 1) / float(half)
        out.append((last_rgb.astype(np.float32) * (1.0 - al) + bg_arr * al).clip(0, 255).astype(np.uint8))
    for i in range(n_frames - half):
        al = (i + 1) / float(max(1, n_frames - half))
        out.append((bg_arr * (1.0 - al) + first_rgb.astype(np.float32) * al).clip(0, 255).astype(np.uint8))
    return out


def _read_wav_f32(wav_path: Path | str | None, fallback_dur_s: float) -> np.ndarray:
    if wav_path and Path(wav_path).is_file():
        with wave.open(str(wav_path), "rb") as wf:
            return np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return np.zeros(max(SR // 2, int(round(fallback_dur_s * SR))), dtype=np.float32)


def _overlay_beat_subtitles(
    frames_rgb: list[np.ndarray],
    beat_timings: list[dict[str, Any]],
    fps: int,
    theme: DeckTheme | None = None,
) -> list[np.ndarray]:
    """Composite synchronized per-beat subtitle pills onto every frame using pre-rendered RGBA crops."""
    if not frames_rgb or not beat_timings:
        return frames_rgb
    h, w = frames_rgb[0].shape[:2]
    pill_cache: dict[str, tuple[np.ndarray, np.ndarray, int, int] | None] = {}

    def _get_pill(txt: str) -> tuple[np.ndarray, np.ndarray, int, int] | None:
        if txt not in pill_cache:
            res = build_subtitle_pill_overlay(txt, (w, h), theme=theme)
            if res is None:
                pill_cache[txt] = None
            else:
                rgba, x0, y0 = res
                rgb_f = rgba[:, :, :3].astype(np.float32)
                al_f = rgba[:, :, 3:4].astype(np.float32) / 255.0
                pill_cache[txt] = (rgb_f, al_f, x0, y0)
        return pill_cache[txt]

    def _active_txt(t_sec: float) -> str:
        for b in beat_timings:
            if float(b.get("start_s", 0.0)) <= t_sec <= float(b.get("end_s", 0.0)) + 1e-6:
                return str(b.get("subtitle_text", ""))
        return str(beat_timings[-1].get("subtitle_text", ""))

    out: list[np.ndarray] = []
    for fi, fr in enumerate(frames_rgb):
        pill = _get_pill(_active_txt(fi / float(max(1, fps))))
        if pill is None:
            out.append(fr)
            continue
        rgb_f, al_f, x0, y0 = pill
        ph, pw = rgb_f.shape[:2]
        copy_fr = fr.copy()
        roi = copy_fr[y0 : y0 + ph, x0 : x0 + pw].astype(np.float32)
        copy_fr[y0 : y0 + ph, x0 : x0 + pw] = np.clip(rgb_f * al_f + roi * (1.0 - al_f), 0, 255).astype(np.uint8)
        out.append(copy_fr)
    return out


def compose_lecture_mp4(
    segments: list[dict[str, Any]],
    out_mp4: Path | str,
    runtime_tmp_dir: Path | str,
    profile_path: Path | str | None = None,
    preset_name: str | None = None,
    bg_hex: str = "#D6DFE8",
    theme: DeckTheme | None = None,
) -> dict[str, Any]:
    """Assemble video + synchronized audio segments into one MP4 using render_profile.json."""
    prof = _load_profile(profile_path)
    pk = preset_name or prof.get("default_preset", "offline_hd")
    preset = prof["presets"][pk]
    out_w, out_h = int(preset["output_resolution"][0]), int(preset["output_resolution"][1])
    fps = int(prof.get("container_fps", 24))
    codec = str(preset.get("video_codec", "libx264"))
    vpreset = str(preset.get("video_preset", "medium"))
    crf = str(preset.get("video_crf", 14))
    bg_rgb = hex_to_rgb(bg_hex, (214, 223, 232))

    tmp_p = Path(runtime_tmp_dir)
    tmp_p.mkdir(parents=True, exist_ok=True)
    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    all_audio: list[np.ndarray] = []
    video_raw = out_p.with_suffix(".video_only.mp4")
    audio_wav = tmp_p / f"{out_p.stem}_full.wav"

    ff = subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{out_w}x{out_h}", "-r", str(fps), "-i", "-",
            "-c:v", codec, "-preset", vpreset, "-crf", crf, "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(video_raw),
        ],
        stdin=subprocess.PIPE,
    )
    assert ff.stdin is not None
    total_frames = 0
    prev_last: np.ndarray | None = None
    prev_kind: str | None = None
    timeline_entries: list[dict[str, Any]] = []

    for seg_idx, seg in enumerate(segments):
        kind = str(seg.get("kind", "slide"))
        pcm = _read_wav_f32(seg.get("wav_path"), float(seg.get("dur_s", 2.0)))
        dur_s = len(pcm) / float(SR)
        nf = max(1, int(round(dur_s * fps)))
        if seg.get("frames_rgb") is not None:
            frs = seg["frames_rgb"]
            if len(frs) < nf:
                frs = frs + [frs[-1] for _ in range(nf - len(frs))]
            else:
                frs = frs[:nf]
            # Resize if needed
            norm_frs = []
            for fr in frs:
                if fr.shape[1] != out_w or fr.shape[0] != out_h:
                    fr = np.array(Image.fromarray(fr).resize((out_w, out_h), Image.LANCZOS), dtype=np.uint8)
                norm_frs.append(fr)
            frs = norm_frs
        elif seg.get("mp4_path") and Path(seg["mp4_path"]).is_file():
            frs = read_mp4_frames_rgb(
                seg["mp4_path"],
                nf,
                (out_w, out_h),
                tv_png=seg.get("tv_png"),
                container_fps=float(fps),
                src_fps_hint=float(seg.get("actual_source_fps") or 0) or None,
            )
        elif seg.get("png_path") and Path(seg["png_path"]).is_file():
            still = np.array(Image.open(seg["png_path"]).convert("RGB").resize((out_w, out_h), Image.LANCZOS), dtype=np.uint8)
            frs = [still for _ in range(nf)]
        else:
            still = np.full((out_h, out_w, 3), bg_rgb, dtype=np.uint8)
            frs = [still for _ in range(nf)]

        if seg.get("burn_subtitles") and seg.get("beat_timings"):
            frs = _overlay_beat_subtitles(frs, seg["beat_timings"], fps=fps, theme=theme)

        if prev_last is not None and prev_kind != kind and (prev_kind == "studio" or kind == "studio" or prev_kind == "intro" or kind == "outro"):
            dip = _dip_transition(prev_last, frs[0], bg_rgb, n_frames=8)
            for dfr in dip:
                ff.stdin.write(dfr.tobytes())
            total_frames += len(dip)
            all_audio.append(np.zeros(int(round(len(dip) / float(fps) * SR)), dtype=np.float32))

        seg_start_s = round(total_frames / float(fps), 3)
        for fr in frs:
            ff.stdin.write(fr.tobytes())
        total_frames += len(frs)
        seg_end_s = round(total_frames / float(fps), 3)
        timeline_entries.append(
            {
                "seg_idx": seg_idx,
                "kind": kind,
                "engine": seg.get("engine"),
                "requested_render_fps": seg.get("requested_render_fps", seg.get("target_fps", fps)),
                "target_fps": seg.get("target_fps", fps),
                "actual_source_fps": seg.get("actual_source_fps", fps),
                "container_fps": fps,
                "actual_computed_frames": seg.get("actual_computed_frames", len(frs)),
                "actual_video_frames": len(frs),
                "parent_page": seg.get("parent_page"),
                "badge_text": seg.get("badge_text"),
                "is_insert": bool(seg.get("is_insert", False)),
                "turn_idx": seg.get("turn_idx"),
                "start_s": seg_start_s,
                "end_s": seg_end_s,
                "dur_s": round(seg_end_s - seg_start_s, 3),
                "post_answer_digestion_pause_s": round(float(seg.get("post_answer_digestion_pause_s", 0.0)), 3),
                "has_audio": bool(seg.get("wav_path")),
            }
        )
        all_audio.append(pcm)
        prev_last = frs[-1]
        prev_kind = kind

    ff.stdin.close()
    if ff.wait(timeout=240) != 0:
        raise RuntimeError("Video track ffmpeg encoding failed")

    full_pcm = np.concatenate(all_audio, axis=0) if all_audio else np.zeros(SR, dtype=np.float32)
    s16 = np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(audio_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(s16.tobytes())

    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-i", str(video_raw), "-i", str(audio_wav),
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-movflags", "+faststart", str(out_p),
        ],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    video_raw.unlink(missing_ok=True)
    actual_total_dur_s = round(total_frames / float(fps), 2)
    actual_studio_dur_s = round(sum(float(e["dur_s"]) for e in timeline_entries if e.get("kind") == "studio"), 3)
    actual_bridge_dur_s = round(sum(float(e["dur_s"]) for e in timeline_entries if e.get("kind") == "question_bridge"), 3)
    actual_digestion_pause_s = round(sum(float(e.get("post_answer_digestion_pause_s", 0.0)) for e in timeline_entries), 3)
    actual_avatar_ratio_pct = round(100.0 * actual_studio_dur_s / max(actual_total_dur_s, 1e-6), 2)
    # Compute true max continuous off-camera duration in seconds from actual composed timeline
    studios_only = [e for e in timeline_entries if e.get("kind") == "studio"]
    if studios_only:
        gaps_s = [float(studios_only[0]["start_s"])]
        for idx_st in range(1, len(studios_only)):
            gaps_s.append(max(0.0, float(studios_only[idx_st]["start_s"]) - float(studios_only[idx_st - 1]["end_s"])))
        gaps_s.append(max(0.0, actual_total_dur_s - float(studios_only[-1]["end_s"])))
        max_continuous_no_avatar_s = round(max(gaps_s), 2)
    else:
        max_continuous_no_avatar_s = actual_total_dur_s
    timeline_path = out_p.with_name(f"{out_p.stem}_timeline.json")
    timeline_path.write_text(
        json.dumps(
            {
                "mp4_path": str(out_p),
                "fps": fps,
                "actual_video_dur_s": actual_total_dur_s,
                "actual_studio_avatar_dur_s": actual_studio_dur_s,
                "actual_avatar_ratio_pct": actual_avatar_ratio_pct,
                "total_question_bridge_dur_s": actual_bridge_dur_s,
                "total_post_answer_digestion_pause_s": actual_digestion_pause_s,
                "max_continuous_no_avatar_s": max_continuous_no_avatar_s,
                "segments": timeline_entries,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "mp4_path": str(out_p),
        "timeline_json": str(timeline_path),
        "timeline_segments": timeline_entries,
        "resolution": [out_w, out_h],
        "fps": fps,
        "total_frames": total_frames,
        "duration_s": actual_total_dur_s,
        "audio_duration_s": round(len(full_pcm) / float(SR), 2),
        "actual_studio_avatar_dur_s": actual_studio_dur_s,
        "actual_avatar_ratio_pct": actual_avatar_ratio_pct,
        "max_continuous_no_avatar_s": max_continuous_no_avatar_s,
    }
