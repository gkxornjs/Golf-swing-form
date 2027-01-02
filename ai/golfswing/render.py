"""Debug/demo rendering from result.json + detail.json (not part of the Lambda path).

* render_summary: PNG of the diagnosis - overall score, the 7 phase scores (bars),
  per-rule score/deduction per phase, top improvements.
* render_video: skeleton overlay mp4 (current swing blue, baseline orange when the
  result has a baseline comparison), check overlays at their frames, event labels.
Uses OpenCV for drawing, ffmpeg (libx264) to encode when available (falls back to
OpenCV mp4v), matplotlib (Agg) for the PNG.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap
from typing import Iterable

import numpy as np

from golfswing import constants as C
from golfswing.video_io import Crop, iter_frames, probe_video

# palette (dataviz reference instance): series slot 1/2, status colors, text inks
USER_RGB = (0x25, 0x7D, 0xE0)
BASE_RGB = (0xF4, 0x72, 0x30)
STATUS_HEX = {"GOOD": "#0aac23", "CAUTION": "#fbb315", "NEEDS_WORK": "#dc3c3d",
              "INFO": "#9c9c9c", "UNAVAILABLE": "#c2c2c2"}
STATUS_RGB = {k: tuple(int(v[i:i + 2], 16) for i in (1, 3, 5)) for k, v in STATUS_HEX.items()}
TEXT, TEXT2, GRID, BASELINE, BAR = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0"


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


def _label(img: np.ndarray, text: str, org: tuple[int, int], color=(255, 255, 255), scale: float = 0.55) -> None:
    import cv2

    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    x, y = org
    cv2.rectangle(img, (x - 4, y - th - 5), (x + tw + 4, y + base + 2), (20, 20, 20), -1)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def _fit(img: np.ndarray, h: int) -> np.ndarray:
    import cv2

    s = h / img.shape[0]
    return cv2.resize(img, (max(2, int(round(img.shape[1] * s / 2)) * 2), h), interpolation=cv2.INTER_AREA)


class _Encoder:
    def __init__(self, path: str, w: int, h: int, fps: float) -> None:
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


def _pts(frame: list | None) -> np.ndarray:
    if frame is None:
        return np.full((13, 2), np.nan)
    return np.array([[np.nan, np.nan] if p is None else p for p in frame], dtype=float)


def _phase_of(u: int, ev: dict[str, int]) -> str:
    if u < ev["ADDRESS"]:
        return "pre"
    for name, a, b in C.PHASES:
        if ev[a] <= u <= ev[b]:
            return name
    return "post"


def render_video(result: dict, detail: dict, out_path: str, *, video: str | None = None,
                 crop: Crop | None = None, height: int = 720, pad_sec: float = 0.5,
                 slow: float = 1.0, overlay_hold_sec: float = 0.4) -> str:
    """Original frames (or dark background) + skeleton, baseline overlay, check overlays."""
    vid = detail["video"]
    W, H = vid["width"], vid["height"]
    times = np.asarray(detail["timeSec"], dtype=float)
    ev = detail["events"]
    fps = float(vid["fps"])
    frames = [i for i in range(len(times))
              if times[ev["ADDRESS"]] - pad_sec <= times[i] <= times[ev["FINISH"]] + pad_sec]
    cx, cy, cw, ch = (crop.x, crop.y, crop.w, crop.h) if crop else (0, 0, W, H)
    pw = int(round(cw * height / ch / 2)) * 2

    imgs: dict[int, np.ndarray] = {}
    if video:
        got, wanted = _collect_frames(video, [times[i] for i in frames], crop, height)
        for i in frames:
            k = int(np.argmin(np.abs(wanted - round(times[i], 4))))
            if k in got:
                imgs[i] = got[k]

    def to_panel(norm: np.ndarray) -> np.ndarray:
        px = norm * np.array([W, H], dtype=float)
        return np.stack([(px[:, 0] - cx) * pw / cw, (px[:, 1] - cy) * height / ch], axis=1)

    base_ov = (detail.get("baseline") or {}).get("overlay", {}).get("landmarks")
    checks = {c["metricId"]: c for c in result["checks"]}
    hold = max(1, int(round(overlay_hold_sec * fps)))
    overlays = detail.get("checkOverlays", [])
    s = result["summary"]
    overall = s["overallScore"]
    phase_line = " ".join(f"{p['phaseId'][:3]}:{p['score'] if p['score'] is not None else '-'}"
                          for p in s["phaseScores"])
    enc = _Encoder(out_path, pw, height, fps / slow)
    import cv2

    try:
        for u in frames:
            img = imgs.get(u)
            img = np.full((height, pw, 3), 24, np.uint8) if img is None else img[:, :pw].copy()
            if img.shape[1] != pw:
                img = np.pad(img, ((0, 0), (0, max(0, pw - img.shape[1])), (0, 0)))[:, :pw]
            draw_skeleton(img, to_panel(_pts(detail["landmarks"][u])), USER_RGB)
            if base_ov is not None and base_ov[u] is not None:
                draw_skeleton(img, to_panel(_pts(base_ov[u])), BASE_RGB, 2)
            y = height - 14
            for ov in overlays:
                if not (ov["frame"] <= u < ov["frame"] + hold):
                    continue
                c = checks.get(ov["metricId"])
                col = STATUS_RGB.get(c["verdict"] if c else "INFO", (255, 255, 255))
                for sh in ov["shapes"]:
                    pts = to_panel(np.array(sh["points"], dtype=float)).astype(int)
                    if sh["kind"] == "LINE":
                        dash = (200, 200, 200) if sh["role"] == "BASE" else col
                        cv2.line(img, tuple(pts[0]), tuple(pts[1]), dash, 2, cv2.LINE_AA)
                    else:
                        cv2.circle(img, tuple(pts[0]), 7, col, -1, cv2.LINE_AA)
                        cv2.circle(img, tuple(pts[0]), 7, (255, 255, 255), 2, cv2.LINE_AA)
                if c:
                    sc = "" if c["score"] is None else f" {c['score']}"
                    _label(img, f"{c['metricId']} {c['value']} {c['verdict']}{sc}", (8, y), col, 0.45)
                    y -= 22
            names = [e for e in C.EVENTS if ev[e] == u]
            _label(img, f"f{u} {times[u]:.2f}s {_phase_of(u, ev)}" + (f"  [{names[0]}]" if names else ""),
                   (8, 22), USER_RGB)
            _label(img, f"overall {overall if overall is not None else '-'}  {phase_line}", (8, 46), scale=0.42)
            if base_ov is not None:
                _label(img, "blue=current  orange=baseline(aligned)", (8, 68), scale=0.42)
            enc.write(img)
    finally:
        enc.close()
    return out_path


# --------------------------------------------------------------------------- summary PNG

def _korean_font(plt) -> None:
    from matplotlib import font_manager

    names = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("NanumGothic", "Noto Sans CJK KR", "Noto Sans KR", "AppleGothic", "Malgun Gothic"):
        if name in names:
            plt.rcParams["font.family"] = name
            break
    else:
        cjk = sorted(n for n in names if "Sans CJK" in n)
        if cjk:  # .ttc collections expose one face name; all Noto CJK faces include Hangul
            plt.rcParams["font.family"] = cjk[0]
    plt.rcParams["axes.unicode_minus"] = False


def render_summary(result: dict, detail: dict, out_path: str) -> str:
    """Overall score -> phase score bars (with per-rule deductions) -> top improvements."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    _korean_font(plt)
    s = result["summary"]
    phases = s["phaseScores"]
    checks = result["checks"]
    by_phase = {p["phaseId"]: [c for c in checks if c["phaseId"] == p["phaseId"]] for p in phases}
    rows = len(phases)
    fig = plt.figure(figsize=(12.5, 9.8), facecolor="white")
    gs = fig.add_gridspec(2, 2, height_ratios=[rows * 1.0, 3.2], width_ratios=[1.0, 1.5],
                          left=0.03, right=0.98, top=0.80, bottom=0.03, hspace=0.18, wspace=0.05)

    # ---- header: hero number + context
    ov = s["overallScore"]
    fig.text(0.03, 0.955, "종합 점수", fontsize=12, color=TEXT2, va="top")
    fig.text(0.03, 0.93, "–" if ov is None else f"{ov}", fontsize=40, color=TEXT, va="top", weight="bold")
    sub = s["overallUnavailableMessage"] if ov is None else "규칙 범위에 드는 정도(실력 점수 아님, 2D 영상 추정치)"
    ev = {e["event"]: e["timeSec"] for e in result["swing"]["events"]}
    t = result["swing"]["tempo"]
    fig.text(0.13, 0.925, sub, fontsize=10.5, color=TEXT2, va="top")
    fig.text(0.13, 0.895,
             f"{result['cameraView']} · {result['clubType']} · {result['handedness']['value']}"
             f"{'(가정)' if result['handedness']['assumed'] else ''} · 규칙 {result['pipeline']['rulesVersion']} · "
             f"이벤트(초) 어드레스 {ev['ADDRESS']:.2f} / 탑 {ev['TOP']:.2f} / 임팩트 {ev['IMPACT']:.2f} / "
             f"피니시 {ev['FINISH']:.2f} · 템포 {t['ratio']}:1", fontsize=9.5, color=TEXT2, va="top")
    warns = [w["code"] for w in result.get("warnings", [])]
    if "baselineComparison" in result:
        warns.append(f"이전 스윙 유사도 {result['baselineComparison']['similarityScore']}")
    if warns:
        fig.text(0.13, 0.872, "경고·비교: " + ", ".join(warns), fontsize=9, color=TEXT2, va="top")

    # ---- phase score bars (magnitude, one hue)
    ax = fig.add_subplot(gs[0, 0])
    ypos = np.arange(rows)[::-1]
    for y, p in zip(ypos, phases):
        ax.barh(y, 100, height=0.56, color="#f3f3f3", zorder=1)
        if p["score"] is not None:
            ax.barh(y, p["score"], height=0.56, color=BAR, zorder=2)
            ax.text(min(p["score"], 100) + 1.5, y, f"{p['score']}", va="center", fontsize=11, color=TEXT,
                    weight="bold", zorder=3)
        else:
            ax.text(2, y, f"측정 불가 · {p['unavailableReason']}", va="center", fontsize=9, color=TEXT2, zorder=3)
        eff = f"{p['effectiveWeight']}%" if p["effectiveWeight"] is not None else "—"
        ax.text(-2, y + 0.08, p["label"], ha="right", va="center", fontsize=11, color=TEXT)
        ax.text(-2, y - 0.3, f"가중치 {p['weight']} → {eff}", ha="right", va="center", fontsize=8, color=TEXT2)
    ax.set_xlim(0, 112)
    ax.set_ylim(-0.6, rows - 0.4)
    ax.set_yticks([])
    ax.set_xticks([0, 50, 100])
    ax.tick_params(labelsize=8, colors=TEXT2, length=0)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color(BASELINE)
    ax.set_title("구간별 점수", loc="left", fontsize=11, color=TEXT, pad=6, x=-0.35)
    ax.set_position([0.17, ax.get_position().y0, 0.23, ax.get_position().height])

    # ---- per-phase rule rows (aligned with bars)
    ax2 = fig.add_subplot(gs[0, 1])
    ax2.set_xlim(0, 1)
    ax2.set_ylim(-0.6, rows - 0.4)
    ax2.axis("off")
    ax2.set_title("규칙별 점수(감점) · 판정 · 구간 감점 몫", loc="left", fontsize=11, color=TEXT, pad=6)
    for y, p in zip(ypos, phases):
        items = by_phase[p["phaseId"]]
        if not items:
            msg = p["unavailableMessage"] or ""
            ax2.text(0.0, y, textwrap.shorten(msg, 70, placeholder="…"), va="center", fontsize=8.5, color=TEXT2)
            continue
        share = {d["metricId"]: d["phaseDeduction"] for d in p["deductions"]}
        n = len(items)
        for k, c in enumerate(items):
            yy = y + 0.3 - k * (0.6 / max(1, n - 1)) if n > 1 else y
            ax2.scatter([0.008], [yy], s=40, color=STATUS_HEX[c["verdict"]], zorder=3)
            val = "—" if c["value"] is None else f"{c['value']}"
            score = "점수 제외" if c["score"] is None else (f"{c['score']}점" if not c["deduction"] else f"{c['score']}점(−{c['deduction']})")
            sh = f" · 몫 {share[c['metricId']]}" if c["metricId"] in share else ""
            ax2.text(0.025, yy, f"{c['label']}  {val}  {c['verdictLabel']}  {score}{sh}", va="center",
                     fontsize=8.6, color=TEXT if c["score"] is not None else TEXT2)

    # ---- top improvements
    ax3 = fig.add_subplot(gs[1, :])
    ax3.axis("off")
    ax3.set_title("상위 개선 포인트(감점 큰 순)", loc="left", fontsize=11, color=TEXT, pad=4)
    tops = s["topImprovements"]
    if not tops:
        ax3.text(0.0, 0.85, "눈에 띄는 개선 포인트가 없습니다.", fontsize=10, color=TEXT2, va="top")
    for k, tp in enumerate(tops):
        y0 = 0.9 - k * 0.32
        ax3.scatter([0.006], [y0 - 0.03], s=60, color=STATUS_HEX[tp["verdict"]])
        ax3.text(0.018, y0, f"{k + 1}. {tp['label']} — {tp['verdictLabel']} {tp['score']}점(−{tp['deduction']})",
                 fontsize=10.5, color=TEXT, va="top", weight="bold")
        ax3.text(0.018, y0 - 0.1, "\n".join(textwrap.wrap(tp["feedback"], 95)), fontsize=9.2, color=TEXT2, va="top")
    ax3.set_xlim(0, 1)
    ax3.set_ylim(0, 1)
    fig.savefig(out_path, dpi=110, facecolor="white")
    plt.close(fig)
    return out_path
