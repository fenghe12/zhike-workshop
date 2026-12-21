"""Semantic-coordinate-driven HOI handheld laser pointer, gaze redirection,
and synchronized slide laser red-dot alignment module (prototype v1).

Adapts directly to SmartCourse 1920x1080 lecture-hall fullbody stage geometry
and stage_split dual-pane layouts. Pure CPU execution using MediaPipe Pose,
Hands, and 2x-cropped FaceMesh (478 landmarks with iris refinement).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np


# MediaPipe FaceMesh eye contour indices (468 + 10 iris)
LEFT_EYE_CONTOUR = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
RIGHT_EYE_CONTOUR = [362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398]
FACE_OVAL_IDX = [
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
]
LEFT_IRIS_IDX = [468, 469, 470, 471, 472]
RIGHT_IRIS_IDX = [473, 474, 475, 476, 477]

# MediaPipe Hands landmark index groups for natural grip + occlusion mask
THUMB_CHAIN = [1, 2, 3, 4]
INDEX_CHAIN = [5, 6, 7, 8]
MIDDLE_CHAIN = [9, 10, 11, 12]
RING_CHAIN = [13, 14, 15, 16]
PINKY_CHAIN = [17, 18, 19, 20]


def quintic_ease(tau: float) -> float:
    """Minimum-jerk quintic polynomial: zero velocity and acceleration at ends."""
    t = max(0.0, min(1.0, float(tau)))
    return t * t * t * (10.0 + t * (-15.0 + 6.0 * t))


def normalize_vec(v: np.ndarray, default: Tuple[float, float, float] = (-1.0, 0.0, 0.0)) -> np.ndarray:
    arr = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(arr))
    if n < 1e-8 or not math.isfinite(n):
        d = np.asarray(default, dtype=np.float64)
        return d / float(np.linalg.norm(d))
    return arr / n


def slerp_vec(v0: np.ndarray, v1: np.ndarray, t: float) -> np.ndarray:
    """Spherical linear interpolation between two 3D unit vectors."""
    u0 = normalize_vec(v0)
    u1 = normalize_vec(v1)
    tau = max(0.0, min(1.0, float(t)))
    dot = float(np.clip(np.dot(u0, u1), -1.0, 1.0))
    if dot > 0.9995:
        return normalize_vec((1.0 - tau) * u0 + tau * u1)
    if dot < -0.9995:
        # Pick deterministic perpendicular axis
        ref = np.array([0.0, 1.0, 0.0]) if abs(u0[1]) < 0.9 else np.array([0.0, 0.0, 1.0])
        axis = normalize_vec(np.cross(u0, ref))
        ang = math.pi * tau
        return normalize_vec(u0 * math.cos(ang) + axis * math.sin(ang))
    theta = math.acos(dot)
    sin_t = math.sin(theta)
    w0 = math.sin((1.0 - tau) * theta) / sin_t
    w1 = math.sin(tau * theta) / sin_t
    return normalize_vec(w0 * u0 + w1 * u1)


def solve_two_link_ik(
    shoulder: Sequence[float],
    wrist_target: Sequence[float],
    len_upper: float,
    len_fore: float,
    pole_vec: Sequence[float] = (0.0, -1.0, 0.25),
) -> Dict[str, np.ndarray]:
    """Analytical 3D 2-link arm inverse kinematics with downward pole constraint."""
    S = np.asarray(shoulder, dtype=np.float64)
    T = np.asarray(wrist_target, dtype=np.float64)
    l1 = max(1e-4, float(len_upper))
    l2 = max(1e-4, float(len_fore))

    delta = T - S
    dist = float(np.linalg.norm(delta))
    dir_st = normalize_vec(delta, (-1.0, 0.0, 0.0))

    min_reach = abs(l1 - l2) + 1e-3
    max_reach = l1 + l2 - 1e-3
    d_clamped = max(min_reach, min(max_reach, dist))
    W = S + dir_st * d_clamped

    cos_a = (l1 * l1 + d_clamped * d_clamped - l2 * l2) / (2.0 * l1 * d_clamped)
    cos_a = max(-1.0, min(1.0, cos_a))
    proj = l1 * cos_a
    height = math.sqrt(max(0.0, l1 * l1 - proj * proj))

    pole = np.asarray(pole_vec, dtype=np.float64)
    pole_perp = pole - float(np.dot(pole, dir_st)) * dir_st
    if float(np.linalg.norm(pole_perp)) < 1e-6:
        pole_perp = np.cross(dir_st, np.array([0.0, 0.0, 1.0]))
    pole_perp = normalize_vec(pole_perp, (0.0, -1.0, 0.0))

    E = S + dir_st * proj + pole_perp * height
    return {"shoulder": S, "elbow": E, "wrist": W, "clamped_dist": np.array(d_clamped)}


@dataclass
class StageScreenCalibrator:
    """Unified 2D-stage <-> 3D-virtual-meter calibration for podium & smart screen."""
    canvas_w: int = 1920
    canvas_h: int = 1080
    screen_rect: Tuple[int, int, int, int] = (118, 183, 1029, 563)
    # Exact lecturer compositing parameters matching temporal_video_matting.py (fullbody)
    avatar_src_w: int = 768
    avatar_src_h: int = 1344
    target_height: int = 910
    anchor_center_x: int = 1535
    y_bottom: int = 1030
    src_person_cx_ratio: float = 0.50
    # Virtual 3D podium coordinate system (meters; +X right, +Y up, +Z toward camera)
    screen_z_m: float = -0.35
    screen_w_m: float = 2.40
    screen_h_m: float = 1.35
    screen_left_x_m: float = -1.95
    screen_top_y_m: float = 1.78
    lecturer_z_m: float = 0.05

    @property
    def scale(self) -> float:
        return self.target_height / float(self.avatar_src_h)

    @property
    def avatar_x0(self) -> float:
        nw = self.avatar_src_w * self.scale
        return self.anchor_center_x - nw * self.src_person_cx_ratio

    @property
    def avatar_y0(self) -> float:
        nh = self.avatar_src_h * self.scale
        return self.y_bottom - nh

    def avatar_to_stage(self, ax: float, ay: float) -> Tuple[float, float]:
        s = self.scale
        return (self.avatar_x0 + ax * s, self.avatar_y0 + ay * s)

    def stage_to_avatar(self, sx: float, sy: float) -> Tuple[float, float]:
        s = self.scale
        return ((sx - self.avatar_x0) / s, (sy - self.avatar_y0) / s)

    def courseware_bbox_to_stage_bbox(
        self,
        cw_bbox: Sequence[float],
        crop_box: Tuple[int, int, int, int] = (32, 22, 1348, 965),
        cw_size: Tuple[int, int] = (1920, 1080),
    ) -> Tuple[float, float, float, float]:
        """Map a [x, y, w, h] box in 1920x1080 courseware video into stage pixels,
        accounting for temporal_video_matting.fit_slide_into_screen letterbox/pillarbox."""
        cx0, cy0, cx1, cy1 = map(float, crop_box)
        crop_w = cx1 - cx0
        crop_h = cy1 - cy0
        sx, sy, sw, sh = map(float, self.screen_rect)

        fit_scale = min(sw / crop_w, sh / crop_h)
        nw = crop_w * fit_scale
        nh = crop_h * fit_scale
        pad_x = (sw - nw) * 0.5
        pad_y = (sh - nh) * 0.5

        bx, by, bw, bh = map(float, cw_bbox)
        ox = sx + pad_x + (bx - cx0) * fit_scale
        oy = sy + pad_y + (by - cy0) * fit_scale
        ow = bw * fit_scale
        oh = bh * fit_scale
        # Clamp strictly within screen_rect
        x0 = max(sx + 2.0, min(sx + sw - 4.0, ox))
        y0 = max(sy + 2.0, min(sy + sh - 4.0, oy))
        x1 = max(x0 + 4.0, min(sx + sw - 2.0, ox + ow))
        y1 = max(y0 + 4.0, min(sy + sh - 2.0, oy + oh))
        return (x0, y0, x1 - x0, y1 - y0)

    def image_bbox_to_stage_bbox(
        self,
        img_bbox: Sequence[float],
        img_w: int,
        img_h: int,
    ) -> Tuple[float, float, float, float]:
        """Map a [x, y, w, h] box from a standalone image fitted with aspect ratio into screen_rect."""
        sx, sy, sw, sh = map(float, self.screen_rect)
        fit_scale = min(sw / float(img_w), sh / float(img_h))
        nw = img_w * fit_scale
        nh = img_h * fit_scale
        pad_x = (sw - nw) * 0.5
        pad_y = (sh - nh) * 0.5
        bx, by, bw, bh = map(float, img_bbox)
        ox = sx + pad_x + bx * fit_scale
        oy = sy + pad_y + by * fit_scale
        return (ox, oy, bw * fit_scale, bh * fit_scale)

    def stage_xy_to_3d_screen(self, u: float, v: float) -> np.ndarray:
        """Convert stage pixel (u, v) on the screen plane to 3D meters."""
        sx, sy, sw, sh = map(float, self.screen_rect)
        nx = (u - sx) / max(1.0, sw)
        ny = (v - sy) / max(1.0, sh)
        x_m = self.screen_left_x_m + nx * self.screen_w_m
        y_m = self.screen_top_y_m - ny * self.screen_h_m
        return np.array([x_m, y_m, self.screen_z_m], dtype=np.float64)

    def screen_3d_to_stage_xy(self, pt_m: np.ndarray) -> Tuple[float, float]:
        sx, sy, sw, sh = map(float, self.screen_rect)
        nx = (float(pt_m[0]) - self.screen_left_x_m) / self.screen_w_m
        ny = (self.screen_top_y_m - float(pt_m[1])) / self.screen_h_m
        return (sx + nx * sw, sy + ny * sh)

    def stage_person_xy_to_3d(self, u: float, v: float, z_offset: float = 0.0) -> np.ndarray:
        """Convert stage pixel on lecturer plane to virtual 3D meters using matched scale."""
        sx, sy, sw, sh = map(float, self.screen_rect)
        px_to_mx = self.screen_w_m / max(1.0, sw)
        px_to_my = self.screen_h_m / max(1.0, sh)
        x_m = self.screen_left_x_m + (u - sx) * px_to_mx
        y_m = self.screen_top_y_m - (v - sy) * px_to_my
        return np.array([x_m, y_m, self.lecturer_z_m + z_offset], dtype=np.float64)

    def compute_gaze_angles(self, eye_stage_xy: Sequence[float], target_stage_xy: Sequence[float]) -> Tuple[float, float]:
        """Compute desired (yaw_deg, pitch_deg) from eye midpoint to target screen point.
        Negative yaw = look left toward screen; positive pitch = look up."""
        E = self.stage_person_xy_to_3d(eye_stage_xy[0], eye_stage_xy[1], z_offset=0.06)
        P = self.stage_xy_to_3d_screen(target_stage_xy[0], target_stage_xy[1])
        g = normalize_vec(P - E)
        # Camera faces -Z from +Z; yaw is angle toward -X (negative = viewer's left)
        yaw_deg = math.degrees(math.atan2(g[0], max(0.25, abs(g[2]))))
        horiz = math.hypot(g[0], max(0.25, abs(g[2])))
        pitch_deg = math.degrees(math.atan2(g[1], horiz))
        # Clamp within natural presenter neck/eye comfort range
        yaw_deg = max(-36.0, min(18.0, yaw_deg * 0.55))
        pitch_deg = max(-20.0, min(20.0, pitch_deg * 0.85))
        return (yaw_deg, pitch_deg)

    def intersect_ray_with_screen(self, origin_3d: np.ndarray, dir_3d: np.ndarray) -> Tuple[float, float]:
        """Compute exact intersection of a 3D pointer ray with Z = screen_z_m plane."""
        d = normalize_vec(dir_3d)
        if abs(d[2]) < 1e-5:
            return (float(self.screen_rect[0] + self.screen_rect[2] * 0.5),
                    float(self.screen_rect[1] + self.screen_rect[3] * 0.5))
        t = (self.screen_z_m - float(origin_3d[2])) / float(d[2])
        if t < 0.0:
            t = abs(t)
        hit = origin_3d + t * d
        return self.screen_3d_to_stage_xy(hit)


@dataclass
class PointerCue:
    start_sec: float
    end_sec: float
    target_bbox_stage: Tuple[float, float, float, float]  # [x, y, w, h] in 1920x1080 stage coords
    action: str = "point_hold"  # "point_hold" | "formula_sweep" | "rest"
    label: str = ""
    accent_bgr: Tuple[int, int, int] = (48, 59, 255)  # vivid coral-red


class MinimumJerkPointerPlanner:
    """Generates smooth lead-lag trajectories for gaze, pointer aim, and laser dot."""

    def __init__(self, cues: Sequence[PointerCue], fps: float = 30.0) -> None:
        self.cues = sorted(
            [c for c in cues if c.action != "rest" and c.end_sec > c.start_sec],
            key=lambda c: c.start_sec,
        )
        self.fps = float(fps)

    def sample(self, t_sec: float) -> Dict[str, Any]:
        """Return target stage XY, blend weights for gaze/pointer/laser, and active cue."""
        best_state: Dict[str, Any] = {
            "active": False,
            "cue": None,
            "target_xy": None,
            "gaze_weight": 0.0,
            "pointer_weight": 0.0,
            "laser_alpha": 0.0,
            "audience_glance": 0.0,
            "box_alpha": 0.0,
            "sweep_progress": 0.0,
        }
        for cue in self.cues:
            lead_gaze = 0.45
            lead_ptr = 0.30
            trail = 0.42
            if t_sec < cue.start_sec - lead_gaze or t_sec > cue.end_sec + trail:
                continue

            bx, by, bw, bh = cue.target_bbox_stage
            cx = bx + bw * 0.5
            cy = by + bh * 0.5

            # Gaze leads pointer by 0.15s
            if t_sec < cue.start_sec - 0.12:
                gw = quintic_ease((t_sec - (cue.start_sec - lead_gaze)) / 0.33)
            elif t_sec <= cue.end_sec:
                gw = 1.0
            else:
                gw = 1.0 - quintic_ease((t_sec - cue.end_sec) / trail)

            # Pointer rises slightly after gaze starts
            if t_sec < cue.start_sec:
                pw = quintic_ease((t_sec - (cue.start_sec - lead_ptr)) / lead_ptr)
            elif t_sec <= cue.end_sec:
                pw = 1.0
            else:
                pw = 1.0 - quintic_ease((t_sec - cue.end_sec) / (trail * 0.90))

            # Laser fades in right as pointer locks onto target, fades out smoothly at end
            if t_sec < cue.start_sec - 0.08:
                la = 0.0
            elif t_sec < cue.start_sec + 0.08:
                la = quintic_ease((t_sec - (cue.start_sec - 0.08)) / 0.16)
            elif t_sec <= cue.end_sec - 0.08:
                la = 1.0
            elif t_sec <= cue.end_sec + 0.10:
                la = 1.0 - quintic_ease((t_sec - (cue.end_sec - 0.08)) / 0.18)
            else:
                la = 0.0

            # Box highlight fades gently
            if t_sec < cue.start_sec - 0.05:
                ba = 0.0
            elif t_sec < cue.start_sec + 0.15:
                ba = quintic_ease((t_sec - (cue.start_sec - 0.05)) / 0.20)
            elif t_sec <= cue.end_sec:
                ba = 1.0
            else:
                ba = 1.0 - quintic_ease((t_sec - cue.end_sec) / trail)

            # Natural target motion inside cue
            sweep_p = 0.0
            if cue.action == "formula_sweep":
                dur = max(0.2, cue.end_sec - cue.start_sec)
                tau = max(0.0, min(1.0, (t_sec - cue.start_sec) / dur))
                # Gentle eased sweep from left to right edge of formula box
                sweep_p = 0.85 * tau + 0.15 * quintic_ease(tau)
                tx = bx + bw * (0.04 + 0.92 * sweep_p)
                ty = cy + math.sin(tau * math.pi * 2.0) * min(3.0, bh * 0.05)
            else:
                # Subtle human holding tremor (tiny sinusoidal drift inside target center)
                tx = cx + math.sin(t_sec * 2.1) * min(4.0, bw * 0.03)
                ty = cy + math.cos(t_sec * 1.7) * min(2.5, bh * 0.04)

            # Brief natural glance back to camera halfway through holds >= 2.6s
            glance = 0.0
            dur = cue.end_sec - cue.start_sec
            if dur >= 2.6 and cue.action == "point_hold":
                mid = cue.start_sec + dur * 0.56
                half_w = 0.34
                if abs(t_sec - mid) < half_w:
                    u = 1.0 - abs(t_sec - mid) / half_w
                    glance = 0.68 * quintic_ease(u)

            score = max(gw, pw, la)
            if score >= max(best_state["gaze_weight"], best_state["pointer_weight"], best_state["laser_alpha"]):
                best_state = {
                    "active": True,
                    "cue": cue,
                    "target_xy": (tx, ty),
                    "gaze_weight": gw,
                    "pointer_weight": pw,
                    "laser_alpha": la,
                    "audience_glance": glance,
                    "box_alpha": ba,
                    "sweep_progress": sweep_p,
                }
        return best_state


class LecturerKinematicsTracker:
    """Tracks Pose + Hands + 2x-cropped FaceMesh (478 pts + irises) with EMA smoothing."""

    def __init__(self, track_hands: bool = False) -> None:
        import mediapipe as mp
        self._mp = mp
        self.track_hands = bool(track_hands)
        self.pose = mp.solutions.pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            min_detection_confidence=0.45,
            min_tracking_confidence=0.45,
        )
        self.hands = (
            mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=2,
                min_detection_confidence=0.35,
                min_tracking_confidence=0.35,
            )
            if self.track_hands
            else None
        )
        self.face_mesh = mp.solutions.face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.30,
            min_tracking_confidence=0.30,
        )
        self._ema_pose: Optional[np.ndarray] = None
        self._ema_hand: Optional[np.ndarray] = None
        self._ema_face: Optional[np.ndarray] = None
        self._last_hand_age: int = 999
        self._last_face_age: int = 999
        self.stats = {"frames": 0, "pose_ok": 0, "hand_ok": 0, "face_ok": 0}

    def close(self) -> None:
        for obj in (self.pose, self.hands, self.face_mesh):
            if obj is None:
                continue
            try:
                obj.close()
            except Exception:
                pass

    @staticmethod
    def _ema(prev: Optional[np.ndarray], cur: np.ndarray, alpha: float) -> np.ndarray:
        if prev is None or prev.shape != cur.shape:
            return cur.copy()
        return prev * (1.0 - alpha) + cur * alpha

    def process(self, bgr: np.ndarray) -> Dict[str, Any]:
        H, W = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        self.stats["frames"] += 1

        # 1. Pose landmarks in pixel coords (x, y, z_rel)
        pr = self.pose.process(rgb)
        if pr.pose_landmarks:
            arr = np.array(
                [[lm.x * W, lm.y * H, lm.z * W] for lm in pr.pose_landmarks.landmark],
                dtype=np.float32,
            )
            self._ema_pose = self._ema(self._ema_pose, arr, 0.48)
            self.stats["pose_ok"] += 1

        pose_pts = self._ema_pose
        # 2. Pick the lecturer's RIGHT hand (viewer's left side) only when prop tracking is enabled
        chosen_hand: Optional[np.ndarray] = None
        if self.hands is not None:
            hr = self.hands.process(rgb)
            if hr.multi_hand_landmarks:
                r_wrist_ref = pose_pts[16, :2] if pose_pts is not None else np.array([W * 0.35, H * 0.45])
                best_d = 1e9
                for hlm in hr.multi_hand_landmarks:
                    pts = np.array([[lm.x * W, lm.y * H, lm.z * W] for lm in hlm.landmark], dtype=np.float32)
                    d = float(np.linalg.norm(pts[0, :2] - r_wrist_ref))
                    if pose_pts is not None and pts[0, 0] > pose_pts[11, 0] + 40.0:
                        continue
                    if d < best_d:
                        best_d = d
                        chosen_hand = pts
                if chosen_hand is not None and best_d < 220.0:
                    self._ema_hand = self._ema(self._ema_hand, chosen_hand, 0.45)
                    self._last_hand_age = 0
                    self.stats["hand_ok"] += 1
                else:
                    chosen_hand = None

            if chosen_hand is None:
                self._last_hand_age += 1
                if self._ema_hand is not None and pose_pts is not None and self._last_hand_age <= 12:
                    shift = pose_pts[16, :2] - self._ema_hand[0, :2]
                    shifted = self._ema_hand.copy()
                    shifted[:, :2] += shift * 0.85
                    self._ema_hand = shifted

        # 3. 2x-upscaled cropped FaceMesh (critical for reliable 478-pt iris detection on 768x1344)
        face_pts: Optional[np.ndarray] = None
        if pose_pts is not None:
            nx, ny = int(round(pose_pts[0, 0])), int(round(pose_pts[0, 1]))
            x0, y0 = max(0, nx - 160), max(0, ny - 180)
            x1, y1 = min(W, nx + 160), min(H, ny + 160)
            if x1 - x0 >= 80 and y1 - y0 >= 80:
                roi = rgb[y0:y1, x0:x1]
                crop_2x = cv2.resize(roi, (0, 0), fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
                fr = self.face_mesh.process(crop_2x)
                if fr.multi_face_landmarks:
                    fl = fr.multi_face_landmarks[0].landmark
                    cw, ch = float(x1 - x0), float(y1 - y0)
                    f_arr = np.array(
                        [[x0 + lm.x * cw, y0 + lm.y * ch, lm.z * cw] for lm in fl],
                        dtype=np.float32,
                    )
                    self._ema_face = self._ema(self._ema_face, f_arr, 0.55)
                    self._last_face_age = 0
                    self.stats["face_ok"] += 1
                    face_pts = self._ema_face
        if face_pts is None:
            self._last_face_age += 1
            if self._ema_face is not None and self._last_face_age <= 10:
                face_pts = self._ema_face

        return {
            "pose": pose_pts,
            "hand": self._ema_hand if (self._ema_hand is not None and self._last_hand_age <= 12) else None,
            "hand_is_fresh": chosen_hand is not None,
            "face": face_pts,
        }


def _warp_eye_iris(
    img: np.ndarray,
    eye_pts: np.ndarray,
    iris_center: np.ndarray,
    dx_px: float,
    dy_px: float,
) -> None:
    """Smooth interior cv2.remap shifting iris strictly inside the eye contour."""
    H, W = img.shape[:2]
    dx = max(-4.0, min(4.0, float(dx_px)))
    dy = max(-2.6, min(2.6, float(dy_px)))
    if abs(dx) < 0.08 and abs(dy) < 0.08:
        return

    x_min = max(2, int(np.floor(eye_pts[:, 0].min())) - 3)
    x_max = min(W - 2, int(np.ceil(eye_pts[:, 0].max())) + 3)
    y_min = max(2, int(np.floor(eye_pts[:, 1].min())) - 3)
    y_max = min(H - 2, int(np.ceil(eye_pts[:, 1].max())) + 3)
    rw, rh = x_max - x_min, y_max - y_min
    if rw < 10 or rh < 6:
        return

    local_poly = np.round(eye_pts - np.array([x_min, y_min])).astype(np.int32)
    mask = np.zeros((rh, rw), dtype=np.uint8)
    cv2.fillPoly(mask, [local_poly], 255)
    # Distance from eyelid border -> 0 at contour, 1 deep inside eye
    dist = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
    dmax = float(dist.max())
    if dmax < 1.5:
        return
    # Extra localized Gaussian weight around iris so corners of eyelids never pinch
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    icx = float(iris_center[0] - x_min)
    icy = float(iris_center[1] - y_min)
    rx = max(4.0, rw * 0.38)
    ry = max(3.0, rh * 0.55)
    g_iris = np.exp(-0.5 * (((xx - icx) / rx) ** 2 + ((yy - icy) / ry) ** 2))
    border_w = np.clip(dist / max(2.2, dmax * 0.65), 0.0, 1.0) ** 1.35
    w = (border_w * (0.45 + 0.55 * g_iris)).astype(np.float32)

    map_x = xx - dx * w
    map_y = yy - dy * w
    roi = img[y_min:y_max, x_min:x_max]
    warped = cv2.remap(roi, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
    # Only blend strictly inside eye mask
    m_f = (mask.astype(np.float32) / 255.0)[:, :, None]
    roi[:] = np.clip(roi.astype(np.float32) * (1.0 - m_f) + warped.astype(np.float32) * m_f, 0, 255).astype(np.uint8)


def apply_gaze_and_micro_head_redirect(
    fg_bgr: np.ndarray,
    alpha: np.ndarray,
    face_pts: Optional[np.ndarray],
    yaw_deg: float,
    pitch_deg: float,
    blend_weight: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Apply subtle natural head micro-turn and continuous interior iris redirection.
    Operates strictly on lecturer foreground & alpha BEFORE stage compositing."""
    bw = max(0.0, min(1.0, float(blend_weight)))
    if face_pts is None or len(face_pts) < 478 or bw < 0.02:
        return fg_bgr, alpha

    # Split total target gaze: 60% subtle head micro-turn, 40% iris shift
    head_yaw = yaw_deg * bw * 0.60
    head_pitch = pitch_deg * bw * 0.60
    eye_yaw = yaw_deg * bw * 0.40
    eye_pitch = pitch_deg * bw * 0.40

    out_bgr = fg_bgr.copy()
    out_al = alpha

    # 1. Subtle Gaussian-feathered micro-head displacement around face ROI (no silhouette tearing)
    shift_x = max(-7.5, min(7.5, head_yaw * 0.30))
    shift_y = max(-5.0, min(5.0, -head_pitch * 0.28))
    if abs(shift_x) >= 0.12 or abs(shift_y) >= 0.12:
        H, W = out_bgr.shape[:2]
        oval = face_pts[FACE_OVAL_IDX, :2]
        fcx = float(oval[:, 0].mean())
        fcy = float(oval[:, 1].mean())
        fw = float(oval[:, 0].max() - oval[:, 0].min())
        fh = float(oval[:, 1].max() - oval[:, 1].min())
        pad_x, pad_y = max(32.0, fw * 0.55), max(38.0, fh * 0.55)
        x0 = max(0, int(fcx - fw * 0.5 - pad_x))
        x1 = min(W, int(fcx + fw * 0.5 + pad_x))
        y0 = max(0, int(fcy - fh * 0.5 - pad_y))
        y1 = min(H, int(fcy + fh * 0.5 + pad_y))
        rw, rh = x1 - x0, y1 - y0
        if rw > 40 and rh > 40:
            yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
            dx0 = (xx - (fcx - x0)) / max(24.0, fw * 0.68)
            dy0 = (yy - (fcy - y0)) / max(28.0, fh * 0.72)
            w_g = np.exp(-0.5 * (dx0 * dx0 + dy0 * dy0)).astype(np.float32)
            # Zero out outer border cleanly
            w_g = np.clip((w_g - 0.08) / 0.92, 0.0, 1.0)
            # Mild rotational cue for left/right pitch feel + directional shift
            map_x = xx - shift_x * w_g
            map_y = yy - shift_y * w_g
            roi = out_bgr[y0:y1, x0:x1]
            out_bgr[y0:y1, x0:x1] = cv2.remap(
                roi, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
            )
            # Keep foreground alpha aligned lightly so forehead/cheek contour stays clean
            al_roi = out_al[y0:y1, x0:x1]
            al_warped = cv2.remap(
                al_roi, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
            )
            # Wait: only apply small alpha shift inside hair/head to avoid neck edge jitter
            al_new = out_al.copy()
            al_new[y0:y1, x0:x1] = al_roi * 0.5 + al_warped * 0.5
            out_al = al_new

    # 2. Continuous interior iris redirection inside left & right eye contours
    # Negative eye_yaw means looking left (viewer's left -> negative dx_px)
    # Positive eye_pitch means looking up (-> negative dy_px)
    dx_iris = eye_yaw * 0.32
    dy_iris = -eye_pitch * 0.24
    # Account for small head shift applied above
    shift_off = np.array([shift_x, shift_y], dtype=np.float32)
    for contour_idx, iris_idx in ((LEFT_EYE_CONTOUR, LEFT_IRIS_IDX), (RIGHT_EYE_CONTOUR, RIGHT_IRIS_IDX)):
        ep = face_pts[contour_idx, :2] + shift_off * 0.92
        ic = face_pts[iris_idx[0], :2] + shift_off * 0.92
        _warp_eye_iris(out_bgr, ep, ic, dx_iris, dy_iris)

    return out_bgr, out_al


def _build_hand_occlusion_mask(
    hand_avatar_pts: np.ndarray,
    cal: StageScreenCalibrator,
    canvas_shape: Tuple[int, int],
) -> np.ndarray:
    """Build a soft finger-wrap foreground mask in 1080p stage coords so real
    thumb & index/middle fingers visually wrap OVER the presenter pen grip."""
    H, W = canvas_shape
    mask = np.zeros((H, W), dtype=np.uint8)
    pts_s = np.array([cal.avatar_to_stage(p[0], p[1]) for p in hand_avatar_pts], dtype=np.float32)

    # Thick capsules along thumb (distal) + index/middle/ring proximal-to-tip segments
    hand_scale = max(14.0, float(np.linalg.norm(pts_s[9] - pts_s[0])))
    t_thumb = max(5, int(round(hand_scale * 0.17)))
    t_finger = max(4, int(round(hand_scale * 0.135)))

    for chain, thick in (
        ([2, 3, 4], t_thumb),
        ([6, 7, 8], t_finger),
        ([10, 11, 12], t_finger),
        ([14, 15], max(4, t_finger - 1)),
    ):
        for i in range(len(chain) - 1):
            p0 = tuple(np.round(pts_s[chain[i]]).astype(np.int32))
            p1 = tuple(np.round(pts_s[chain[i + 1]]).astype(np.int32))
            cv2.line(mask, p0, p1, 255, thickness=thick, lineType=cv2.LINE_AA)
            cv2.circle(mask, p1, max(2, thick // 2), 255, -1, lineType=cv2.LINE_AA)

    soft = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (0, 0), sigmaX=1.35, sigmaY=1.35)
    return np.clip(soft, 0.0, 1.0)


def _draw_telescopic_laser_pen(
    canvas_bgr: np.ndarray,
    butt_xy: Tuple[float, float],
    tip_xy: Tuple[float, float],
    screen_edge_bgr: np.ndarray,
    laser_alpha: float,
    pen_opacity: float = 1.0,
) -> None:
    """Draw a sleek matte-black & brushed-silver presenter laser pointer using a
    4x supersampled RGBA layer with smooth cylindrical shading and zero stair-stepping."""
    pa = max(0.0, min(1.0, float(pen_opacity)))
    if pa <= 0.03:
        return
    H, W = canvas_bgr.shape[:2]
    p0 = np.asarray(butt_xy, dtype=np.float64)
    p1 = np.asarray(tip_xy, dtype=np.float64)
    vec = p1 - p0
    length = float(np.linalg.norm(vec))
    if length < 12.0:
        return
    u = vec / length
    n = np.array([-u[1], u[0]], dtype=np.float64)
    if n[1] > 0:
        n = -n

    pad = 28
    x0 = max(0, int(min(p0[0], p1[0])) - pad)
    x1 = min(W, int(max(p0[0], p1[0])) + pad)
    y0 = max(0, int(min(p0[1], p1[1])) - pad)
    y1 = min(H, int(max(p0[1], p1[1])) + pad)
    rw, rh = x1 - x0, y1 - y0
    if rw <= 4 or rh <= 4:
        return

    # Build 4x supersampled local canvas for ultra-clean antialiasing
    ss = 4
    sw, sh = rw * ss, rh * ss
    q0 = (p0 - np.array([x0, y0])) * ss
    q1 = (p1 - np.array([x0, y0])) * ss
    slen = length * ss

    def _poly_capsule(a: np.ndarray, b: np.ndarray, r0: float, r1: float) -> np.ndarray:
        return np.round(np.array([a + n * r0, b + n * r1, b - n * r1, a - n * r0])).astype(np.int32)

    pen_rgb = np.zeros((sh, sw, 3), dtype=np.float32)
    pen_a = np.zeros((sh, sw), dtype=np.float32)

    def _draw_cyl(a: np.ndarray, b: np.ndarray, r0: float, r1: float, base_bgr: Tuple[float, float, float], spec_bgr: Tuple[float, float, float], spec_w: float = 0.28) -> None:
        m = np.zeros((sh, sw), dtype=np.uint8)
        poly = _poly_capsule(a, b, r0, r1)
        cv2.fillConvexPoly(m, poly, 255, cv2.LINE_AA)
        cv2.circle(m, tuple(np.round(a).astype(int)), max(1, int(round(r0))), 255, -1, cv2.LINE_AA)
        cv2.circle(m, tuple(np.round(b).astype(int)), max(1, int(round(r1))), 255, -1, cv2.LINE_AA)
        mf = m.astype(np.float32) / 255.0
        # Cylindrical Lambert + soft ridge highlight along normal direction
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        ab = b - a
        ab2 = float(np.dot(ab, ab)) + 1e-6
        t = np.clip(((xx - a[0]) * ab[0] + (yy - a[1]) * ab[1]) / ab2, 0.0, 1.0)
        cx_l = a[0] + t * ab[0]
        cy_l = a[1] + t * ab[1]
        rad_t = r0 + t * (r1 - r0)
        # Signed normalized offset across cylinder [-1, +1] (+1 toward top rim n)
        sn = np.clip(((xx - cx_l) * n[0] + (yy - cy_l) * n[1]) / np.maximum(1.0, rad_t), -1.0, 1.0)
        shade = 0.55 + 0.45 * np.clip(sn * 0.8 + 0.35, 0.0, 1.0)
        spec = np.exp(-((sn - 0.38) / spec_w) ** 2)
        base = np.array(base_bgr, dtype=np.float32)
        spec_c = np.array(spec_bgr, dtype=np.float32)
        col = base[None, None, :] * shade[:, :, None] + spec_c[None, None, :] * (spec[:, :, None] * 0.55)
        # Composite onto supersampled pen layer
        nonz = mf > 0.004
        if np.any(nonz):
            for c in range(3):
                pen_rgb[:, :, c] = np.where(nonz, col[:, :, c] * mf + pen_rgb[:, :, c] * (1.0 - mf), pen_rgb[:, :, c])
            pen_a[:] = np.maximum(pen_a, mf)

    # Segment 1: Matte anodized charcoal handle (0% .. 43%)
    g_end = q0 + u * (slen * 0.43)
    rim_tint = np.clip(0.32 * screen_edge_bgr.astype(np.float32) + np.array([110, 114, 124], np.float32), 0, 255)
    _draw_cyl(q0, g_end, 4.6 * ss, 4.4 * ss, (42, 44, 52), tuple(float(v) for v in rim_tint), spec_w=0.40)

    # Soft indicator button on top of handle
    btn = q0 + u * (slen * 0.28) + n * (1.9 * ss)
    btn_col = (80, 90, 235) if laser_alpha > 0.2 else (130, 136, 146)
    cv2.circle(pen_rgb, tuple(np.round(btn).astype(int)), int(round(1.6 * ss)), btn_col, -1, cv2.LINE_AA)

    # Segment 2: Brushed silver telescopic shaft (43% .. 90%)
    mid_end = q0 + u * (slen * 0.68)
    tip_col = q0 + u * (slen * 0.90)
    spec_silver = np.clip(0.22 * screen_edge_bgr.astype(np.float32) + np.array([215, 218, 224], np.float32), 0, 255)
    _draw_cyl(g_end, mid_end, 3.3 * ss, 3.0 * ss, (158, 164, 174), tuple(float(v) for v in spec_silver), spec_w=0.34)
    _draw_cyl(mid_end, tip_col, 2.35 * ss, 2.05 * ss, (176, 182, 192), tuple(float(v) for v in spec_silver), spec_w=0.34)
    # Metallic collar rings
    _draw_cyl(g_end - u * (1.8 * ss), g_end + u * (1.8 * ss), 4.7 * ss, 4.4 * ss, (186, 192, 200), (240, 244, 248), spec_w=0.45)

    # Segment 3: Precision dark emitter tip (90% .. 100%)
    _draw_cyl(tip_col, q1, 2.7 * ss, 2.2 * ss, (36, 38, 44), (160, 164, 172), spec_w=0.36)

    # Downsample cleanly with INTER_AREA (zero stair-stepping!)
    pen_rgb_dn = np.clip(cv2.resize(pen_rgb, (rw, rh), interpolation=cv2.INTER_AREA), 0, 255)
    pen_a_dn = np.clip(cv2.resize(pen_a, (rw, rh), interpolation=cv2.INTER_AREA), 0.0, 1.0) * pa

    # Soft cast shadow beneath pen body
    sh_mask = np.zeros((rh, rw), dtype=np.float32)
    cv2.line(
        sh_mask,
        (int(round((p0[0] - x0) + 1.5)), int(round((p0[1] - y0) + 4.5))),
        (int(round((p1[0] - x0) + 1.5)), int(round((p1[1] - y0) + 4.5))),
        0.24 * pa,
        thickness=7,
        lineType=cv2.LINE_AA,
    )
    sh_mask = cv2.GaussianBlur(sh_mask, (0, 0), sigmaX=2.4, sigmaY=2.4)
    roi = canvas_bgr[y0:y1, x0:x1].astype(np.float32)
    roi *= (1.0 - sh_mask[:, :, None])
    a3 = pen_a_dn[:, :, None]
    roi = roi * (1.0 - a3) + pen_rgb_dn * a3

    # Subtle glowing red emitter lens right at tip when active
    if laser_alpha > 0.03 and pa > 0.1:
        tx, ty = int(round(p1[0] - x0)), int(round(p1[1] - y0))
        glow = np.zeros((rh, rw), dtype=np.float32)
        cv2.circle(glow, (tx, ty), 3, float(laser_alpha * pa), -1, cv2.LINE_AA)
        glow_b = cv2.GaussianBlur(glow, (0, 0), sigmaX=4.6, sigmaY=4.6)
        roi[:, :, 2] = np.clip(roi[:, :, 2] + glow_b * 235.0, 0, 255)
        roi[:, :, 1] = np.clip(roi[:, :, 1] + glow_b * 68.0, 0, 255)
        roi[:, :, 0] = np.clip(roi[:, :, 0] + glow_b * 68.0, 0, 255)
        cv2.circle(roi, (tx, ty), 2, (238, 238, 255), -1, cv2.LINE_AA)

    canvas_bgr[y0:y1, x0:x1] = np.clip(roi, 0, 255).astype(np.uint8)


def _draw_laser_beam_and_dot(
    canvas_bgr: np.ndarray,
    tip_xy: Tuple[float, float],
    hit_xy: Tuple[float, float],
    intensity: float,
    trail_pts: Sequence[Tuple[float, float]],
    draw_air_beam: bool = False,
) -> None:
    """Render a crisp glowing red laser dot (with adaptive dark-crimson ring on bright
    white/gray slides) and smooth motion trail; optional subtle air beam disabled by default."""
    la = max(0.0, min(1.0, float(intensity)))
    if la <= 0.02:
        return
    H, W = canvas_bgr.shape[:2]

    # 1. Optional subtle tapered beam (disabled by default in bright classroom mode)
    overlay = None
    if draw_air_beam:
        p0 = (int(round(tip_xy[0])), int(round(tip_xy[1])))
        p1 = (int(round(hit_xy[0])), int(round(hit_xy[1])))
        beam_mask = np.zeros((H, W), dtype=np.float32)
        cv2.line(beam_mask, p0, p1, 1.0, thickness=2, lineType=cv2.LINE_AA)
        bx0, bx1 = max(0, min(p0[0], p1[0]) - 16), min(W, max(p0[0], p1[0]) + 16)
        by0, by1 = max(0, min(p0[1], p1[1]) - 16), min(H, max(p0[1], p1[1]) + 16)
        if bx1 > bx0 and by1 > by0:
            b_crop = beam_mask[by0:by1, bx0:bx1]
            yy, xx = np.mgrid[by0:by1, bx0:bx1].astype(np.float32)
            dx, dy = float(p1[0] - p0[0]), float(p1[1] - p0[1])
            l2 = dx * dx + dy * dy + 1e-6
            proj = np.clip(((xx - p0[0]) * dx + (yy - p0[1]) * dy) / l2, 0.0, 1.0)
            atten = 0.28 + 0.34 * ((1.0 - proj) ** 2.2) + 0.18 * (proj ** 3.0)
            b_halo = cv2.GaussianBlur(b_crop, (0, 0), sigmaX=3.2, sigmaY=3.2) * atten * la * 0.42
            b_core = b_crop * atten * la * 0.55
            roi = canvas_bgr[by0:by1, bx0:bx1].astype(np.float32)
            roi[:, :, 2] = np.clip(roi[:, :, 2] + (b_halo * 255.0 + b_core * 255.0), 0, 255)
            roi[:, :, 1] = np.clip(roi[:, :, 1] + (b_halo * 50.0 + b_core * 120.0), 0, 255)
            roi[:, :, 0] = np.clip(roi[:, :, 0] + (b_halo * 45.0 + b_core * 110.0), 0, 255)
            canvas_bgr[by0:by1, bx0:bx1] = roi.astype(np.uint8)

    # 2. Smooth motion trail on slide plane
    if len(trail_pts) >= 2:
        tr_list = list(trail_pts)
        for i in range(1, len(tr_list)):
            a = (i / float(len(tr_list))) ** 1.8 * 0.45 * la
            q0 = (int(round(tr_list[i - 1][0])), int(round(tr_list[i - 1][1])))
            q1 = (int(round(tr_list[i][0])), int(round(tr_list[i][1])))
            if q0 == q1:
                continue
            ov = canvas_bgr.copy()
            cv2.line(ov, q0, q1, (55, 65, 255), thickness=max(1, int(round(1 + 2.5 * i / len(tr_list)))), lineType=cv2.LINE_AA)
            cv2.addWeighted(ov, a, canvas_bgr, 1.0 - a, 0, canvas_bgr)

    # 3. Crisp bright laser spot at exact ray-plane intersection
    # On bright light-gray/white scan paper, lay a soft dark-crimson ring first so dot pops clearly.
    hx, hy = int(round(hit_xy[0])), int(round(hit_xy[1]))
    rad = 42
    rx0, rx1 = max(0, hx - rad), min(W, hx + rad)
    ry0, ry1 = max(0, hy - rad), min(H, hy + rad)
    if rx1 > rx0 and ry1 > ry0:
        px0, px1 = max(0, hx - 8), min(W, hx + 8)
        py0, py1 = max(0, hy - 8), min(H, hy + 8)
        local_luma = float(np.mean(canvas_bgr[py0:py1, px0:px1])) if (px1 > px0 and py1 > py0) else 120.0
        yy, xx = np.mgrid[ry0:ry1, rx0:rx1].astype(np.float32)
        d2 = (xx - hit_xy[0]) ** 2 + (yy - hit_xy[1]) ** 2
        roi = canvas_bgr[ry0:ry1, rx0:rx1].astype(np.float32)
        if local_luma > 165.0:
            ring_w = (np.exp(-d2 / (2.0 * 9.5 * 9.5)) - 0.65 * np.exp(-d2 / (2.0 * 3.2 * 3.2)))
            ring_w = np.clip(ring_w, 0.0, 1.0) * 0.68 * la
            dark_tint = np.array([0.28, 0.25, 0.92], dtype=np.float32)
            roi = roi * (1.0 - ring_w[:, :, None]) + (roi * dark_tint[None, None, :]) * ring_w[:, :, None]
        outer = np.exp(-d2 / (2.0 * 14.5 * 14.5)) * 0.55 * la
        mid = np.exp(-d2 / (2.0 * 6.0 * 6.0)) * 0.85 * la
        core = np.exp(-d2 / (2.0 * 2.8 * 2.8)) * 1.0 * la
        roi[:, :, 2] = np.clip(roi[:, :, 2] + outer * 230.0 + mid * 255.0 + core * 255.0, 0, 255)
        roi[:, :, 1] = np.clip(roi[:, :, 1] + outer * 28.0 + mid * 72.0 + core * 245.0, 0, 255)
        roi[:, :, 0] = np.clip(roi[:, :, 0] + outer * 22.0 + mid * 60.0 + core * 240.0, 0, 255)
        canvas_bgr[ry0:ry1, rx0:rx1] = roi.astype(np.uint8)
    del overlay


def _draw_target_emphasis_box(
    canvas_bgr: np.ndarray,
    bbox: Sequence[float],
    alpha: float,
    accent_bgr: Tuple[int, int, int] = (48, 59, 255),
    is_sweep: bool = False,
    sweep_progress: float = 0.0,
) -> None:
    """Clean corner-bracket target highlight / progressive formula underline on screen."""
    a = max(0.0, min(1.0, float(alpha)))
    if a <= 0.02:
        return
    x, y, w, h = [int(round(v)) for v in bbox]
    x0, y0, x1, y1 = x - 6, y - 4, x + w + 6, y + h + 4
    ov = canvas_bgr.copy()
    if is_sweep:
        # Subtle glow band + progressive underline matching formula sweep
        cv2.rectangle(ov, (x0, y0), (x1, y1), accent_bgr, 1, cv2.LINE_AA)
        fill_ov = canvas_bgr.copy()
        sx1 = int(round(x0 + (x1 - x0) * max(0.05, min(1.0, sweep_progress))))
        cv2.rectangle(fill_ov, (x0, y0), (sx1, y1), accent_bgr, -1)
        cv2.addWeighted(fill_ov, 0.10 * a, canvas_bgr, 1.0 - 0.10 * a, 0, canvas_bgr)
        cv2.line(ov, (x0, y1 + 3), (sx1, y1 + 3), accent_bgr, 4, cv2.LINE_AA)
    else:
        fill_ov = canvas_bgr.copy()
        cv2.rectangle(fill_ov, (x0, y0), (x1, y1), accent_bgr, -1)
        cv2.addWeighted(fill_ov, 0.08 * a, canvas_bgr, 1.0 - 0.08 * a, 0, canvas_bgr)
        # Crisp L-shaped corner brackets (clean academic presenter look)
        cl = max(14, min(28, int(min(w, h) * 0.34)))
        for cx, cy, dx, dy in (
            (x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)
        ):
            cv2.line(ov, (cx, cy), (cx + dx * cl, cy), accent_bgr, 3, cv2.LINE_AA)
            cv2.line(ov, (cx, cy), (cx, cy + dy * cl), accent_bgr, 3, cv2.LINE_AA)
    cv2.addWeighted(ov, 0.85 * a, canvas_bgr, 1.0 - 0.85 * a, 0, canvas_bgr)


def render_cjk_subtitle_pill(
    frame_bgr: np.ndarray,
    text: str,
    font_path: str = "/root/fh2/smartcourse/system/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    center_x: int = 640,
    y_bottom: int = 1044,
    font_size: int = 30,
) -> np.ndarray:
    """Crisp NotoSansCJK subtitle bar avoiding OpenCV/tofu glyph failures."""
    if not text or not text.strip():
        return frame_bgr
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype(font_path, font_size)
    except Exception:
        return frame_bgr
    dummy = Image.new("RGBA", (8, 8))
    dr = ImageDraw.Draw(dummy)
    bbox = dr.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 26, 12
    pw, ph = tw + pad_x * 2, th + pad_y * 2
    pill = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle((0, 0, pw - 1, ph - 1), radius=14, fill=(14, 24, 38, 206), outline=(255, 255, 255, 42), width=1)
    pd.text((pad_x - bbox[0], pad_y - bbox[1]), text, font=font, fill=(248, 250, 252, 255))
    arr = np.array(pill)

    H, W = frame_bgr.shape[:2]
    x0 = max(16, min(W - pw - 16, int(round(center_x - pw * 0.5))))
    y0 = max(16, min(H - ph - 12, int(round(y_bottom - ph))))
    out = frame_bgr
    roi = out[y0 : y0 + ph, x0 : x0 + pw].astype(np.float32)
    a = arr[:, :, 3:4].astype(np.float32) / 255.0
    rgb_bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    out[y0 : y0 + ph, x0 : x0 + pw] = np.clip(roi * (1.0 - a) + rgb_bgr * a, 0, 255).astype(np.uint8)
    return out


class HOIPointerCompositor:
    """Renders end-to-end semantic-aligned 1080p stage videos with handheld laser
    pointer, finger occlusion, gaze micro-redirection, and exact ray-plane red dot."""

    def __init__(
        self,
        calibrator: StageScreenCalibrator,
        *,
        draw_2d_prop: bool = False,
        draw_air_beam: bool = False,
    ) -> None:
        self.cal = calibrator
        self.draw_2d_prop = bool(draw_2d_prop)
        self.draw_air_beam = bool(draw_air_beam)
        self.prev_dir_3d: Optional[np.ndarray] = None
        self.prev_hit_xy: Optional[Tuple[float, float]] = None
        self.trail: List[Tuple[float, float]] = []

    def reset(self) -> None:
        self.prev_dir_3d = None
        self.prev_hit_xy = None
        self.trail.clear()

    def compose_frame(
        self,
        *,
        stage_bg: np.ndarray,
        screen_img: np.ndarray,
        fg_bgr: np.ndarray,
        alpha: np.ndarray,
        kin: Dict[str, Any],
        plan: Dict[str, Any],
        frame_idx: int,
        subtitle_text: str = "",
        cjk_font_path: str = "/root/fh2/smartcourse/system/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Compose a single 1920x1080 stage frame with 4-way semantic alignment."""
        from app.stage_relighting import sample_screen_edge_color
        from app.temporal_video_matting import _overlay_matted_person

        cal = self.cal
        sx, sy, sw, sh = cal.screen_rect
        stage = stage_bg.copy()
        screen_fit = screen_img if screen_img.shape[:2] == (sh, sw) else cv2.resize(screen_img, (sw, sh), interpolation=cv2.INTER_AREA)
        stage[sy : sy + sh, sx : sx + sw] = screen_fit

        edge_bgr, _edge_lum = sample_screen_edge_color(screen_fit, edge_fraction=0.24)

        pose_pts = kin.get("pose")
        hand_pts = kin.get("hand")
        face_pts = kin.get("face")

        # Determine eye midpoint & hand grip point in stage coords
        if face_pts is not None and len(face_pts) >= 478:
            eye_av = 0.5 * (face_pts[468, :2] + face_pts[473, :2])
        elif pose_pts is not None:
            eye_av = pose_pts[0, :2]
        else:
            eye_av = np.array([cal.avatar_src_w * 0.5, cal.avatar_src_h * 0.18], dtype=np.float32)
        eye_stage = cal.avatar_to_stage(float(eye_av[0]), float(eye_av[1]))

        if hand_pts is not None:
            # Real palm grip center: between wrist, index MCP, and middle MCP
            grip_av = 0.28 * hand_pts[0, :2] + 0.36 * hand_pts[5, :2] + 0.36 * hand_pts[9, :2]
            palm_vec = hand_pts[9, :2] - hand_pts[0, :2]
            palm_up = normalize_vec(np.array([palm_vec[0], palm_vec[1], 0.0]))
        elif pose_pts is not None:
            # Fallback to right wrist + tiny offset toward right index
            grip_av = 0.65 * pose_pts[16, :2] + 0.35 * pose_pts[20, :2]
            palm_up = normalize_vec(np.array([-0.8, -0.5, 0.0]))
        else:
            grip_av = np.array([cal.avatar_src_w * 0.34, cal.avatar_src_h * 0.42], dtype=np.float32)
            palm_up = normalize_vec(np.array([-0.8, -0.5, 0.0]))
        grip_stage = cal.avatar_to_stage(float(grip_av[0]), float(grip_av[1]))

        # Desired gaze angles & pointer 3D ray
        target_xy = plan.get("target_xy")
        gaze_w = float(plan.get("gaze_weight", 0.0)) * (1.0 - float(plan.get("audience_glance", 0.0)))
        ptr_w = float(plan.get("pointer_weight", 0.0))
        laser_a = float(plan.get("laser_alpha", 0.0))
        cue: Optional[PointerCue] = plan.get("cue")

        rest_dir_3d = normalize_vec(np.array([-0.68, -0.45, -0.58]))
        grip_3d = cal.stage_person_xy_to_3d(grip_stage[0], grip_stage[1], z_offset=0.04)

        if target_xy is not None:
            yaw_deg, pitch_deg = cal.compute_gaze_angles(eye_stage, target_xy)
            tgt_3d = cal.stage_xy_to_3d_screen(target_xy[0], target_xy[1])
            aim_dir_3d = normalize_vec(tgt_3d - grip_3d)
        else:
            yaw_deg, pitch_deg = 0.0, 0.0
            aim_dir_3d = rest_dir_3d

        # Smooth SLERP from natural resting direction toward target ray
        desired_dir_3d = slerp_vec(rest_dir_3d, aim_dir_3d, ptr_w)
        if self.prev_dir_3d is None:
            cur_dir_3d = desired_dir_3d
        else:
            cur_dir_3d = slerp_vec(self.prev_dir_3d, desired_dir_3d, 0.42)
        self.prev_dir_3d = cur_dir_3d

        # Analytical 2-link IK report for arm consistency
        ik_sol = None
        if pose_pts is not None:
            sh_st = cal.avatar_to_stage(*pose_pts[12, :2])
            el_st = cal.avatar_to_stage(*pose_pts[14, :2])
            wr_st = cal.avatar_to_stage(*pose_pts[16, :2])
            S3 = cal.stage_person_xy_to_3d(sh_st[0], sh_st[1], z_offset=0.0)
            E3 = cal.stage_person_xy_to_3d(el_st[0], el_st[1], z_offset=0.02)
            W3 = cal.stage_person_xy_to_3d(wr_st[0], wr_st[1], z_offset=0.04)
            L1 = float(np.linalg.norm(E3 - S3))
            L2 = float(np.linalg.norm(W3 - E3))
            ik_sol = solve_two_link_ik(S3, grip_3d, max(0.18, L1), max(0.16, L2))

        # Subtle target emphasis box on slide plane
        if cue is not None and plan.get("box_alpha", 0.0) > 0.02:
            _draw_target_emphasis_box(
                stage,
                cue.target_bbox_stage,
                float(plan["box_alpha"]),
                accent_bgr=cue.accent_bgr,
                is_sweep=(cue.action == "formula_sweep"),
                sweep_progress=float(plan.get("sweep_progress", 0.0)),
            )

        # Apply natural gaze + micro-head redirection on lecturer foreground BEFORE compositing
        fg_adj, al_adj = apply_gaze_and_micro_head_redirect(
            fg_bgr, alpha, face_pts, yaw_deg, pitch_deg, gaze_w
        )

        # Save stage-before-person copy for finger occlusion layer lookup? Actually we composite
        # lecturer FIRST, save her pixels inside the tight hand box, draw pointer OVER palm,
        # then restore real finger-wrap pixels strictly over the pen grip using the finger mask!
        stage = _overlay_matted_person(
            stage,
            fg_adj,
            al_adj,
            target_height=cal.target_height,
            anchor_center_x=cal.anchor_center_x,
            y_bottom=cal.y_bottom,
            shadow_offset=(-18, 10),
            shadow_opacity=0.16,
            src_person_cx_ratio=cal.src_person_cx_ratio,
            floor_contact_shadow=True,
        )

        if self.draw_2d_prop:
            pen_len_m = 0.25
            butt_3d = grip_3d - cur_dir_3d * (pen_len_m * 0.26)
            tip_3d = grip_3d + cur_dir_3d * (pen_len_m * 0.74)

            px_per_mx = sw / cal.screen_w_m
            px_per_my = sh / cal.screen_h_m
            def _p3_to_stage(p3: np.ndarray) -> Tuple[float, float]:
                persp = 1.0 + 0.08 * (float(p3[2]) - cal.lecturer_z_m)
                return (
                    sx + (float(p3[0]) - cal.screen_left_x_m) * px_per_mx * persp,
                    sy + (cal.screen_top_y_m - float(p3[1])) * px_per_my * persp,
                )

            butt_xy = _p3_to_stage(butt_3d)
            tip_xy = _p3_to_stage(tip_3d)
            pen_opacity = max(0.0, min(1.0, (ptr_w - 0.04) / 0.28))

            hit_raw = cal.intersect_ray_with_screen(tip_3d, cur_dir_3d)
            hx_c = max(sx + 6.0, min(sx + sw - 6.0, hit_raw[0]))
            hy_c = max(sy + 6.0, min(sy + sh - 6.0, hit_raw[1]))
            hit_xy = (hx_c, hy_c)

            hand_snap = None
            if hand_pts is not None and pen_opacity > 0.03:
                pad_h = 90
                hx0 = max(0, int(grip_stage[0]) - pad_h)
                hx1 = min(cal.canvas_w, int(grip_stage[0]) + pad_h)
                hy0 = max(0, int(grip_stage[1]) - pad_h)
                hy1 = min(cal.canvas_h, int(grip_stage[1]) + pad_h)
                hand_snap = (hx0, hy0, hx1, hy1, stage[hy0:hy1, hx0:hx1].copy())

            _draw_telescopic_laser_pen(stage, butt_xy, tip_xy, edge_bgr, laser_a, pen_opacity=pen_opacity)

            if hand_snap is not None and hand_pts is not None:
                hx0, hy0, hx1, hy1, orig_roi = hand_snap
                occ_full = _build_hand_occlusion_mask(hand_pts, cal, (cal.canvas_h, cal.canvas_w))
                occ_roi = occ_full[hy0:hy1, hx0:hx1][:, :, None]
                cur_roi = stage[hy0:hy1, hx0:hx1].astype(np.float32)
                stage[hy0:hy1, hx0:hx1] = np.clip(
                    cur_roi * (1.0 - occ_roi) + orig_roi.astype(np.float32) * occ_roi, 0, 255
                ).astype(np.uint8)

            ray_err = math.hypot(hit_xy[0] - target_xy[0], hit_xy[1] - target_xy[1]) if target_xy is not None else 0.0
            align_gate = max(0.0, min(1.0, 1.0 - (ray_err - 28.0) / 36.0)) if target_xy is not None else 0.0
            beam_dot_alpha = laser_a * align_gate
        else:
            # Clean mode (default): zero fake 2D prop on bare hands, smooth slide-layer laser dot
            tip_xy = grip_stage
            if target_xy is not None:
                if self.prev_hit_xy is None:
                    hit_xy = (float(target_xy[0]), float(target_xy[1]))
                else:
                    # Smooth follow so switches glide naturally on the screen
                    hit_xy = (
                        self.prev_hit_xy[0] * 0.58 + float(target_xy[0]) * 0.42,
                        self.prev_hit_xy[1] * 0.58 + float(target_xy[1]) * 0.42,
                    )
                self.prev_hit_xy = hit_xy
                ray_err = math.hypot(hit_xy[0] - target_xy[0], hit_xy[1] - target_xy[1])
            else:
                hit_xy = (float(sx + sw * 0.5), float(sy + sh * 0.5))
                ray_err = 0.0
            beam_dot_alpha = laser_a

        # Draw slide-layer laser red dot + smooth trail (air beam disabled unless explicitly enabled)
        if beam_dot_alpha > 0.05:
            self.trail.append(hit_xy)
            if len(self.trail) > 12:
                self.trail = self.trail[-12:]
        else:
            if len(self.trail) > 0:
                self.trail.pop(0)

        _draw_laser_beam_and_dot(stage, tip_xy, hit_xy, beam_dot_alpha, self.trail, draw_air_beam=self.draw_air_beam)

        if subtitle_text:
            stage = render_cjk_subtitle_pill(stage, subtitle_text, font_path=cjk_font_path)

        diag = {
            "frame_idx": int(frame_idx),
            "hand_fresh": bool(kin.get("hand_is_fresh", False)),
            "eye_stage_xy": [round(eye_stage[0], 1), round(eye_stage[1], 1)],
            "grip_stage_xy": [round(grip_stage[0], 1), round(grip_stage[1], 1)],
            "tip_stage_xy": [round(tip_xy[0], 1), round(tip_xy[1], 1)],
            "hit_stage_xy": [round(hit_xy[0], 1), round(hit_xy[1], 1)],
            "target_stage_xy": [round(target_xy[0], 1), round(target_xy[1], 1)] if target_xy else None,
            "ray_target_err_px": round(ray_err, 2) if (target_xy is not None and beam_dot_alpha > 0.15) else None,
            "gaze_yaw_deg": round(yaw_deg * gaze_w, 2),
            "gaze_pitch_deg": round(pitch_deg * gaze_w, 2),
            "laser_alpha": round(beam_dot_alpha, 3),
            "ik_ok": ik_sol is not None,
        }
        return stage, diag
