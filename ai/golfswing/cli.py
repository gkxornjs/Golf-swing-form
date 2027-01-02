"""Local CLI: python -m golfswing {analyze,extract,handle,render,synth}.

Exit codes: 0 = success (COMPLETED), 1 = handled failure (error.json written /
AnalysisError), 2 = unexpected error or bad arguments.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import uuid

from golfswing import constants as C
from golfswing import pipeline as P
from golfswing.errors import AnalysisError
from golfswing.segment import parse_events
from golfswing.video_io import Crop


def _uuid(text: str | None) -> str:
    if not text:
        return str(uuid.uuid4())
    u = uuid.UUID(text)
    return str(u)


def _add_video_opts(p: argparse.ArgumentParser, model_required: bool) -> None:
    p.add_argument("--model", required=model_required, default=os.environ.get("GOLFSWING_POSE_MODEL"),
                   help="MediaPipe PoseLandmarker .task file (default: $GOLFSWING_POSE_MODEL)")
    p.add_argument("--crop", help="x,y,w,h region of interest in source pixels (after rotation)")
    p.add_argument("--start", type=float, help="start time in seconds (manual swing window)")
    p.add_argument("--end", type=float, help="end time in seconds (manual swing window)")
    p.add_argument("--max-seconds", type=float, default=C.MAX_VIDEO_SECONDS,
                   help="maximum (trimmed) video length, default 15")
    p.add_argument("--backend", choices=["opencv", "ffmpeg"], help="force a decoder (default: auto)")
    p.add_argument("--events", help="manual events as frame indices: "
                   "ADDRESS=..,TAKEAWAY_END=..,TOP=..,IMPACT=..,FINISH=.. (phases.source=MANUAL)")


def _add_meta_opts(p: argparse.ArgumentParser, require_view: bool = True) -> None:
    p.add_argument("--camera-view", choices=C.CAMERA_VIEWS, required=require_view)
    p.add_argument("--club-type", choices=C.CLUB_TYPES,
                   help="selects club-specific rule ranges (WEDGE uses IRON ranges); "
                        "required for analyze --video, extract default DRIVER")
    p.add_argument("--handedness", choices=C.HANDEDNESS,
                   help="omit -> RIGHT assumed + HANDEDNESS_ASSUMED warning (video input)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="golfswing", description="Golf swing rule-based diagnosis (local)")
    ap.add_argument("-v", "--verbose", action="store_true", help="stage logs (JSON lines) on stderr")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("analyze", help="video (or pose.json) [+ baseline pose.json] -> result folder "
                       "(pose.json, detail.json, result.json | error.json)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--video", help="user swing video (needs --model / $GOLFSWING_POSE_MODEL)")
    src.add_argument("--pose", help="existing pose.json instead of a video (model-free)")
    p.add_argument("--baseline", help="previous analysis pose.json to compare with (optional)")
    p.add_argument("--baseline-analysis-id", help="default: analysisId inside the baseline file")
    p.add_argument("-o", "--out", required=True, help="output directory (plays output.prefix)")
    p.add_argument("--analysis-id")
    p.add_argument("--video-id")
    p.add_argument("--prefix", help="logical S3 prefix for detailRef/poseRef keys (default results/{analysisId}/)")
    p.add_argument("--rules", help="rule catalog JSON (default: $GOLFSWING_RULES_CATALOG or "
                   "contracts/rules/swing-metrics.catalog.json)")
    p.add_argument("--report", help="write swing-candidate report JSON here (video input)")
    _add_video_opts(p, model_required=False)
    _add_meta_opts(p, require_view=False)

    p = sub.add_parser("extract", help="video -> pose.json (USER), for debugging")
    p.add_argument("video")
    p.add_argument("-o", "--out", required=True, help="output pose.json path")
    p.add_argument("--analysis-id")
    p.add_argument("--report", help="write swing-candidate report JSON here")
    _add_video_opts(p, model_required=False)
    _add_meta_opts(p)

    p = sub.add_parser("handle", help="run one analysis-request message against a local storage root "
                       "(Lambda flow: {root}/{bucket}/{key})")
    p.add_argument("message", help="request message JSON file (SQS body)")
    p.add_argument("--storage-root", required=True)
    p.add_argument("--media-bucket", help="expected bucket (S3_MEDIA_BUCKET); default: no bucket check")
    p.add_argument("--model", default=os.environ.get("GOLFSWING_POSE_MODEL"))
    p.add_argument("--rules")
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--max-receive-count", type=int)

    p = sub.add_parser("render", help="result summary PNG (phase scores) + skeleton overlay mp4")
    p.add_argument("--result-dir", required=True, help="dir with result.json + detail.json")
    p.add_argument("--video", help="original video for the skeleton overlay (else dark background)")
    p.add_argument("--crop", help="x,y,w,h crop used at extraction (only to frame the overlay)")
    p.add_argument("-o", "--out-dir", required=True)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--slow", type=float, default=1.0, help="playback slow-down factor")
    p.add_argument("--no-video", action="store_true")

    p = sub.add_parser("synth", help="write synthetic user/baseline pose.json (no model needed)")
    p.add_argument("-o", "--out-dir", required=True)
    p.add_argument("--videos", action="store_true", help="also render stick-figure mp4s")
    return ap


# --------------------------------------------------------------------------- commands

def cmd_analyze(a: argparse.Namespace) -> int:
    analysis_id = _uuid(a.analysis_id)
    view, club, hand = a.camera_view, a.club_type, a.handedness
    pose = None
    if a.pose:
        pose = P.load_user_pose(a.pose)
        view, club = view or pose.camera_view, club or pose.club_type
        hand = hand or pose.handedness
    elif not (view and club):
        raise ValueError("--camera-view and --club-type are required with --video")
    baseline = None
    base_id = a.baseline_analysis_id
    if a.baseline:
        try:
            with open(a.baseline, "rb") as f:
                baseline = f.read()
        except FileNotFoundError:
            baseline = None  # -> BASELINE_NOT_FOUND warning, like the Lambda
        if baseline is not None and not base_id:
            try:
                base_id = json.loads(baseline).get("analysisId")
            except ValueError:
                base_id = None
    outcome = P.analyze(
        a.out, analysis_id=analysis_id, video_id=_uuid(a.video_id), camera_view=view, club_type=club,
        handedness=hand, video=a.video, pose=pose, baseline=baseline, baseline_requested=bool(a.baseline),
        baseline_analysis_id=base_id, model=a.model, crop=Crop.parse(a.crop), start=a.start, end=a.end,
        max_seconds=a.max_seconds, manual_events=parse_events(a.events) if a.events else None,
        prefix=a.prefix, catalog=a.rules)
    if a.report and outcome.segmentation:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(P.dump_json(outcome.segmentation))
    print(P.dump_json(_outcome_summary(outcome, a.out)))
    return 0 if outcome.status == "COMPLETED" else 1


def _outcome_summary(outcome: P.AnalyzeOutcome, out_dir: str | None) -> dict:
    out: dict = {"status": outcome.status, "files": outcome.files}
    if outcome.error_code:
        out["errorCode"] = outcome.error_code
        return out
    if out_dir:
        with open(os.path.join(out_dir, "result.json"), encoding="utf-8") as f:
            res = json.load(f)
        s = res["summary"]
        out["overallScore"] = s["overallScore"]
        if s["overallScore"] is None:
            out["overallUnavailableReason"] = s["overallUnavailableReason"]
        out["phaseScores"] = {p["phaseId"]: p["score"] if p["score"] is not None else p["unavailableReason"]
                              for p in s["phaseScores"]}
        out["topImprovements"] = [f"{t['label']}: {t['verdictLabel']} {t['score']}점(-{t['deduction']})"
                                  for t in s["topImprovements"]]
        out["events"] = {e["event"]: e["timeSec"] for e in res["swing"]["events"]}
        out["warnings"] = [w["code"] for w in res.get("warnings", [])]
        if "baselineComparison" in res:
            out["baselineSimilarity"] = res["baselineComparison"]["similarityScore"]
    return out


def cmd_extract(a: argparse.Namespace) -> int:
    ex = P.extract_sequence(
        a.video, model=a.model, kind="USER", camera_view=a.camera_view, club_type=a.club_type or "DRIVER",
        handedness=a.handedness or "RIGHT", crop=Crop.parse(a.crop), start=a.start, end=a.end,
        max_seconds=a.max_seconds, manual_events=parse_events(a.events) if a.events else None,
        backend=a.backend, analysis_id=_uuid(a.analysis_id))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    size = ex.sequence.save(a.out)
    report = {"pose": os.path.abspath(a.out), "sizeBytes": size, "stats": ex.stats,
              "segmentation": ex.segmentation.report(ex.sequence.times)}
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(P.dump_json(report))
    print(P.dump_json({"pose": report["pose"], "events": P.summarize_events(ex.sequence),
                       "confidence": round(ex.segmentation.confidence, 3),
                       "warnings": ex.segmentation.warnings, "stats": ex.stats}))
    return 0


def cmd_handle(a: argparse.Namespace) -> int:
    from golfswing.handler import HandlerConfig, handle_message
    from golfswing.storage import LocalStorage

    with open(a.message, encoding="utf-8") as f:
        body = f.read()
    cfg = HandlerConfig(media_bucket=a.media_bucket, model=a.model, catalog=a.rules,
                        max_receive_count=a.max_receive_count)
    outcome = handle_message(body, LocalStorage(a.storage_root), cfg, attempt=a.attempt)
    print(P.dump_json(_outcome_summary(outcome, None)))
    return 0 if outcome.status == "COMPLETED" else 1


def cmd_render(a: argparse.Namespace) -> int:
    from golfswing import render as R

    with open(os.path.join(a.result_dir, "result.json"), encoding="utf-8") as f:
        result = json.load(f)
    with open(os.path.join(a.result_dir, "detail.json"), encoding="utf-8") as f:
        detail = json.load(f)
    os.makedirs(a.out_dir, exist_ok=True)
    out = {"summary": R.render_summary(result, detail, os.path.join(a.out_dir, "summary.png"))}
    if not a.no_video:
        t0 = time.perf_counter()
        out["video"] = R.render_video(result, detail, os.path.join(a.out_dir, "skeleton.mp4"),
                                      video=a.video, crop=Crop.parse(a.crop), height=a.height, slow=a.slow)
        out["videoSec"] = round(time.perf_counter() - t0, 1)
    print(P.dump_json(out))
    return 0


def cmd_synth(a: argparse.Namespace) -> int:
    from golfswing import PIPELINE_VERSION
    from golfswing.sequence import build_sequence, raw_from_synthetic
    from golfswing.synthetic import SwingSpec, make_swing, render_video

    os.makedirs(a.out_dir, exist_ok=True)
    ext = {"pipelineVersion": PIPELINE_VERSION, "mediapipeVersion": "synthetic", "model": "synthetic"}
    u_sw = make_swing(waggle_sec=1.5, noise=0.002, seed=1,
                      swings=[SwingSpec(top_deg=-130, backswing_sec=0.75, downswing_sec=0.3)])
    b_sw = make_swing(noise=0.002, seed=2, swings=[SwingSpec(top_deg=-150, backswing_sec=0.9,
                                                             downswing_sec=0.26)])
    user, _ = build_sequence(raw_from_synthetic(u_sw), kind="USER", camera_view="FACE_ON",
                             club_type="IRON", handedness="RIGHT", extractor=ext,
                             analysis_id=str(uuid.uuid4()))
    base, _ = build_sequence(raw_from_synthetic(b_sw), kind="USER", camera_view="FACE_ON",
                             club_type="IRON", handedness="RIGHT", extractor=ext,
                             analysis_id=str(uuid.uuid4()))
    up, bp = os.path.join(a.out_dir, "user_pose.json"), os.path.join(a.out_dir, "baseline_pose.json")
    user.save(up)
    base.save(bp)
    out = {"user": up, "baseline": bp, "userEvents": user.events, "baselineEvents": base.events}
    if a.videos:
        render_video(u_sw, os.path.join(a.out_dir, "user_synth.mp4"))
        render_video(b_sw, os.path.join(a.out_dir, "baseline_synth.mp4"))
        out["videos"] = ["user_synth.mp4", "baseline_synth.mp4"]
    print(P.dump_json(out))
    return 0


COMMANDS = {"analyze": cmd_analyze, "extract": cmd_extract, "handle": cmd_handle, "render": cmd_render,
            "synth": cmd_synth}


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(message)s",
                        stream=sys.stderr)
    try:
        return COMMANDS[a.cmd](a)
    except AnalysisError as e:
        print(P.dump_json({"status": "FAILED", "errorCode": e.code, "message": e.message,
                           "detail": e.detail}), file=sys.stderr)
        return 1
    except (ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
