"""Local CLI: python -m golfswing {extract,build-reference,compare,render,synth}.

Exit codes: 0 = success (COMPLETED), 1 = handled failure (error.json written /
AnalysisError), 2 = unexpected error or bad arguments.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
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
    p.add_argument("--club-type", choices=C.CLUB_TYPES, help="default: DRIVER (extract), else from input")
    p.add_argument("--handedness", choices=C.HANDEDNESS)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="golfswing", description="Golf swing pose comparison (local)")
    ap.add_argument("-v", "--verbose", action="store_true", help="stage logs (JSON lines) on stderr")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("extract", help="video -> pose.json (USER)")
    p.add_argument("video")
    p.add_argument("-o", "--out", required=True, help="output pose.json path")
    p.add_argument("--analysis-id")
    p.add_argument("--report", help="write swing-candidate report JSON here")
    _add_video_opts(p, model_required=False)
    _add_meta_opts(p)

    p = sub.add_parser("build-reference", help="pro video (or pose.json) -> references/... + seed JSON")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--video")
    src.add_argument("--pose", help="convert an existing pose.json instead of running the model")
    p.add_argument("--out-root", required=True,
                   help="local root; files go to {out-root}/references/{proGolferId}/{referenceSwingId}/")
    p.add_argument("--pro-golfer-id", help="existing pro (default: new UUID v4)")
    p.add_argument("--reference-swing-id", help="default: new UUID v4")
    p.add_argument("--copy-source", action="store_true",
                   help="copy the video as source.{mp4|mov} next to pose.json")
    p.add_argument("--source-description")
    p.add_argument("--source-url")
    p.add_argument("--report", help="write swing-candidate report JSON here")
    _add_video_opts(p, model_required=False)
    _add_meta_opts(p, require_view=False)

    p = sub.add_parser("compare", help="user pose.json|video + reference pose.json -> result/detail or error")
    p.add_argument("--user", required=True, help="user pose.json or video file")
    p.add_argument("--ref", required=True, help="reference pose.json")
    p.add_argument("-o", "--out", required=True, help="output directory (plays output.prefix)")
    p.add_argument("--analysis-id")
    p.add_argument("--video-id")
    p.add_argument("--prefix", help="logical S3 prefix for detailRef.key (default results/{analysisId}/)")
    p.add_argument("--no-pose", action="store_true", help="do not write the optional pose.json")
    p.add_argument("--allow-user-reference", action="store_true",
                   help="allow a USER pose.json as reference (noise-floor experiments)")
    p.add_argument("--report", help="write swing-candidate report JSON here (video input)")
    _add_video_opts(p, model_required=False)
    _add_meta_opts(p, require_view=False)

    p = sub.add_parser("render", help="side-by-side skeleton mp4 + metric chart PNG")
    p.add_argument("--user-pose", required=True)
    p.add_argument("--ref-pose", required=True)
    p.add_argument("--result-dir", help="dir with result.json + detail.json (default: compute now)")
    p.add_argument("--user-video")
    p.add_argument("--ref-video")
    p.add_argument("--user-crop")
    p.add_argument("--ref-crop")
    p.add_argument("-o", "--out-dir", required=True)
    p.add_argument("--height", type=int, default=640)
    p.add_argument("--slow", type=float, default=1.0, help="playback slow-down factor")
    p.add_argument("--no-video", action="store_true")

    p = sub.add_parser("synth", help="write synthetic user/reference pose.json (no model needed)")
    p.add_argument("-o", "--out-dir", required=True)
    p.add_argument("--videos", action="store_true", help="also render stick-figure mp4s")
    return ap


# --------------------------------------------------------------------------- commands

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


def cmd_build_reference(a: argparse.Namespace) -> int:
    pro_id = _uuid(a.pro_golfer_id)
    swing_id = _uuid(a.reference_swing_id)
    source = {k: v for k, v in (("description", a.source_description), ("url", a.source_url)) if v}
    report: dict = {}
    if a.video:
        if not a.camera_view:
            raise SystemExit("--camera-view is required with --video")
        ex = P.extract_sequence(
            a.video, model=a.model, kind="REFERENCE", camera_view=a.camera_view,
            club_type=a.club_type or "DRIVER", handedness=a.handedness or "RIGHT", crop=Crop.parse(a.crop),
            start=a.start, end=a.end, max_seconds=a.max_seconds,
            manual_events=parse_events(a.events) if a.events else None, backend=a.backend,
            pro_golfer_id=pro_id, reference_swing_id=swing_id, source=source or None)
        seq = ex.sequence
        report = {"stats": ex.stats, "segmentation": ex.segmentation.report(seq.times)}
    else:
        seq = P.load_user_pose(a.pose)
        seq.kind = "REFERENCE"
        seq.analysis_id = None
        seq.pro_golfer_id, seq.reference_swing_id = pro_id, swing_id
        if a.camera_view:
            seq.camera_view = a.camera_view
        if a.handedness:
            seq.handedness = a.handedness
        if a.club_type:
            seq.club_type = a.club_type
        if source:
            seq.source = source
        if a.events:
            P.reassign_events(seq, parse_events(a.events))
    base_key = f"references/{pro_id}/{swing_id}/"
    out_dir = os.path.join(a.out_root, base_key)
    os.makedirs(out_dir, exist_ok=True)
    source_key = None
    if a.copy_source:
        src_video = a.video
        if not src_video:
            raise SystemExit("--copy-source needs --video")
        ext = os.path.splitext(src_video)[1].lower().lstrip(".")
        if ext not in ("mp4", "mov"):
            raise SystemExit("source video must be .mp4 or .mov")
        source_key = f"{base_key}source.{ext}"
        shutil.copyfile(src_video, os.path.join(a.out_root, source_key))  # upload order: source first
        seq.source_video = {"key": source_key,
                            "contentType": "video/mp4" if ext == "mp4" else "video/quicktime"}
    from golfswing import schemas

    schemas.validate(seq.to_dict(), "pose")
    pose_key = f"{base_key}pose.json"
    seq.save(os.path.join(a.out_root, pose_key))
    seed = P.seed_record(seq, pose_key, source_key)
    with open(os.path.join(out_dir, "seed.json"), "w", encoding="utf-8") as f:
        f.write(P.dump_json(seed))
    if a.report:
        report["events"] = P.summarize_events(seq)
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(P.dump_json(report))
    print(P.dump_json(seed))
    print(P.dump_json({"events": P.summarize_events(seq), "phasesSource": seq.phases_source}),
          file=sys.stderr)
    return 0


def cmd_compare(a: argparse.Namespace) -> int:
    analysis_id = _uuid(a.analysis_id)
    is_pose = a.user.lower().endswith(".json")
    outcome = P.analyze(
        a.out, analysis_id=analysis_id, video_id=_uuid(a.video_id), ref_path=a.ref,
        user_video=None if is_pose else a.user, user_pose=a.user if is_pose else None,
        camera_view=a.camera_view, club_type=a.club_type, handedness=a.handedness, model=a.model,
        crop=Crop.parse(a.crop), start=a.start, end=a.end, max_seconds=a.max_seconds,
        manual_events=parse_events(a.events) if a.events else None, write_pose=not a.no_pose,
        prefix=a.prefix, allow_user_reference=a.allow_user_reference)
    if a.report and outcome.segmentation:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(P.dump_json(outcome.segmentation))
    out = {"status": outcome.status, "files": outcome.files}
    if outcome.error_code:
        out["errorCode"] = outcome.error_code
    else:
        with open(os.path.join(a.out, "result.json"), encoding="utf-8") as f:
            res = json.load(f)
        s = res["summary"]
        out["overallScore"] = s["overallScore"]
        out["tempo"] = s["tempo"]
        out["highlights"] = [h["message"] for h in s["highlights"]]
        out["warnings"] = [w["code"] for w in res.get("warnings", [])]
    print(P.dump_json(out))
    return 0 if outcome.status == "COMPLETED" else 1


def cmd_render(a: argparse.Namespace) -> int:
    from golfswing import render as R
    from golfswing.compare import CompareRequest, compare
    from golfswing.sequence import PoseSequence

    user = PoseSequence.load(a.user_pose)
    ref = PoseSequence.load(a.ref_pose)
    if a.result_dir:
        with open(os.path.join(a.result_dir, "result.json"), encoding="utf-8") as f:
            result = json.load(f)
        with open(os.path.join(a.result_dir, "detail.json"), encoding="utf-8") as f:
            detail = json.load(f)
    else:
        req = CompareRequest(analysis_id=user.analysis_id or str(uuid.uuid4()), video_id=str(uuid.uuid4()),
                             camera_view=user.camera_view, club_type=user.club_type,
                             user_handedness=user.handedness)
        result, detail = compare(user, ref, req, allow_user_reference=True)
    os.makedirs(a.out_dir, exist_ok=True)
    out = {"chart": R.render_charts(result, detail, os.path.join(a.out_dir, "metrics.png"))}
    if not a.no_video:
        t0 = time.perf_counter()
        out["video"] = R.render_video(user, ref, detail, os.path.join(a.out_dir, "side_by_side.mp4"),
                                      user_video=a.user_video, ref_video=a.ref_video,
                                      user_crop=Crop.parse(a.user_crop), ref_crop=Crop.parse(a.ref_crop),
                                      height=a.height, slow=a.slow)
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
    r_sw = make_swing(swings=[SwingSpec(top_deg=-90, finish_deg=90), SwingSpec(top_deg=-155),
                              SwingSpec(top_deg=-100)], continuous=True, noise=0.001, seed=2,
                      width=1080, height=1920)
    user, _ = build_sequence(raw_from_synthetic(u_sw), kind="USER", camera_view="FACE_ON",
                             club_type="IRON", handedness="RIGHT", extractor=ext,
                             analysis_id=str(uuid.uuid4()))
    ref, seg = build_sequence(raw_from_synthetic(r_sw), kind="REFERENCE", camera_view="FACE_ON",
                              club_type="IRON", handedness="RIGHT", extractor=ext,
                              pro_golfer_id=str(uuid.uuid4()), reference_swing_id=str(uuid.uuid4()))
    up, rp = os.path.join(a.out_dir, "user_pose.json"), os.path.join(a.out_dir, "ref_pose.json")
    user.save(up)
    ref.save(rp)
    out = {"user": up, "ref": rp, "refSelectedSwing": seg.events, "refCandidates": len(seg.candidates)}
    if a.videos:
        render_video(u_sw, os.path.join(a.out_dir, "user_synth.mp4"))
        render_video(r_sw, os.path.join(a.out_dir, "ref_synth.mp4"))
        out["videos"] = ["user_synth.mp4", "ref_synth.mp4"]
    print(P.dump_json(out))
    return 0


COMMANDS = {"extract": cmd_extract, "build-reference": cmd_build_reference, "compare": cmd_compare,
            "render": cmd_render, "synth": cmd_synth}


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
