"""Synthetic golf swing pose sequences for tests and model-free demos.

A 2D kinematic stick figure seen face-on. The hands move on a circle around the
shoulder centre driven by a swing angle theta(t) (0 = hands hanging at address,
negative = backswing toward the trail side, positive = follow-through). Shoulder
and hip turns are derived from |theta| and shrink the projected widths, like the
real 2D projection does.

Coordinates are produced as MediaPipe-like image-normalized landmarks for the 13
contract joints, so they go through the same cleaning/normalization code as real
detections.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from golfswing import constants as C


@dataclass
class SwingSpec:
    top_deg: float = -150.0      # hand angle at the top (negative = trail side)
    finish_deg: float = 140.0
    backswing_sec: float = 0.8
    downswing_sec: float = 0.27
    follow_sec: float = 0.45
    pause_sec: float = 0.05


@dataclass
class SyntheticSwing:
    image: np.ndarray            # (F, 13, 2) image-normalized, may contain NaN
    visibility: np.ndarray       # (F, 13)
    detected: np.ndarray         # (F,)
    times: np.ndarray            # (F,)
    width: int
    height: int
    fps: float
    theta: np.ndarray            # (F,) degrees
    events: dict[str, int]       # ground truth of the selected swing
    all_swings: list[dict[str, int]] = field(default_factory=list)


def _ease(u: np.ndarray, kind: str) -> np.ndarray:
    if kind == "inout":
        return 0.5 - 0.5 * np.cos(np.pi * u)
    if kind == "in":
        return u * u
    if kind == "out":
        return 1.0 - (1.0 - u) ** 2
    return u


class _Timeline:
    def __init__(self, fps: float) -> None:
        self.fps = fps
        self.theta: list[float] = []

    @property
    def n(self) -> int:
        return len(self.theta)

    def hold(self, value: float, sec: float) -> None:
        self.theta += [value] * max(1, int(round(sec * self.fps)))

    def move(self, a: float, b: float, sec: float, ease: str) -> None:
        k = max(2, int(round(sec * self.fps)))
        u = np.arange(1, k + 1) / k
        self.theta += list(a + (b - a) * _ease(u, ease))

    def waggle(self, amp: float, sec: float, hz: float = 1.2) -> None:
        k = int(round(sec * self.fps))
        t = np.arange(k) / self.fps
        base = self.theta[-1] if self.theta else 0.0
        self.theta += list(base + amp * np.sin(2 * np.pi * hz * t))


def _pose_from_theta(theta: np.ndarray, sway: np.ndarray) -> np.ndarray:
    """Body coordinates (F, 13, 2), y up, torso length 1, right-handed, target +x."""
    F = len(theta)
    th = np.radians(theta)
    a = np.abs(theta)
    turn_sh = np.radians(np.minimum(85.0, 0.6 * a))
    turn_hip = 0.5 * turn_sh
    side = np.radians(np.where(theta < 0, 0.04 * a, -0.06 * a)) * 0.3  # small side bend
    body = np.zeros((F, 13, 2))
    pelvis = np.stack([sway, np.zeros(F)], axis=1)
    sh_c = pelvis + np.stack([np.sin(side) * -1.0, np.cos(side)], axis=1)
    # lead (LEFT) shoulder drops during the backswing
    tilt = np.radians(np.clip(-theta, 0, 150) * 0.12 - np.clip(theta, 0, 150) * 0.08)
    hw = 0.45 * np.cos(turn_sh)
    body[:, C.L_SHOULDER] = sh_c + np.stack([hw, -0.45 * np.sin(tilt)], 1)
    body[:, C.R_SHOULDER] = sh_c + np.stack([-hw, 0.45 * np.sin(tilt)], 1)
    hh = 0.25 * np.cos(turn_hip)
    body[:, C.L_HIP] = pelvis + np.stack([hh, np.zeros(F)], 1)
    body[:, C.R_HIP] = pelvis + np.stack([-hh, np.zeros(F)], 1)
    body[:, C.L_KNEE] = np.stack([0.30 + 0.5 * sway, np.full(F, -0.95)], 1)
    body[:, C.R_KNEE] = np.stack([-0.30 + 0.5 * sway, np.full(F, -0.95)], 1)
    body[:, C.L_ANKLE] = np.stack([np.full(F, 0.36), np.full(F, -1.85)], 1)
    body[:, C.R_ANKLE] = np.stack([np.full(F, -0.36), np.full(F, -1.85)], 1)
    body[:, C.NOSE] = sh_c + np.stack([np.zeros(F), np.full(F, 0.42)], 1)
    R = 1.15
    hand = sh_c + R * np.stack([np.sin(th), -np.cos(th)], 1)
    body[:, C.L_WRIST] = hand + np.array([0.04, 0.02])
    body[:, C.R_WRIST] = hand + np.array([-0.04, -0.01])
    for sh, wr, el, bend in ((C.L_SHOULDER, C.L_WRIST, C.L_ELBOW, 0.04),
                             (C.R_SHOULDER, C.R_WRIST, C.R_ELBOW, 0.04 + 0.25 * np.clip(-theta, 0, 150) / 150)):
        mid = (body[:, sh] + body[:, wr]) / 2
        seg = body[:, wr] - body[:, sh]
        perp = np.stack([-seg[:, 1], seg[:, 0]], 1)
        perp /= np.maximum(np.linalg.norm(perp, axis=1, keepdims=True), 1e-9)
        body[:, el] = mid + perp * np.asarray(bend).reshape(-1, 1) * -1.0
    return body


def make_swing(
    *,
    fps: float = 30.0,
    swings: list[SwingSpec] | None = None,
    pre_sec: float = 1.0,
    post_sec: float = 0.8,
    extra_theta: list[float] | None = None,
    waggle_sec: float = 0.0,
    continuous: bool = False,
    select: int | None = None,
    handedness: str = "RIGHT",
    width: int = 720,
    height: int = 1280,
    torso_px: float | None = None,
    pelvis_px: tuple[float, float] | None = None,
    noise: float = 0.0,
    dropout: float = 0.0,
    gaps: list[tuple[int, int, int]] | None = None,
    undetected: list[tuple[int, int]] | None = None,
    seed: int = 0,
) -> SyntheticSwing:
    """Build a synthetic sequence.

    swings: one or more swings. With ``continuous`` they follow each other without
      an address hold (like a "whip" drill); otherwise each starts from a hold.
    select: index of the swing whose ground-truth events are returned in
      ``events`` (default: the one with the largest |top_deg|).
    gaps: (joint, start_frame, length) visibility dropouts.
    undetected: (start_frame, length) frames with no person.
    extra_theta: hand angles (deg) appended after the last swing, before the final hold.
    """
    rng = np.random.default_rng(seed)
    swings = swings or [SwingSpec()]
    tl = _Timeline(fps)
    tl.hold(0.0, pre_sec)
    if waggle_sec > 0:
        tl.waggle(18.0, waggle_sec)
        tl.move(tl.theta[-1], 0.0, 0.3, "inout")
        tl.hold(0.0, 0.6)
    truth: list[dict[str, int]] = []
    for k, sp in enumerate(swings):
        start = tl.theta[-1]
        if continuous and k > 0:
            # swing down through the bottom into the next backswing
            tl.move(start, 0.0, 0.35, "inout")
            addr = tl.n - 1
        else:
            if abs(start) > 1e-6:
                tl.move(start, 0.0, 0.5, "inout")
                tl.hold(0.0, 0.6)
            addr = tl.n - 1
        tl.move(0.0, sp.top_deg, sp.backswing_sec, "inout")
        top = tl.n - 1
        if sp.pause_sec > 0:
            tl.hold(sp.top_deg, sp.pause_sec)
        tl.move(sp.top_deg, 0.0, sp.downswing_sec, "in")
        impact = tl.n - 1
        tl.move(0.0, sp.finish_deg, sp.follow_sec, "out")
        finish = tl.n - 1
        th = np.asarray(tl.theta)
        takeaway = addr + int(np.argmax(np.abs(th[addr:top + 1]) >= 0.4 * abs(sp.top_deg)))
        truth.append({"ADDRESS": addr, "TAKEAWAY_END": takeaway, "TOP": top,
                      "IMPACT": impact, "FINISH": finish})
    tl.theta += list(extra_theta or [])  # free-form motion after the last swing
    tl.hold(tl.theta[-1], post_sec)
    theta = np.asarray(tl.theta, dtype=float)
    F = len(theta)
    times = np.round(np.arange(F) / fps, 6)
    sway = 0.06 * np.sin(np.radians(np.clip(theta, -150, 150)) * 0.5)
    body = _pose_from_theta(theta, sway)
    if handedness == "LEFT":
        body[..., 0] *= -1.0
        body = body[:, C.LR_SWAP]
    torso_px = torso_px or 0.17 * height
    cx, cy = pelvis_px or (0.5 * width, 0.58 * height)
    px = np.empty_like(body)
    px[..., 0] = cx + body[..., 0] * torso_px
    px[..., 1] = cy - body[..., 1] * torso_px
    image = px / np.array([width, height], dtype=float)
    if noise > 0:
        image = image + rng.normal(0.0, noise, image.shape)
    vis = np.full((F, 13), 0.95)
    if dropout > 0:
        vis[rng.random((F, 13)) < dropout] = 0.3
    for j, s, length in gaps or []:
        vis[s:s + length, j] = 0.2
    detected = np.ones(F, dtype=bool)
    for s, length in undetected or []:
        detected[s:s + length] = False
    vis[~detected] = 0.0
    image[~detected] = np.nan
    if select is None:
        select = int(np.argmax([abs(s.top_deg) for s in swings]))
    return SyntheticSwing(image=image, visibility=vis, detected=detected, times=times,
                          width=width, height=height, fps=fps, theta=theta,
                          events=truth[select], all_swings=truth)


def time_stretch(sw: SyntheticSwing, factor_back: float = 1.0, factor_down: float = 1.0,
                 **kw) -> SyntheticSwing:
    """Same swing with different tempo (for DTW tests)."""
    spec = SwingSpec(backswing_sec=0.8 * factor_back, downswing_sec=0.27 * factor_down)
    return make_swing(swings=[spec], **kw)


def render_video(sw: SyntheticSwing, path: str, *, fps: float | None = None,
                 size: tuple[int, int] | None = None, border: tuple[int, int, int, int] | None = None) -> None:
    """Render the stick figure to an mp4 (mp4v). ``border`` = (left, top, right, bottom)
    pixels of extra UI-like frame around the content area (simulates a screen recording)."""
    import cv2

    w, h = size or (sw.width, sw.height)
    bl, bt, br, bb = border or (0, 0, 0, 0)
    W, H = w + bl + br, h + bt + bb
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps or sw.fps, (W, H))
    if not vw.isOpened():
        raise RuntimeError("cannot open VideoWriter")
    try:
        for i in range(len(sw.times)):
            img = np.full((H, W, 3), 40, np.uint8)
            img[bt:bt + h, bl:bl + w] = (90, 120, 90)
            pts = sw.image[i]
            for a, b in C.SKELETON_EDGES:
                if np.isfinite(pts[[a, b]]).all():
                    p1 = (int(bl + pts[a, 0] * w), int(bt + pts[a, 1] * h))
                    p2 = (int(bl + pts[b, 0] * w), int(bt + pts[b, 1] * h))
                    cv2.line(img, p1, p2, (255, 255, 255), 6)
            vw.write(img)
    finally:
        vw.release()
