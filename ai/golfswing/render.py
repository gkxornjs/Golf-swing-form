"""Debug/demo rendering: side-by-side skeleton video and metric comparison charts.

Not part of the Lambda path. Uses OpenCV for drawing, ffmpeg (libx264) to encode
when available (falls back to OpenCV mp4v), and matplotlib (Agg) for charts.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import Iterable

import numpy as np

from golfswing import constants as C
from golfswing import features as Fe
from golfswing.sequence import PoseSequence
from golfswing.video_io import Crop, iter_frames, probe_video

USER_RGB = (0x25, 0x7D, 0xE0)   # categorical slot 1 (blue)
REF_RGB = (0xF4, 0x72, 0x30)    # categorical slot 2 (orange)
TEXT_RGB = (0x19, 0x19, 0x19)
MUTED_RGB = (0x66, 0x66, 0x66)

PHASE_KO = {"TAKEAWAY": "테이크어웨이", "BACKSWING": "백스윙", "DOWNSWING": "다운스윙",
            "FOLLOW_THROUGH": "팔로스루"}


# --------------------------------------------------------------------------- drawing

def draw_skeleton(img: np.ndarray, pts_px: np.ndarray, color: tuple[int, int, int],
                  thickness: int = 3) -> None:
    """Draw on an RGB uint8 image in place. pts_px: (13, 2) pixel coords (NaN allowed)."""
    import cv2

    for a, b in C.SKELETON_EDGES:
        if np.isfinite(pts_px[[a, b]]).all():
            cv2.line(img, tuple(int(v) for v in pts_px[a]), tuple(int(v) for v in pts_px[b]),
                     color, thickness, cv2.LINE_AA)
    for j in range(13):
        if np.isfinite(pts_px[j]).all():
            cv2.circle(img, tuple(int(v) for v in pts_px[j]), thickness + 1, color, -1, cv2.LINE_AA)


def _label(img: np.ndarray, text: str, org: tuple[int, int], color=(255, 255, 255)) -> None:
    import cv2

    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    x, y = org
    cv2.rectangle(img, (x - 4, y - th - 5), (x + tw + 4, y + base + 2), (20, 20, 20), -1)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1, cv2.LINE_AA)


def _fit(img: np.ndarray, h: int) -> np.ndarray:
    import cv2

    s = h / img.shape[0]
    return cv2.resize(img, (max(2, int(round(img.shape[1] * s / 2)) * 2), h), interpolation=cv2.INTER_AREA)


class _Encoder:
    def __init__(self, path: str, w: int, h: int, fps: float) -> None:
        self.path, self.w, self.h = path, w, h
        self.proc = None
        self.vw = None
        if shutil.which("ffmpeg"):
            cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s", f"{w}x{h}", "-r", f"{fps:.3f}", "-i", "-", "-c:v", "libx264",
                   "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "23", path]
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        else:
            import cv2

            self.vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))

    def write(self, rgb: np.ndarray) -> None:
        if self.proc is not None:
            assert self.proc.stdin is not None
            self.proc.stdin.write(np.ascontiguousarray(rgb).tobytes())
        else:
            import cv2

            self.vw.write(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))

    def close(self) -> None:
        if self.proc is not None:
            assert self.proc.stdin is not None
            self.proc.stdin.close()
            if self.proc.wait() != 0:
                raise RuntimeError("ffmpeg encoding failed")
        else:
            self.vw.release()


def _collect_frames(path: str, times: Iterable[float], crop: Crop | None,
                    height: int) -> tuple[dict[int, np.ndarray], np.ndarray]:
    """Decode a video once and keep only frames nearest to the wanted times (resized)."""
    wanted = np.asarray(sorted(set(round(t, 4) for t in times)))
    if wanted.size == 0:
        return {}, wanted
    info = probe_video(path)
    best: dict[int, tuple[float, np.ndarray]] = {}
    for fr in iter_frames(info, crop=crop, stride=1, max_long_side=None):
        idx = np.flatnonzero(np.abs(wanted - fr.time_sec) < 0.5 / max(info.source_fps, 1.0) + 1e-3)
        for k in idx:
            d = abs(wanted[k] - fr.time_sec)
            if k not in best or d < best[k][0]:
                best[int(k)] = (d, _fit(fr.rgb, height))
    return {int(k): v[1] for k, v in best.items()}, wanted


def render_video(user: PoseSequence, ref: PoseSequence, detail: dict, out_path: str, *,
                 user_video: str | None = None, ref_video: str | None = None,
                 user_crop: Crop | None = None, ref_crop: Crop | None = None,
                 height: int = 640, pad_sec: float = 0.5, slow: float = 1.0) -> str:
    """Left: user frame + user skeleton (blue) + aligned pro overlay (orange).
    Right: pro frame (cropped) + pro skeleton, synced by the DTW path."""
    ue, re_ = user.events, ref.events
    t0 = user.times[ue["ADDRESS"]] - pad_sec
    t1 = user.times[ue["FINISH"]] + pad_sec
    u_frames = [i for i in range(user.frame_count) if t0 <= user.times[i] <= t1]
    path = detail["alignment"]["path"]
    u2r: dict[int, int] = {}
    for u, r in path:
        u2r.setdefault(u, r)
    def ref_of(u: int) -> int:
        if u in u2r:
            return u2r[u]
        return re_["ADDRESS"] if u < ue["ADDRESS"] else re_["FINISH"]
    r_frames = [ref_of(u) for u in u_frames]
    overlay = detail["referenceOverlay"]["landmarks"]

    ucx, ucy, ucw, uch = (user_crop.x, user_crop.y, user_crop.w, user_crop.h) if user_crop else (0, 0, user.width, user.height)
    rcx, rcy, rcw, rch = (ref_crop.x, ref_crop.y, ref_crop.w, ref_crop.h) if ref_crop else (0, 0, ref.width, ref.height)
    uw = int(round(ucw * height / uch / 2)) * 2
    rw = int(round(rcw * height / rch / 2)) * 2

    u_imgs: dict[int, np.ndarray] = {}
    if user_video:
        got, wanted = _collect_frames(user_video, [user.times[i] for i in u_frames], user_crop, height)
        for i in u_frames:
            k = int(np.argmin(np.abs(wanted - round(user.times[i], 4))))
            if k in got:
                u_imgs[i] = got[k]
    r_imgs: dict[int, np.ndarray] = {}
    if ref_video:
        rset = sorted(set(r_frames))
        got, wanted = _collect_frames(ref_video, [ref.times[r] for r in rset], ref_crop, height)
        for r in rset:
            k = int(np.argmin(np.abs(wanted - round(ref.times[r], 4))))
            if k in got:
                r_imgs[r] = got[k]

    def to_panel(norm_pts: np.ndarray, W: int, H: int, cx: int, cy: int, cw: int, ch: int, pw: int) -> np.ndarray:
        px = norm_pts * np.array([W, H], dtype=float)
        return np.stack([(px[:, 0] - cx) * pw / cw, (px[:, 1] - cy) * height / ch], axis=1)

    enc = _Encoder(out_path, uw + rw, height, user.fps / slow)
    try:
        for u, r in zip(u_frames, r_frames):
            left = u_imgs.get(u)
            left = np.full((height, uw, 3), 24, np.uint8) if left is None else left[:, :uw].copy()
            if left.shape[1] != uw:
                left = np.pad(left, ((0, 0), (0, max(0, uw - left.shape[1])), (0, 0)))[:, :uw]
            draw_skeleton(left, to_panel(user.image[u], user.width, user.height, ucx, ucy, ucw, uch, uw), USER_RGB)
            if overlay[u] is not None:
                ov = np.array([[np.nan, np.nan] if p is None else p for p in overlay[u]], dtype=float)
                draw_skeleton(left, to_panel(ov, user.width, user.height, ucx, ucy, ucw, uch, uw), REF_RGB, 2)
            right = r_imgs.get(r)
            right = np.full((height, rw, 3), 24, np.uint8) if right is None else right[:, :rw].copy()
            if right.shape[1] != rw:
                right = np.pad(right, ((0, 0), (0, max(0, rw - right.shape[1])), (0, 0)))[:, :rw]
            draw_skeleton(right, to_panel(ref.image[r], ref.width, ref.height, rcx, rcy, rcw, rch, rw), REF_RGB)
            phase = _phase_of(u, ue)
            _label(left, f"USER f{u} {user.times[u]:.2f}s {phase}", (8, 22), USER_RGB)
            _label(left, "blue=user  orange=pro(aligned)", (8, height - 12))
            _label(right, f"PRO f{r} {ref.times[r]:.2f}s", (8, 22), REF_RGB)
            enc.write(np.concatenate([left, right], axis=1))
    finally:
        enc.close()
    return out_path


def _phase_of(u: int, ev: dict[str, int]) -> str:
    if u < ev["ADDRESS"]:
        return "pre"
    for name, a, b in C.PHASES:
        if ev[a] <= u <= ev[b]:
            return name
    return "post"


# --------------------------------------------------------------------------- charts

def render_charts(result: dict, detail: dict, out_path: str) -> str:
    """Small multiples: each metric's user curve vs. DTW-aligned pro curve over the
    user's ADDRESS..FINISH, phase boundaries marked; title carries phase mean |diff|."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    _korean_font(plt)
    summary = result["summary"]
    ev = {e["event"]: e["userFrame"] for e in summary["events"]}
    t = np.asarray(detail["user"]["timeSec"], dtype=float)
    a, f = ev["ADDRESS"], ev["FINISH"]
    lo, hi = max(0, a - 5), min(len(t) - 1, f + 5)
    series = detail["timeSeries"]
    per_phase = {m["metricId"]: {p["phase"]: p["meanAbsDiff"] for p in m["phases"]} for m in summary["metrics"]}
    rel = {m["metricId"]: m["reliability"] for m in summary["metrics"]}
    n = len(series)
    cols = 3
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(cols * 4.6, rows * 3.0), squeeze=False)
    user_c = "#257de0"
    ref_c = "#f47230"
    for k, ts in enumerate(series):
        ax = axes[k // cols][k % cols]
        uv = np.array([np.nan if v is None else v for v in ts["user"]], dtype=float)
        rv = np.array([np.nan if v is None else v for v in ts["reference"]], dtype=float)
        ax.plot(t[lo:hi + 1], uv[lo:hi + 1], color=user_c, lw=2, label="사용자")
        ax.plot(t[lo:hi + 1], rv[lo:hi + 1], color=ref_c, lw=2, label="프로(정렬)")
        for name in ("ADDRESS", "TOP", "IMPACT", "FINISH"):
            ax.axvline(t[ev[name]], color="#bbbbbb", lw=1, zorder=0)
        unit = "°" if ts["unit"] == "DEGREE" else "몸통"
        pp = per_phase.get(ts["metricId"], {})
        diffs = " / ".join("-" if pp.get(p) is None else f"{pp[p]:.1f}" if unit == "°" else f"{pp[p]:.2f}"
                           for p, _, _ in C.PHASES)
        alpha = 0.55 if rel.get(ts["metricId"]) == "LOW" else 1.0
        ax.set_title(f"{Fe.METRIC_LABEL_KO[ts['metricId']]} ({unit}, {rel.get(ts['metricId'])})\n"
                     f"구간 평균|차이| T/B/D/F: {diffs}", fontsize=9, color="#191919", alpha=alpha)
        ax.tick_params(labelsize=8, colors="#666666")
        ax.grid(True, color="#eeeeee", lw=0.8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        if k == 0:
            ax.legend(fontsize=8, frameon=False, loc="best")
    for k in range(n, rows * cols):
        axes[k // cols][k % cols].axis("off")
    top_y = 0.98
    fig.suptitle(f"스윙 지표 비교 (점수 {summary['overallScore']:.1f}, 2D 투영 추정치) — 세로선: 어드레스/탑/임팩트/피니시",
                 fontsize=11, y=top_y)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out_path, dpi=110, facecolor="white")
    plt.close(fig)
    return out_path


def _korean_font(plt) -> None:
    from matplotlib import font_manager

    for name in ("NanumGothic", "Noto Sans CJK KR", "Noto Sans KR", "AppleGothic", "Malgun Gothic",
                 "UnDotum", "Baekmuk Gulim"):
        if any(name == f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    else:
        cjk = sorted({f.name for f in font_manager.fontManager.ttflist if "Sans CJK" in f.name})
        if cjk:  # .ttc collections expose one face name; all Noto CJK faces include Hangul
            plt.rcParams["font.family"] = cjk[0]
    plt.rcParams["axes.unicode_minus"] = False
