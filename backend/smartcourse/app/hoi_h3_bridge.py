"""MiniMax-H3 Teaching-HOI Control Bundle Bridge (V6 / Ref2VA contract).

Adapts the local MiniMax-H3 V6 3D-grounded control pipeline (1344x768, 124 frames,
24 fps, 50 steps, body22_plus_palm1 white skeleton with charcoal outline + shaded
3D rigid object + 4-section structured prompt) to SmartCourse's lecture-hall
pointing scenario:
  - <Picture 1>: verified_keyframe.png (1344x768 full-body lecturer on stage)
  - <Picture 2>: pointer_ref_rgb240.png (presentation laser clicker on RGB 240 bg)
  - <Video 1>:   control_video.mp4 (1344x768, 24 fps, 124 frames)
  - body_world_124.npz & object_gt.npz & scene3d/camera.json
  - prompts.json & run_hd/input.json (V6 + Ref2VA dual keys)

Runs entirely on CPU. Does not launch external GPU inference jobs.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from app.hoi_pointer_aligner import (
    MinimumJerkPointerPlanner,
    PointerCue,
    StageScreenCalibrator,
    normalize_vec,
    quintic_ease,
    solve_two_link_ik,
)

H3_WIDTH = 1344
H3_HEIGHT = 768
H3_FRAMES = 124
H3_FPS = 24
H3_STEPS = 50

# Standard V6 body22 + palm/grip joint hierarchy
JOINT_NAMES = [
    "Pelvis",            # 0
    "Spine1",            # 1
    "Spine2",            # 2
    "Neck",              # 3
    "Head",              # 4
    "LeftShoulder",      # 5
    "LeftElbow",         # 6
    "LeftHand",          # 7
    "LeftHandMiddle2",   # 8
    "RightShoulder",     # 9
    "RightElbow",        # 10
    "RightHand",         # 11
    "RightHandMiddle2",  # 12
    "RightHandThumb2",   # 13
    "RightHandIndex2",   # 14
    "LeftHip",           # 15
    "LeftKnee",          # 16
    "LeftFoot",          # 17
    "RightHip",          # 18
    "RightKnee",         # 19
    "RightFoot",         # 20
]

JOINT_PARENTS = [
    -1,  # 0 Pelvis
    0,   # 1 Spine1
    1,   # 2 Spine2
    2,   # 3 Neck
    3,   # 4 Head
    2,   # 5 LeftShoulder
    5,   # 6 LeftElbow
    6,   # 7 LeftHand
    7,   # 8 LeftHandMiddle2
    2,   # 9 RightShoulder
    9,   # 10 RightElbow
    10,  # 11 RightHand
    11,  # 12 RightHandMiddle2
    11,  # 13 RightHandThumb2
    11,  # 14 RightHandIndex2
    0,   # 15 LeftHip
    15,  # 16 LeftKnee
    16,  # 17 LeftFoot
    0,   # 18 RightHip
    18,  # 19 RightKnee
    19,  # 20 RightFoot
]

BODY_EDGES = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (2, 5), (5, 6), (6, 7),
    (2, 9), (9, 10), (10, 11),
    (0, 15), (15, 16), (16, 17),
    (0, 18), (18, 19), (19, 20),
]
PALM_EDGES = [(7, 8), (11, 12)]
GRIP_WRAP_EDGES = [(11, 13), (12, 14)]


def _ffmpeg_bin() -> str:
    return (
        os.environ.get("SMARTCOURSE_FFMPEG")
        or "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
    )


def _rotation_from_x_axis(forward_dir: np.ndarray, up_hint: np.ndarray = np.array([0.0, 1.0, 0.0])) -> np.ndarray:
    """Build right-handed 3x3 rotation matrix whose local +X axis aligns with forward_dir."""
    x_ax = normalize_vec(forward_dir, (-1.0, 0.0, 0.0))
    ref = up_hint if abs(float(np.dot(x_ax, up_hint))) < 0.92 else np.array([0.0, 0.0, 1.0])
    z_ax = normalize_vec(np.cross(x_ax, ref), (0.0, 0.0, 1.0))
    y_ax = normalize_vec(np.cross(z_ax, x_ax), (0.0, 1.0, 0.0))
    return np.column_stack([x_ax, y_ax, z_ax])


def generate_pointer_object_reference(out_png: Path, size: Tuple[int, int] = (768, 768)) -> Path:
    """Render a studio-lit matte-black presentation laser clicker on uniform RGB(240,240,240)."""
    W, H = int(size[0]), int(size[1])
    canvas = np.full((H, W, 3), 240, dtype=np.uint8)

    # Diagonal 3/4 view matching natural presentation clicker silhouette
    cx, cy = W * 0.50, H * 0.52
    ang = math.radians(-26.0)
    ca, sa = math.cos(ang), math.sin(ang)

    def _to_pt(lx: float, ly: float) -> Tuple[int, int]:
        return (int(round(cx + lx * ca - ly * sa)), int(round(cy + lx * sa + ly * ca)))

    # Soft studio contact shadow underneath on RGB 240 sweep
    sh_layer = np.zeros((H, W), dtype=np.uint8)
    sh_pts = np.array([_to_pt(-255, 62), _to_pt(250, 62), _to_pt(268, 86), _to_pt(-238, 86)], dtype=np.int32)
    cv2.fillConvexPoly(sh_layer, sh_pts, 46)
    sh_blur = cv2.GaussianBlur(sh_layer, (41, 41), 11.0).astype(np.float32) / 255.0
    canvas = np.clip(canvas.astype(np.float32) * (1.0 - sh_blur[:, :, None]), 0, 255).astype(np.uint8)

    # Clicker main matte-graphite cylindrical body (multi-band shading)
    half_len = 250.0
    half_h = 34.0
    body_pts = np.array([
        _to_pt(-half_len, -half_h),
        _to_pt(half_len - 18, -half_h + 3),
        _to_pt(half_len, -half_h + 9),
        _to_pt(half_len, half_h - 9),
        _to_pt(half_len - 18, half_h - 3),
        _to_pt(-half_len, half_h),
    ], dtype=np.int32)
    cv2.fillPoly(canvas, [body_pts], (42, 46, 52), lineType=cv2.LINE_AA)

    # Cylindrical top highlight & lower shadow strip
    hi_pts = np.array([
        _to_pt(-half_len + 8, -half_h + 4),
        _to_pt(half_len - 22, -half_h + 6),
        _to_pt(half_len - 22, -half_h + 15),
        _to_pt(-half_len + 8, -half_h + 15),
    ], dtype=np.int32)
    lo_pts = np.array([
        _to_pt(-half_len + 8, 12),
        _to_pt(half_len - 18, 12),
        _to_pt(half_len - 18, half_h - 4),
        _to_pt(-half_len + 8, half_h - 4),
    ], dtype=np.int32)
    cv2.fillPoly(canvas, [hi_pts], (92, 98, 108), lineType=cv2.LINE_AA)
    cv2.fillPoly(canvas, [lo_pts], (24, 26, 30), lineType=cv2.LINE_AA)

    # Crisp edge trim
    cv2.polylines(canvas, [body_pts], True, (18, 20, 24), thickness=3, lineType=cv2.LINE_AA)

    # Metallic collar ring near emitter tip
    collar_pts = np.array([
        _to_pt(half_len - 56, -half_h + 4),
        _to_pt(half_len - 34, -half_h + 4),
        _to_pt(half_len - 34, half_h - 4),
        _to_pt(half_len - 56, half_h - 4),
    ], dtype=np.int32)
    cv2.fillPoly(canvas, [collar_pts], (182, 188, 196), lineType=cv2.LINE_AA)
    collar_hi = np.array([
        _to_pt(half_len - 56, -half_h + 6),
        _to_pt(half_len - 34, -half_h + 6),
        _to_pt(half_len - 34, -half_h + 15),
        _to_pt(half_len - 56, -half_h + 15),
    ], dtype=np.int32)
    cv2.fillPoly(canvas, [collar_hi], (228, 232, 236), lineType=cv2.LINE_AA)
    cv2.polylines(canvas, [collar_pts], True, (70, 74, 80), thickness=2, lineType=cv2.LINE_AA)

    # Brushed red laser aperture lens at tip
    tip_c = _to_pt(half_len + 2, 0)
    cv2.circle(canvas, tip_c, 16, (50, 50, 56), -1, lineType=cv2.LINE_AA)
    cv2.circle(canvas, tip_c, 9, (38, 38, 215), -1, lineType=cv2.LINE_AA)
    cv2.circle(canvas, tip_c, 4, (140, 140, 255), -1, lineType=cv2.LINE_AA)

    # Tactile presentation buttons on upper face
    for bx, bw, col in ((-75, 42, (68, 72, 82)), (5, 58, (88, 94, 108)), (82, 34, (58, 52, 185))):
        btn = np.array([
            _to_pt(bx, -14), _to_pt(bx + bw, -14),
            _to_pt(bx + bw, 10), _to_pt(bx, 10),
        ], dtype=np.int32)
        cv2.fillPoly(canvas, [btn], col, lineType=cv2.LINE_AA)
        cv2.polylines(canvas, [btn], True, (22, 24, 28), thickness=2, lineType=cv2.LINE_AA)

    # Pocket lanyard cap on rear end
    cap = np.array([
        _to_pt(-half_len - 18, -22),
        _to_pt(-half_len, -26),
        _to_pt(-half_len, 26),
        _to_pt(-half_len - 18, 22),
    ], dtype=np.int32)
    cv2.fillPoly(canvas, [cap], (136, 142, 152), lineType=cv2.LINE_AA)
    cv2.polylines(canvas, [cap], True, (56, 60, 68), thickness=2, lineType=cv2.LINE_AA)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_png), canvas)
    return out_png


def _build_camera_35mm(w: int = H3_WIDTH, h: int = H3_HEIGHT) -> Dict[str, Any]:
    """Fixed virtual 35mm pinhole camera aligned with the lecture-hall stage."""
    # Horizontal sensor 36mm, focal 35mm -> fx = w * 35 / 36
    fx = float(w) * 35.0 / 36.0
    fy = fx
    cx = float(w) * 0.5
    cy = float(h) * 0.5
    K = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    # World: +X right, +Y up, +Z toward camera. OpenCV Cam: +X right, +Y down, +Z forward (-Z world)
    R_cam = np.array([[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]], dtype=np.float64)
    orig = np.array([0.0, 1.05, 3.60], dtype=np.float64)
    return {
        "K": K,
        "R_cam": R_cam,
        "orig": orig,
        "json": {
            "lens_mm": 35.0,
            "image_size": [w, h],
            "azimuth_deg": 0.0,
            "distance_m": 3.60,
            "cam_height_m": 1.05,
            "内参": K.tolist(),
            "世界到相机旋转": R_cam.tolist(),
            "相机位置米": orig.tolist(),
        },
    }


def _unproject_uv_depth(u: float, v: float, z_cam: float, K_inv: np.ndarray, R_cam: np.ndarray, orig: np.ndarray) -> np.ndarray:
    ray_c = K_inv @ np.array([float(u), float(v), 1.0], dtype=np.float64)
    pt_c = ray_c * float(z_cam)
    return orig + R_cam.T @ pt_c


def _project_3d(pts_w: np.ndarray, K: np.ndarray, R_cam: np.ndarray, orig: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    cp = (pts_w - orig[None, :]) @ R_cam.T
    zs = np.maximum(cp[:, 2:3], 0.15)
    uv = (cp @ K.T)[:, :2] / zs
    return uv, cp[:, 2]


def _detect_stage_pose_h3(stage_bgr: np.ndarray, roi_x0_frac: float = 0.52) -> Optional[Dict[str, Tuple[float, float, float]]]:
    """Detect lecturer full-body pose on the right half of the 1344x768 stage image."""
    import mediapipe as mp

    H, W = stage_bgr.shape[:2]
    x0 = int(round(W * roi_x0_frac))
    crop = stage_bgr[:, x0:W]
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    mp_pose = mp.solutions.pose
    with mp_pose.Pose(static_image_mode=True, model_complexity=1, min_detection_confidence=0.45) as pose:
        res = pose.process(rgb)
    if not res.pose_landmarks:
        return None
    lm = res.pose_landmarks.landmark
    cw = float(W - x0)
    ch = float(H)

    def _p(idx: int) -> Tuple[float, float, float]:
        p = lm[idx]
        return (x0 + float(p.x) * cw, float(p.y) * ch, float(p.z))

    def _mid(a: int, b: int) -> Tuple[float, float, float]:
        pa, pb = _p(a), _p(b)
        return ((pa[0] + pb[0]) * 0.5, (pa[1] + pb[1]) * 0.5, (pa[2] + pb[2]) * 0.5)

    nose = _p(0)
    l_ear, r_ear = _p(7), _p(8)
    head_c = ((l_ear[0] + r_ear[0]) * 0.5, (l_ear[1] + r_ear[1]) * 0.5 - 6.0, nose[2])
    sh_mid = _mid(11, 12)
    hip_mid = _mid(23, 24)
    spine1 = (hip_mid[0] * 0.65 + sh_mid[0] * 0.35, hip_mid[1] * 0.65 + sh_mid[1] * 0.35, hip_mid[2] * 0.65 + sh_mid[2] * 0.35)
    spine2 = (hip_mid[0] * 0.25 + sh_mid[0] * 0.75, hip_mid[1] * 0.25 + sh_mid[1] * 0.75, hip_mid[2] * 0.25 + sh_mid[2] * 0.75)
    neck = (sh_mid[0] * 0.65 + head_c[0] * 0.35, sh_mid[1] * 0.65 + head_c[1] * 0.35, sh_mid[2])

    return {
        "Pelvis": hip_mid,
        "Spine1": spine1,
        "Spine2": spine2,
        "Neck": neck,
        "Head": head_c,
        "LeftShoulder": _p(11),
        "LeftElbow": _p(13),
        "LeftHand": _p(15),
        "LeftHandMiddle2": _p(19),
        "RightShoulder": _p(12),
        "RightElbow": _p(14),
        "RightHand": _p(16),
        "RightHandMiddle2": _p(20),
        "RightHandThumb2": _p(22),
        "RightHandIndex2": _p(20),
        "LeftHip": _p(23),
        "LeftKnee": _p(25),
        "LeftFoot": _p(27),
        "RightHip": _p(24),
        "RightKnee": _p(26),
        "RightFoot": _p(28),
    }


def _rasterize_shaded_pointer(
    frame_rgb: np.ndarray,
    center_w: np.ndarray,
    rot_w: np.ndarray,
    half_ext: np.ndarray,
    K: np.ndarray,
    K_inv: np.ndarray,
    R_cam: np.ndarray,
    orig: np.ndarray,
    base_rgb: Tuple[int, int, int] = (54, 58, 66),
) -> None:
    """Camera-space half-Lambert shaded 3D rigid presentation laser clicker with dark edges and red emitter tip."""
    H, W = frame_rgb.shape[:2]
    hx, hy, hz = [float(v) for v in half_ext]
    corners_loc = np.array([
        [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
        [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
    ], dtype=np.float64)
    corners_w = center_w[None, :] + corners_loc @ rot_w.T
    cp = (corners_w - orig[None, :]) @ R_cam.T
    if np.any(cp[:, 2] <= 0.15):
        return
    uv = (cp @ K.T)[:, :2] / cp[:, 2:3]

    faces = [
        ([0, 1, 2, 3], (0, 0, -1), False),
        ([4, 5, 6, 7], (0, 0, 1), False),
        ([0, 4, 7, 3], (-1, 0, 0), False),
        ([1, 5, 6, 2], (1, 0, 0), True),  # +X emitter face
        ([3, 2, 6, 7], (0, 1, 0), False),
        ([0, 1, 5, 4], (0, -1, 0), False),
    ]
    L1 = np.array([-0.55, -0.70, -0.45], dtype=np.float64)
    L1 /= np.linalg.norm(L1)
    L2 = np.array([0.65, -0.25, -0.71], dtype=np.float64)
    L2 /= np.linalg.norm(L2)

    visible_edges = set()
    face_records = []
    for idxs, n_loc, is_tip in faces:
        n_c = R_cam @ (rot_w @ np.asarray(n_loc, dtype=np.float64))
        n_c /= max(float(np.linalg.norm(n_c)), 1e-8)
        face_c = cp[idxs].mean(axis=0)
        if float(np.dot(n_c, face_c)) < 0.0:
            hl1 = 0.5 * float(np.dot(n_c, L1)) + 0.5
            hl2 = 0.5 * float(np.dot(n_c, L2)) + 0.5
            shade = 0.42 + 0.58 * (hl1 ** 1.3) + 0.18 * hl2
            rgb = (225, 45, 45) if is_tip else base_rgb
            col = np.clip(np.asarray(rgb, dtype=np.float64) * shade, 18, 255).astype(np.uint8)
            face_records.append((float(face_c[2]), idxs, col))
            for k in range(4):
                a, b = idxs[k], idxs[(k + 1) % 4]
                visible_edges.add((min(a, b), max(a, b)))

    face_records.sort(key=lambda x: -x[0])
    for _, idxs, col in face_records:
        pts_2d = np.round(uv[idxs]).astype(np.int32)
        cv2.fillConvexPoly(frame_rgb, pts_2d, tuple(int(c) for c in col), lineType=cv2.LINE_AA)
    for a, b in visible_edges:
        p0 = (int(round(uv[a, 0])), int(round(uv[a, 1])))
        p1 = (int(round(uv[b, 0])), int(round(uv[b, 1])))
        cv2.line(frame_rgb, p0, p1, (22, 24, 28), thickness=2, lineType=cv2.LINE_AA)

    # Tip glowing emitter cap dot
    tip_w = center_w + rot_w @ np.array([hx, 0.0, 0.0], dtype=np.float64)
    tip_uv, _ = _project_3d(tip_w[None, :], K, R_cam, orig)
    tu, tv = int(round(tip_uv[0, 0])), int(round(tip_uv[0, 1]))
    cv2.circle(frame_rgb, (tu, tv), 4, (255, 70, 70), -1, lineType=cv2.LINE_AA)


def _draw_v6_white_skeleton(
    frame_rgb: np.ndarray,
    uv: np.ndarray,
    z_cam: np.ndarray,
    in_contact: bool,
) -> None:
    """Draw V6 body22_plus_palm1 white skeleton with charcoal outline."""
    segs = [(a, b, 8, 4) for a, b in BODY_EDGES] + [(a, b, 6, 3) for a, b in PALM_EDGES]
    if in_contact:
        segs += [(a, b, 5, 2) for a, b in GRIP_WRAP_EDGES]
    segs.sort(key=lambda s: -0.5 * (float(z_cam[s[0]]) + float(z_cam[s[1]])))
    for a, b, w_out, w_in in segs:
        p0 = (int(round(uv[a, 0])), int(round(uv[a, 1])))
        p1 = (int(round(uv[b, 0])), int(round(uv[b, 1])))
        cv2.line(frame_rgb, p0, p1, (45, 45, 45), thickness=w_out, lineType=cv2.LINE_AA)
        cv2.line(frame_rgb, p0, p1, (248, 248, 248), thickness=w_in, lineType=cv2.LINE_AA)
    for j in range(13):
        pj = (int(round(uv[j, 0])), int(round(uv[j, 1])))
        cv2.circle(frame_rgb, pj, 5, (45, 45, 45), -1, lineType=cv2.LINE_AA)
        cv2.circle(frame_rgb, pj, 3, (250, 250, 250), -1, lineType=cv2.LINE_AA)
    for j in (15, 16, 17, 18, 19, 20):
        pj = (int(round(uv[j, 0])), int(round(uv[j, 1])))
        cv2.circle(frame_rgb, pj, 5, (45, 45, 45), -1, lineType=cv2.LINE_AA)
        cv2.circle(frame_rgb, pj, 3, (250, 250, 250), -1, lineType=cv2.LINE_AA)


def build_teaching_hoi_h3_bundle(
    *,
    stage_frame_bgr: np.ndarray,
    screen_rect: Sequence[int],
    target_bbox_stage_1080p: Sequence[float],
    out_dir: Path,
    clip_id: str = "teach_pointer_01",
    target_label: str = "page2_forward_formula",
    lecturer_identity_ref: Optional[Path] = None,
    seed: int = 97001,
    contact_start_frame: int = 16,
    contact_end_frame: int = 104,
) -> Dict[str, Any]:
    """Generate a complete CPU MiniMax-H3 V6 / Ref2VA teaching-HOI control bundle."""
    out_dir = Path(out_dir)
    scene_dir = out_dir / "scene3d"
    run_hd = out_dir / "run_hd"
    for d in (out_dir, scene_dir, run_hd):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Verified keyframe (1344x768) matching camera framing
    src_h, src_w = stage_frame_bgr.shape[:2]
    kf_bgr = cv2.resize(stage_frame_bgr, (H3_WIDTH, H3_HEIGHT), interpolation=cv2.INTER_AREA)
    kf_path = out_dir / "verified_keyframe.png"
    cv2.imwrite(str(kf_path), kf_bgr)

    # 2. Studio-lit pointer reference on uniform RGB(240, 240, 240)
    ptr_ref_path = out_dir / "pointer_ref_rgb240.png"
    generate_pointer_object_reference(ptr_ref_path, size=(768, 768))

    # 3. 35mm virtual camera matching 1344x768 stage
    cam = _build_camera_35mm(H3_WIDTH, H3_HEIGHT)
    K, R_cam, orig = cam["K"], cam["R_cam"], cam["orig"]
    K_inv = np.linalg.inv(K)
    (scene_dir / "camera.json").write_text(json.dumps(cam["json"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 4. Detect real lecturer pose directly on the 1344x768 keyframe so frame 0 aligns tightly
    pose_2d = _detect_stage_pose_h3(kf_bgr, roi_x0_frac=0.52)
    if pose_2d is None:
        raise RuntimeError("MediaPipe Pose failed to detect full-body lecturer on the 1344x768 stage frame.")

    d_body = 3.55
    base_world = np.zeros((len(JOINT_NAMES), 3), dtype=np.float64)
    for j, name in enumerate(JOINT_NAMES):
        u, v, zr = pose_2d[name]
        base_world[j] = _unproject_uv_depth(u, v, d_body + float(zr) * 0.18, K_inv, R_cam, orig)

    # Compute screen target bbox scaled cleanly from 1920x1080 into 1344x768
    sx_r = H3_WIDTH / float(src_w)
    sy_r = H3_HEIGHT / float(src_h)
    bx, by, bw, bh = [float(v) for v in target_bbox_stage_1080p]
    tx0, ty0, tw, th = bx * sx_r, by * sy_r, bw * sx_r, bh * sy_r
    d_screen = 3.88  # Slightly behind lecturer body plane

    # Limb lengths measured directly from frame 0
    idx_rs = JOINT_NAMES.index("RightShoulder")
    idx_re = JOINT_NAMES.index("RightElbow")
    idx_rw = JOINT_NAMES.index("RightHand")
    idx_rm = JOINT_NAMES.index("RightHandMiddle2")
    idx_rt = JOINT_NAMES.index("RightHandThumb2")
    idx_ri = JOINT_NAMES.index("RightHandIndex2")
    idx_neck = JOINT_NAMES.index("Neck")
    idx_head = JOINT_NAMES.index("Head")
    idx_sp2 = JOINT_NAMES.index("Spine2")

    len_upper = max(0.24, float(np.linalg.norm(base_world[idx_re] - base_world[idx_rs])))
    len_fore = max(0.22, float(np.linalg.norm(base_world[idx_rw] - base_world[idx_re])))

    # Ergonomic pointing raise wrist position: comfortable chest height toward left smart screen
    sh0 = base_world[idx_rs]
    wrist_rest = base_world[idx_rw].copy()
    wrist_raise = sh0 + np.array([-0.28, -0.15, 0.22], dtype=np.float64)
    # Clamp inside comfortable reachable arm sphere
    max_r = (len_upper + len_fore) * 0.88
    delta_wr = wrist_raise - sh0
    if float(np.linalg.norm(delta_wr)) > max_r:
        wrist_raise = sh0 + normalize_vec(delta_wr) * max_r

    # Rigid clicker dimensions (meters) scaled visually crisp for 3.5m distance
    ptr_half_ext = np.array([0.115, 0.017, 0.019], dtype=np.float64)
    body_traj = np.repeat(base_world[None, :, :], H3_FRAMES, axis=0)
    obj_pos = np.zeros((H3_FRAMES, 3), dtype=np.float64)
    obj_rot = np.zeros((H3_FRAMES, 3, 3), dtype=np.float64)
    target_hits_uv = np.zeros((H3_FRAMES, 2), dtype=np.float64)
    laser_alphas = np.zeros((H3_FRAMES,), dtype=np.float64)

    # Plan smooth phases across 124 frames (5.17s @ 24 fps):
    #   0..15:   neutral standing hold -> grip lift begins
    #   16..34:  raise right arm & aim clicker at left edge of formula
    #   35..84:  smooth left-to-right sweep along target formula bbox
    #   85..104: steady hold on right side of formula, brief gaze anchor
    #   105..123: smooth lower back to frame-0 resting posture
    for f in range(H3_FRAMES):
        if f < contact_start_frame:
            w_raise = 0.0
            sweep = 0.0
            la = 0.0
        elif f <= 34:
            w_raise = quintic_ease((f - contact_start_frame) / float(max(1, 34 - contact_start_frame)))
            sweep = 0.0
            la = quintic_ease(max(0.0, (f - 24) / 10.0))
        elif f <= 84:
            w_raise = 1.0
            sweep = quintic_ease((f - 34) / float(84 - 34))
            la = 1.0
        elif f <= contact_end_frame:
            w_raise = 1.0
            sweep = 1.0
            la = 1.0 - quintic_ease(max(0.0, (f - 96) / 8.0))
        else:
            w_raise = 1.0 - quintic_ease((f - contact_end_frame) / float(max(1, H3_FRAMES - 1 - contact_end_frame)))
            sweep = 1.0
            la = 0.0

        # Active screen target point sweeping left-to-right across the formula bbox
        u_tgt = tx0 + tw * (0.08 + 0.84 * sweep)
        v_tgt = ty0 + th * 0.50
        pt_tgt_w = _unproject_uv_depth(u_tgt, v_tgt, d_screen, K_inv, R_cam, orig)
        target_hits_uv[f] = [u_tgt, v_tgt]
        laser_alphas[f] = la

        # Subtle natural upper-body orientation toward smart screen
        lean = w_raise * 0.025
        body_traj[f, idx_sp2] = base_world[idx_sp2] + np.array([-lean * 0.4, 0.0, 0.0])
        body_traj[f, idx_neck] = base_world[idx_neck] + np.array([-lean * 0.9, 0.0, 0.0])
        body_traj[f, idx_head] = base_world[idx_head] + np.array([-lean * 1.4, 0.0, 0.0])
        body_traj[f, idx_rs] = base_world[idx_rs] + np.array([-lean * 0.6, w_raise * 0.015, lean * 0.5])

        # Analytical 2-link IK arm raise (keeps shoulder anchored on body)
        w_tgt = wrist_rest * (1.0 - w_raise) + (wrist_raise + np.array([sweep * 0.045, 0.0, 0.0])) * w_raise
        ik = solve_two_link_ik(
            shoulder=body_traj[f, idx_rs],
            wrist_target=w_tgt,
            len_upper=len_upper,
            len_fore=len_fore,
            pole_vec=(0.15, -1.0, 0.30),
        )
        body_traj[f, idx_re] = ik["elbow"]
        body_traj[f, idx_rw] = ik["wrist"]

        # Pointer rigid orientation strictly aims from right palm grip toward screen target
        rest_dir = normalize_vec(np.array([-0.35, -0.78, 0.52]))
        aim_dir = normalize_vec(pt_tgt_w - ik["wrist"], (-1.0, 0.1, -0.25))
        ptr_dir = normalize_vec(rest_dir * (1.0 - w_raise) + aim_dir * w_raise)
        rot_f = _rotation_from_x_axis(ptr_dir)
        # Center of clicker slightly forward from palm grip along pointing axis
        ptr_center = ik["wrist"] + ptr_dir * 0.095
        obj_pos[f] = ptr_center
        obj_rot[f] = rot_f

        # Hand/palm/thumb/index grip wrapping points around clicker body
        grip_up = rot_f[:, 1]
        grip_side = rot_f[:, 2]
        body_traj[f, idx_rm] = ik["wrist"] + ptr_dir * 0.055 - grip_up * 0.012
        body_traj[f, idx_rt] = ik["wrist"] + ptr_dir * 0.045 + grip_up * 0.022 + grip_side * 0.012
        body_traj[f, idx_ri] = ik["wrist"] + ptr_dir * 0.072 + grip_up * 0.018 - grip_side * 0.014

    # 5. Save V6 NPZ kinematics & rigid object ground-truth trajectories
    np.savez_compressed(
        str(out_dir / "body_world_124.npz"),
        joint_names=np.array(JOINT_NAMES),
        parents=np.array(JOINT_PARENTS, dtype=np.int32),
        positions_m=body_traj.astype(np.float32),
    )
    np.savez_compressed(
        str(out_dir / "object_gt.npz"),
        positions_m=obj_pos.astype(np.float32),
        rotations=obj_rot.astype(np.float32),
        half_extents_m=ptr_half_ext.astype(np.float32),
        contact_start_frame=np.int32(contact_start_frame),
        contact_end_frame=np.int32(contact_end_frame),
        target_uv_1344x768=target_hits_uv.astype(np.float32),
    )

    # 6. Render lossless V6 control_video.mp4 (1344x768, 24 fps, exact 124 frames)
    bg_rgb0 = cv2.cvtColor(kf_bgr, cv2.COLOR_BGR2RGB)
    ctrl_path = out_dir / "control_video.mp4"
    tmp_path = out_dir / "control_video.tmp.mp4"
    proc = subprocess.Popen(
        [
            _ffmpeg_bin(), "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{H3_WIDTH}x{H3_HEIGHT}", "-r", str(H3_FPS), "-i", "-",
            "-an", "-c:v", "libx264", "-crf", "0", "-pix_fmt", "yuv420p",
            str(tmp_path),
        ],
        stdin=subprocess.PIPE,
    )

    snap_indices = [0, 24, 48, 72, 96, 123]
    snap_frames: Dict[int, np.ndarray] = {}
    for f in range(H3_FRAMES):
        fr = bg_rgb0.copy()
        in_contact = contact_start_frame <= f <= contact_end_frame

        # Draw synced screen laser dot inside the target slide bbox
        la = float(laser_alphas[f])
        if la > 0.02:
            hu, hv = int(round(target_hits_uv[f, 0])), int(round(target_hits_uv[f, 1]))
            overlay = fr.copy()
            cv2.circle(overlay, (hu, hv), 14, (255, 65, 65), -1, lineType=cv2.LINE_AA)
            fr = cv2.addWeighted(fr, 1.0 - 0.35 * la, overlay, 0.35 * la, 0.0)
            cv2.circle(fr, (hu, hv), 7, (190, 22, 22), 2, lineType=cv2.LINE_AA)
            cv2.circle(fr, (hu, hv), 4, (255, 42, 42), -1, lineType=cv2.LINE_AA)

        # Render shaded 3D rigid clicker first, then white V6 skeleton overlay
        _rasterize_shaded_pointer(fr, obj_pos[f], obj_rot[f], ptr_half_ext, K, K_inv, R_cam, orig)
        uv, z_cam = _project_3d(body_traj[f], K, R_cam, orig)
        _draw_v6_white_skeleton(fr, uv, z_cam, in_contact=in_contact)

        proc.stdin.write(fr.tobytes())
        if f in snap_indices:
            snap_frames[f] = cv2.cvtColor(fr, cv2.COLOR_RGB2BGR)

    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg control_video failed with exit code {rc}")
    tmp_path.replace(ctrl_path)

    # 7. Save 6-panel visual inspection sheet
    phase_labels = {
        0: "f000 (0.00s) Frame-0 Aligned Pose",
        24: "f024 (1.00s) Arm Raise + Grip Aim",
        48: "f048 (2.00s) Sweep Left Formula",
        72: "f072 (3.00s) Sweep Mid Formula",
        96: "f096 (4.00s) Hold Right + Red Dot",
        123: "f123 (5.13s) Return to Rest",
    }
    tiles = []
    for idx in snap_indices:
        tile = cv2.resize(snap_frames[idx], (640, 360), interpolation=cv2.INTER_AREA)
        cv2.rectangle(tile, (8, 8), (430, 38), (15, 23, 42), -1)
        cv2.putText(tile, phase_labels[idx], (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (248, 250, 252), 2, cv2.LINE_AA)
        tiles.append(tile)
    audit_jpg = out_dir / "h3_teaching_control_audit.jpg"
    cv2.imwrite(str(audit_jpg), np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:])]), [cv2.IMWRITE_JPEG_QUALITY, 92])

    # 8. Exact V6 4-section structured prompt + dual-contract input.json
    c0_s = contact_start_frame / float(H3_FPS)
    c1_s = contact_end_frame / float(H3_FPS)
    prompt_text = (
        "subject_definitions:\n"
        "<Subject 1> is the realistic adult university lecturer in <Picture 1>, wearing clean natural attire with zero wireframe lines or markers; "
        "their full-body standing posture, subtle head turn toward the smart screen, and exact arm-raise trajectory strictly follow the white skeleton in <Video 1>.\n"
        "<Subject 2> is the matte-black presentation laser pointer clicker shown in <Picture 2>, held firmly in the lecturer's right hand and matching "
        "the exact shaded 3D rigid-body position and aiming orientation in <Video 1>.\n"
        "<Subject 3> is the unchanged lecture hall, wooden floor, and smart screen in <Picture 1>. Preserve the exact visible slide text and red laser indicator position.\n\n"
        "scene_description:\n"
        "One photorealistic continuous 124-frame full-body wide shot beginning identically to <Picture 1> in camera angle, framing, lighting, room layout, "
        "lecturer appearance, and slide content, with a completely fixed static camera throughout all 124 frames. "
        f"Between {c0_s:.2f}s and 1.42s the lecturer raises the right arm naturally while gripping the presentation laser pointer (<Subject 2>) toward the smart screen formula ({target_label}). "
        "Between 1.42s and 3.50s the lecturer smoothly sweeps the pointer horizontally across the formula from left to right in sync with the subtle red laser dot on the screen. "
        f"After holding briefly, the lecturer lowers the arm cleanly back to the relaxed standing pose by {c1_s + 0.79:.2f}s. "
        "Maintain crisp realistic fingers wrapped naturally around the pointer body, natural shoulder and sleeve folds, and stationary flat shoes on the floor.\n\n"
        "overall_soundscape:\n"
        "Quiet indoor lecture-hall room ambience with subtle natural clothing movement.\n\n"
        "non_diegetic_music:\n"
        "N/A"
    )
    prompts_bundle = {
        "clip_id": clip_id,
        "pipeline_version": "V6_SmartCourse_TeachingHOI",
        "target_label": target_label,
        "h3_full_prompt": prompt_text,
    }
    (out_dir / "prompts.json").write_text(json.dumps(prompts_bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    refs = [str(kf_path), str(ptr_ref_path)]
    if lecturer_identity_ref and Path(lecturer_identity_ref).is_file():
        refs.append(str(lecturer_identity_ref))

    payload = {
        "job_id": clip_id,
        "stage": "smartcourse_teaching_hoi_v6",
        "group": "teaching_pointer_sweep",
        # V6 formatter keys
        "动作目录": clip_id,
        "动作名称": clip_id,
        "工作目录": str(run_hd),
        "人物图": str(kf_path),
        "物体图": str(ptr_ref_path),
        "参考图列表": refs,
        "结构控制视频": str(ctrl_path),
        "文字指令": prompt_text,
        "material_instruction": True,
        "prompt_variant_id": "v6_smartcourse_teaching_hoi",
        "detector_kind": "auto_rgb_object",
        "mask_act": 1,
        "宽": H3_WIDTH,
        "高": H3_HEIGHT,
        "帧数": H3_FRAMES,
        "帧率": H3_FPS,
        "采样步数": H3_STEPS,
        "随机种子": int(seed),
        "参考视频时钟补偿帧": 0,
        "显存模式": "partial_resident",
        "物体GT": str(out_dir / "object_gt.npz"),
        "相机记录": str(scene_dir / "camera.json"),
        "case_dir": str(out_dir),
        "camera_mode": "fixed",
        # Native Ref2VA keys
        "person_reference": str(kf_path),
        "object_reference": str(ptr_ref_path),
        "proxy_video": str(ctrl_path),
        "prompt": prompt_text,
        "width": H3_WIDTH,
        "height": H3_HEIGHT,
        "frames": H3_FRAMES,
        "fps": H3_FPS,
        "num_inference_steps": H3_STEPS,
        "guidance_scale": 1.0,
        "seed": int(seed),
        "reference_audio_used": False,
        "condition_mechanism": "V6 3D-grounded control video + Ref2VA image references (CPU bundle ready; GPU inference pending)",
        "object_reference_preprocessing": {"background_rgb": [240, 240, 240], "resized": False, "repainted": False},
    }
    input_json = run_hd / "input.json"
    input_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "clip_id": clip_id,
        "out_dir": str(out_dir),
        "verified_keyframe": str(kf_path),
        "pointer_ref_rgb240": str(ptr_ref_path),
        "control_video": str(ctrl_path),
        "audit_jpg": str(audit_jpg),
        "input_json": str(input_json),
        "prompts_json": str(out_dir / "prompts.json"),
        "body_npz": str(out_dir / "body_world_124.npz"),
        "object_npz": str(out_dir / "object_gt.npz"),
        "camera_json": str(scene_dir / "camera.json"),
        "frames": H3_FRAMES,
        "fps": H3_FPS,
        "resolution": [H3_WIDTH, H3_HEIGHT],
        "body_shape": list(body_traj.shape),
        "obj_pos_shape": list(obj_pos.shape),
        "obj_rot_shape": list(obj_rot.shape),
    }
