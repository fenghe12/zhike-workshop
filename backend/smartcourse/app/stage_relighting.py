"""Cross-Room Ambient Relighting & Dynamic Smart-Screen Rim/Bounce Compositor.

Pure CPU/NumPy/OpenCV physically motivated relighting for 3-layer composited
full-body lecturers:
  1) Room ambient exposure + color temperature matching (skin-hue protected).
  2) Dynamic left-facing rim light & soft directional bounce driven by the
     real-time color & luminance of the smart screen edge facing the lecturer
     (temporally EMA-smoothed to eliminate frame-to-frame flicker).
  3) Subtle vertical studio key-to-floor falloff and soft screen reflection on
     the auditorium wood floor.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple
import math
import cv2
import numpy as np


def _estimate_skin_mask(bgr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Soft skin-probability mask in [0, 1] using YCrCb bounds (protects face hue)."""
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
    y, cr, cb = ycrcb[:, :, 0], ycrcb[:, :, 1], ycrcb[:, :, 2]
    raw = ((y > 60) & (cr >= 132) & (cr <= 176) & (cb >= 76) & (cb <= 128) & (alpha > 0.5)).astype(np.float32)
    return cv2.GaussianBlur(raw, (0, 0), sigmaX=7.0, sigmaY=7.0)


def sample_screen_edge_color(screen_bgr: np.ndarray, edge_fraction: float = 0.24) -> Tuple[np.ndarray, float]:
    """Sample mean BGR color and normalized luminance [0, 1] of the screen side facing the lecturer."""
    h, w = screen_bgr.shape[:2]
    x0 = max(0, int(round(w * (1.0 - edge_fraction))))
    strip = screen_bgr[:, x0:, :].astype(np.float32)
    # Emphasize luminous pixels (the actual glowing graphics/text on dark themes)
    lum = 0.114 * strip[:, :, 0] + 0.587 * strip[:, :, 1] + 0.299 * strip[:, :, 2]
    weights = np.power(np.clip(lum / 255.0, 0.05, 1.0), 1.35)
    wsum = float(np.sum(weights)) + 1e-6
    mean_bgr = np.array([
        float(np.sum(strip[:, :, c] * weights)) / wsum for c in range(3)
    ], dtype=np.float32)
    mean_lum = float(np.mean(lum)) / 255.0
    return mean_bgr, mean_lum


def relight_lecturer_foreground(
    fg_bgr: np.ndarray,
    alpha: np.ndarray,
    *,
    room_ambient_bgr: np.ndarray,
    room_exposure: float = 0.92,
    screen_edge_bgr: np.ndarray,
    screen_luminance: float = 0.5,
    screen_side: str = "left",
    rim_strength: float = 0.42,
    bounce_strength: float = 0.22,
    key_top_boost: float = 0.06,
) -> np.ndarray:
    """Apply room ambient matching + dynamic screen-side rim light & bounce to matted lecturer."""
    h, w = fg_bgr.shape[:2]
    fg_f = fg_bgr.astype(np.float32)
    skin = _estimate_skin_mask(fg_bgr, alpha)

    # 1. Room ambient color temperature & exposure matching (gentler on skin to preserve natural complexion)
    # Normalize ambient tint around neutral gray so we shift color cast without destroying brightness
    amb_mean = max(1.0, float(np.mean(room_ambient_bgr)))
    amb_tint = np.clip(room_ambient_bgr / amb_mean, 0.84, 1.18)  # BGR ratio
    # Vertical ceiling-to-floor falloff (slight warm overhead key on head/shoulders, grounded trousers)
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    vert_gain = 1.0 + key_top_boost * (1.0 - 2.0 * yy)

    # Blend ambient tint strongly on clothes (0.60), softly on skin (0.22)
    tint_w = (0.60 * (1.0 - skin) + 0.22 * skin)[:, :, None]
    exp_w = (room_exposure * (1.0 - 0.35 * skin) + 1.0 * (0.35 * skin))[:, :, None]
    relight = fg_f * exp_w * vert_gain[:, :, None] * ((1.0 - tint_w) + tint_w * amb_tint[None, None, :])

    # 2. Screen-side rim light + soft directional bounce (computed purely from smooth alpha silhouette)
    al_soft = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), sigmaX=5.0, sigmaY=5.0)
    gx = cv2.Sobel(al_soft, cv2.CV_32F, 1, 0, ksize=5)
    # Positive gx => left silhouette edge (facing screen on left); negative gx => right silhouette edge
    facing_edge = np.clip(gx if screen_side == "left" else -gx, 0.0, None)
    peak_g = float(np.percentile(facing_edge, 99.5)) + 1e-5
    rim_mask = np.clip(facing_edge / peak_g, 0.0, 1.0)
    # Restrict rim to foreground interior & soften along silhouette
    rim_mask = cv2.GaussianBlur(rim_mask, (0, 0), sigmaX=4.5, sigmaY=4.5) * np.clip(alpha, 0.0, 1.0)
    # Taper rim off near shoes/floor so ankles stay grounded
    foot_taper = np.ones((h, 1), dtype=np.float32)
    y_t0, y_t1 = int(h * 0.78), int(h * 0.94)
    if y_t1 > y_t0:
        foot_taper[y_t0:y_t1, 0] = np.linspace(1.0, 0.15, y_t1 - y_t0, dtype=np.float32)
        foot_taper[y_t1:, 0] = 0.15
    rim_mask = rim_mask * foot_taper

    # Broad soft directional bounce decaying across horizontal distance from facing silhouette
    nz_y, nz_x = np.where(alpha > 0.35)
    bounce_mask = np.zeros((h, w), dtype=np.float32)
    if len(nz_x) > 50:
        x_min, x_max = int(nz_x.min()), int(nz_x.max())
        bw = max(20.0, float(x_max - x_min))
        xx = np.arange(w, dtype=np.float32)[None, :]
        if screen_side == "left":
            rel = np.clip((xx - x_min) / (0.48 * bw), 0.0, 1.0)
        else:
            rel = np.clip((x_max - xx) / (0.48 * bw), 0.0, 1.0)
        horiz_falloff = np.power(1.0 - rel, 2.2)
        bounce_mask = horiz_falloff * np.clip(alpha, 0.0, 1.0) * foot_taper

    # Construct vivid yet realistic screen bounce color (keep saturation clear on dark cyan/blue screens)
    scr_norm = screen_edge_bgr / max(1.0, float(np.max(screen_edge_bgr)))
    # Boost luminous glow color slightly above raw dark-card mean so rim light reads clearly like LED panel spill
    glow_bgr = np.clip(scr_norm * (165.0 + 75.0 * np.clip(screen_luminance, 0.15, 1.0)), 30.0, 255.0)
    # Screen additive-screen blend (screen blending prevents harsh clipping on white shirts)
    skin_damp = (1.0 - 0.42 * skin)[:, :, None]
    eff_rim = (rim_mask[:, :, None] * rim_strength) * skin_damp
    eff_bounce = (bounce_mask[:, :, None] * bounce_strength) * skin_damp

    # Soft screen-blend for rim + diffuse tint for bounce
    glow3 = glow_bgr[None, None, :]
    relight_screen = 255.0 - (255.0 - relight) * (1.0 - eff_rim * (glow3 / 255.0))
    relight = relight_screen * (1.0 - eff_bounce) + (relight_screen * 0.72 + glow3 * 0.36) * eff_bounce

    return np.clip(relight, 0.0, 255.0).astype(np.uint8)


def add_floor_screen_reflection(
    canvas_bgr: np.ndarray,
    screen_bgr: np.ndarray,
    screen_rect: Tuple[int, int, int, int],
    floor_y: int = 860,
    opacity: float = 0.14,
) -> np.ndarray:
    """Project a subtle blurred inverted reflection of the lower screen onto polished auditorium wood floor."""
    H, W = canvas_bgr.shape[:2]
    sx, sy, sw, sh = [int(v) for v in screen_rect]
    refl_h = min(H - floor_y, 175)
    if refl_h <= 10 or sw <= 10:
        return canvas_bgr
    # Take bottom 35% of screen, flip vertically, blur heavily
    bot = screen_bgr[int(screen_bgr.shape[0] * 0.65) :, :, :]
    refl = cv2.flip(cv2.resize(bot, (sw, refl_h), interpolation=cv2.INTER_AREA), 0)
    refl = cv2.GaussianBlur(refl, (0, 0), sigmaX=18.0, sigmaY=12.0).astype(np.float32)

    # Vertical fade from floor top to bottom + horizontal soft edge feather
    vy = np.linspace(1.0, 0.0, refl_h, dtype=np.float32)[:, None] ** 1.6
    hx = np.ones((1, sw), dtype=np.float32)
    fe = min(60, sw // 6)
    hx[0, :fe] = np.linspace(0.0, 1.0, fe)
    hx[0, -fe:] = np.linspace(1.0, 0.0, fe)
    wmap = (vy * hx * opacity)[:, :, None]

    out = canvas_bgr.copy()
    x0, x1 = max(0, sx), min(W, sx + sw)
    y0, y1 = max(0, floor_y), min(H, floor_y + refl_h)
    if x1 > x0 and y1 > y0:
        roi = out[y0:y1, x0:x1].astype(np.float32)
        sub_r = refl[y0 - floor_y : y1 - floor_y, x0 - sx : x1 - sx]
        sub_w = wmap[y0 - floor_y : y1 - floor_y, x0 - sx : x1 - sx]
        # Screen-style soft floor sheen
        out[y0:y1, x0:x1] = np.clip(roi * (1.0 - sub_w * 0.35) + sub_r * sub_w, 0.0, 255.0).astype(np.uint8)
    return out


# =============================================================================
# 3D Facial Mesh Normal & Ray-Marched Cast-Shadow Relighting (v6+)
# =============================================================================

def _make_light_dir(azimuth_deg: float, elevation_deg: float) -> np.ndarray:
    """Build unit 3D directional light vector (x right, y down, z toward camera)."""
    az = math.radians(float(azimuth_deg))
    el = math.radians(float(elevation_deg))
    lx = math.sin(az) * math.cos(el)
    ly = -math.sin(el)
    lz = math.cos(az) * math.cos(el)
    v = np.array([lx, ly, lz], dtype=np.float32)
    return v / (float(np.linalg.norm(v)) + 1e-6)


class Face3DRelighter:
    """Per-frame 3D facial normal + ray-marched cast-shadow relighter with EMA smoothing.

    Uses MediaPipe 468-point FaceMesh (CPU) to reconstruct facial depth & surface normals,
    ray-marches directional self-shadowing across nose bridge, brow ridge, cheek, and jaw,
    and applies a smoothstep top-22% forehead feather to avoid any horizontal cap seam.
    """

    def __init__(self, *, ema_alpha: float = 0.55, static_image_mode: bool = False):
        import mediapipe as mp
        self._mp = mp
        self._fm = mp.solutions.face_mesh.FaceMesh(
            static_image_mode=static_image_mode,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.45,
            min_tracking_confidence=0.45,
        )
        # Precompute unique triangle indices from FACEMESH_TESSELATION
        adj: dict = {}
        for a, b in mp.solutions.face_mesh.FACEMESH_TESSELATION:
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
        tris = set()
        for a, nbrs in adj.items():
            for b in nbrs:
                if b <= a:
                    continue
                common = nbrs.intersection(adj.get(b, set()))
                for c in common:
                    if c > b:
                        tris.add((a, b, c))
        self.triangles = sorted(tris)
        self.ema_alpha = float(ema_alpha)
        self._prev_pts: Optional[np.ndarray] = None

    def close(self) -> None:
        try:
            self._fm.close()
        except Exception:
            pass

    def reset_temporal(self) -> None:
        self._prev_pts = None

    def apply(
        self,
        fg_bgr: np.ndarray,
        alpha: np.ndarray,
        *,
        light_dir_3d: np.ndarray,
        key_color_bgr: Optional[np.ndarray] = None,
        shadow_strength: float = 0.46,
        diffuse_strength: float = 0.58,
        specular_strength: float = 0.14,
        ambient_floor: float = 0.56,
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Apply 3D normal & cast-shadow relighting to the face ROI inside fg_bgr."""
        h, w = fg_bgr.shape[:2]
        # Focus FaceMesh on upper 48% where lecturer head resides for fast accurate detection
        head_h = max(64, int(h * 0.48))
        head_rgb = cv2.cvtColor(fg_bgr[:head_h, :], cv2.COLOR_BGR2RGB)
        res = self._fm.process(head_rgb)
        if not res.multi_face_landmarks:
            return fg_bgr, {"detected": False, "triangles": len(self.triangles)}

        lms = res.multi_face_landmarks[0].landmark[:468]
        pts = np.array([[lm.x * w, lm.y * head_h, -lm.z * w] for lm in lms], dtype=np.float32)

        # Temporal EMA smoothing suppresses per-frame landmark jitter
        if self._prev_pts is not None and self._prev_pts.shape == pts.shape:
            jump = float(np.mean(np.linalg.norm(pts[:, :2] - self._prev_pts[:, :2], axis=1)))
            if jump < 28.0:
                a = self.ema_alpha
                pts = a * pts + (1.0 - a) * self._prev_pts
        self._prev_pts = pts.copy()

        # Tight bounding box inside foreground with modest margin
        fx0 = max(0, int(np.floor(pts[:, 0].min())) - 12)
        fy0 = max(0, int(np.floor(pts[:, 1].min())) - 16)
        fx1 = min(w, int(np.ceil(pts[:, 0].max())) + 12)
        fy1 = min(h, int(np.ceil(pts[:, 1].max())) + 16)
        fw, fh = fx1 - fx0, fy1 - fy0
        if fw < 32 or fh < 32:
            return fg_bgr, {"detected": False, "triangles": len(self.triangles)}

        depth_buf = np.full((fh, fw), -1e9, dtype=np.float32)
        norm_buf = np.zeros((fh, fw, 3), dtype=np.float32)
        norm_buf[:, :, 2] = 1.0
        face_mask = np.zeros((fh, fw), dtype=np.float32)

        local_pts = pts.copy()
        local_pts[:, 0] -= fx0
        local_pts[:, 1] -= fy0

        for ia, ib, ic in self.triangles:
            pa, pb, pc = local_pts[ia], local_pts[ib], local_pts[ic]
            e1 = pb - pa
            e2 = pc - pa
            n = np.cross(e1, e2)
            ln = float(np.linalg.norm(n))
            if ln < 1e-5:
                continue
            n /= ln
            if n[2] < 0:
                n = -n
            tri2d = np.array([[pa[0], pa[1]], [pb[0], pb[1]], [pc[0], pc[1]]], dtype=np.int32)
            z_avg = float((pa[2] + pb[2] + pc[2]) / 3.0)
            tx0 = max(0, int(tri2d[:, 0].min()))
            ty0 = max(0, int(tri2d[:, 1].min()))
            tx1 = min(fw, int(tri2d[:, 0].max()) + 1)
            ty1 = min(fh, int(tri2d[:, 1].max()) + 1)
            if tx1 <= tx0 or ty1 <= ty0:
                continue
            sub_m = np.zeros((ty1 - ty0, tx1 - tx0), dtype=np.uint8)
            cv2.fillConvexPoly(sub_m, tri2d - np.array([tx0, ty0], dtype=np.int32), 1)
            upd = (sub_m > 0) & (z_avg > depth_buf[ty0:ty1, tx0:tx1])
            depth_buf[ty0:ty1, tx0:tx1][upd] = z_avg
            norm_buf[ty0:ty1, tx0:tx1][upd] = n
            face_mask[ty0:ty1, tx0:tx1][sub_m > 0] = 1.0

        # Smooth normals & mask softly to avoid faceted triangle seams
        valid = (face_mask > 0.5).astype(np.float32)
        norm_sm = cv2.GaussianBlur(norm_buf, (0, 0), sigmaX=2.0, sigmaY=2.0)
        nlen = np.linalg.norm(norm_sm, axis=2, keepdims=True) + 1e-6
        norm_sm = norm_sm / nlen

        # Smoothstep top-22% forehead feathering eliminates horizontal hairline cap edge
        top_y = float(np.percentile(local_pts[:, 1], 1))
        bot_y = float(np.percentile(local_pts[:, 1], 99))
        span_y = max(20.0, bot_y - top_y)
        yy = np.arange(fh, dtype=np.float32)[:, None]
        u = np.clip((yy - top_y) / (0.22 * span_y), 0.0, 1.0)
        forehead_taper = u * u * (3.0 - 2.0 * u)

        soft_mask = cv2.GaussianBlur(valid, (0, 0), sigmaX=4.0, sigmaY=4.0) * forehead_taper
        roi_alpha = np.clip(alpha[fy0:fy1, fx0:fx1], 0.0, 1.0)
        soft_mask = soft_mask * roi_alpha

        # Ray-marched cast shadow along projected 3D light direction
        L = light_dir_3d / (float(np.linalg.norm(light_dir_3d)) + 1e-6)
        # Convert light vector to image-space step (y points down in image coords)
        step_x = float(L[0])
        step_y = float(L[1])
        step_z = float(L[2])
        depth_fill = depth_buf.copy()
        d_min = float(np.percentile(depth_buf[valid > 0.5], 5)) if np.any(valid > 0.5) else 0.0
        depth_fill[valid < 0.5] = d_min - 8.0
        depth_fill = cv2.GaussianBlur(depth_fill, (0, 0), sigmaX=1.6, sigmaY=1.6)

        grid_y, grid_x = np.mgrid[0:fh, 0:fw].astype(np.float32)
        occ = np.zeros((fh, fw), dtype=np.float32)
        n_steps = 10
        max_dist = max(14.0, fw * 0.24)
        for s in range(1, n_steps + 1):
            dist = (s / float(n_steps)) * max_dist
            sx = np.clip(grid_x + step_x * dist, 0, fw - 1).astype(np.float32)
            sy = np.clip(grid_y + step_y * dist, 0, fh - 1).astype(np.float32)
            z_sample = cv2.remap(depth_fill, sx, sy, interpolation=cv2.LINEAR if hasattr(cv2, "LINEAR") else cv2.INTER_LINEAR)
            ray_z = depth_fill + step_z * dist * 0.85
            delta = (z_sample - ray_z) * valid
            occ = np.maximum(occ, np.clip((delta - 1.2) / 14.0, 0.0, 1.0))

        cast_vis = 1.0 - shadow_strength * cv2.GaussianBlur(occ, (0, 0), sigmaX=2.2, sigmaY=2.2)
        cast_vis = np.clip(cast_vis, 1.0 - shadow_strength, 1.0)

        # Lambertian diffuse + subtle Blinn-Phong specular highlight
        ndotl = np.clip(np.sum(norm_sm * L[None, None, :], axis=2), 0.0, 1.0)
        V = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        Hvec = L + V
        Hvec /= (float(np.linalg.norm(Hvec)) + 1e-6)
        ndoth = np.clip(np.sum(norm_sm * Hvec[None, None, :], axis=2), 0.0, 1.0)
        spec = np.power(ndoth, 18.0) * specular_strength * cast_vis

        shade = ambient_floor + diffuse_strength * ndotl * cast_vis
        if key_color_bgr is not None:
            kc = key_color_bgr.astype(np.float32)
            kc = kc / max(1.0, float(kc.mean()))
            tint = 0.72 + 0.28 * np.clip(kc, 0.72, 1.32)
        else:
            tint = np.ones(3, dtype=np.float32)

        roi = fg_bgr[fy0:fy1, fx0:fx1].astype(np.float32)
        lit = np.clip(roi * shade[:, :, None] * tint[None, None, :] + 255.0 * spec[:, :, None] * tint[None, None, :], 0.0, 255.0)
        m3 = soft_mask[:, :, None]
        out = fg_bgr.copy()
        out[fy0:fy1, fx0:fx1] = np.clip(roi * (1.0 - m3) + lit * m3, 0.0, 255.0).astype(np.uint8)

        # Diagnostics: left vs right cheek luminance delta inside face ROI
        mid_x = fw // 2
        fh_2d = np.broadcast_to(forehead_taper, (fh, fw))
        lm_mask = (valid[:, :mid_x] > 0.5) & (fh_2d[:, :mid_x] > 0.5)
        rm_mask = (valid[:, mid_x:] > 0.5) & (fh_2d[:, mid_x:] > 0.5)
        l_lum = float(out[fy0:fy1, fx0:fx0 + mid_x][lm_mask].mean()) if np.any(lm_mask) else 0.0
        r_lum = float(out[fy0:fy1, fx0 + mid_x:fx1][rm_mask].mean()) if np.any(rm_mask) else 0.0
        return out, {
            "detected": True,
            "triangles": len(self.triangles),
            "min_cast_shadow_vis": round(float(cast_vis[valid > 0.5].min()), 4) if np.any(valid > 0.5) else 1.0,
            "left_mean_lum": round(l_lum, 2),
            "right_mean_lum": round(r_lum, 2),
            "lr_delta": round(l_lum - r_lum, 2),
            "face_box": [fx0, fy0, fx1, fy1],
        }


def relight_lecturer_foreground_3d(
    fg_bgr: np.ndarray,
    alpha: np.ndarray,
    *,
    room_ambient_bgr: np.ndarray,
    room_exposure: float = 0.92,
    screen_edge_bgr: np.ndarray,
    screen_luminance: float = 0.5,
    screen_side: str = "left",
    rim_strength: float = 0.42,
    bounce_strength: float = 0.22,
    key_top_boost: float = 0.06,
    face_relighter: Optional[Face3DRelighter] = None,
    light_dir_3d: Optional[np.ndarray] = None,
    shadow_strength: float = 0.46,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Combine existing 2D silhouette relighting with optional 3D facial normal & cast shadows."""
    base = relight_lecturer_foreground(
        fg_bgr, alpha,
        room_ambient_bgr=room_ambient_bgr,
        room_exposure=room_exposure,
        screen_edge_bgr=screen_edge_bgr,
        screen_luminance=screen_luminance,
        screen_side=screen_side,
        rim_strength=rim_strength,
        bounce_strength=bounce_strength,
        key_top_boost=key_top_boost,
    )
    if face_relighter is None:
        return base, {"detected": False}
    ldir = light_dir_3d if light_dir_3d is not None else _make_light_dir(-45.0 if screen_side == "left" else 45.0, 22.0)
    return face_relighter.apply(
        base, alpha,
        light_dir_3d=ldir,
        key_color_bgr=screen_edge_bgr,
        shadow_strength=shadow_strength,
    )
