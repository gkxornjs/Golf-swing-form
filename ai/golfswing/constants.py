"""Fixed values shared by the pipeline (contracts/pose/pose-sequence.md section 1)."""

JOINTS = [
    "NOSE",
    "LEFT_SHOULDER",
    "RIGHT_SHOULDER",
    "LEFT_ELBOW",
    "RIGHT_ELBOW",
    "LEFT_WRIST",
    "RIGHT_WRIST",
    "LEFT_HIP",
    "RIGHT_HIP",
    "LEFT_KNEE",
    "RIGHT_KNEE",
    "LEFT_ANKLE",
    "RIGHT_ANKLE",
]
N_JOINTS = len(JOINTS)

# MediaPipe Pose Landmarker indices of the 13 joints above (same order).
MEDIAPIPE_INDICES = [0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]

SKELETON_EDGES = [
    [1, 2], [1, 3], [3, 5], [2, 4], [4, 6],
    [1, 7], [2, 8], [7, 8],
    [7, 9], [9, 11], [8, 10], [10, 12],
]

NOSE = 0
L_SHOULDER, R_SHOULDER = 1, 2
L_ELBOW, R_ELBOW = 3, 4
L_WRIST, R_WRIST = 5, 6
L_HIP, R_HIP = 7, 8
L_KNEE, R_KNEE = 9, 10
L_ANKLE, R_ANKLE = 11, 12

# Swapping anatomical left/right labels (used for handedness mirroring).
LR_SWAP = [0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11]

CORE_JOINTS = [L_SHOULDER, R_SHOULDER, L_HIP, R_HIP, L_WRIST, R_WRIST]

EVENTS = ["ADDRESS", "TAKEAWAY_END", "TOP", "IMPACT", "FINISH"]
KEYFRAME_EVENTS = ["ADDRESS", "TOP", "IMPACT", "FINISH"]
PHASES = [
    ("TAKEAWAY", "ADDRESS", "TAKEAWAY_END"),
    ("BACKSWING", "TAKEAWAY_END", "TOP"),
    ("DOWNSWING", "TOP", "IMPACT"),
    ("FOLLOW_THROUGH", "IMPACT", "FINISH"),
]

CAMERA_VIEWS = ("FACE_ON", "DOWN_THE_LINE")
CLUB_TYPES = ("DRIVER", "IRON", "WEDGE")
HANDEDNESS = ("RIGHT", "LEFT")

# --- Tunables (pipeline.md; "2단계에서 조정" values) ---------------------------
TARGET_FPS = 30.0
MIN_SOURCE_FPS = 24.0
MAX_LONG_SIDE_PX = 1280
MAX_VIDEO_SECONDS = 15.0
MIN_VIDEO_SECONDS = 1.5
MAX_VIDEO_BYTES = 209_715_200

VISIBILITY_THRESHOLD = 0.5
MAX_INTERP_GAP = 5
SAVGOL_WINDOW = 7
SAVGOL_ORDER = 2

MIN_DETECTED_RATIO = 0.6
MAX_CORE_MISSING_RATIO = 0.2

ADDRESS_SCALE_WINDOW_SEC = 0.5
BACKSWING_SEC_RANGE = (0.4, 2.0)
DOWNSWING_SEC_RANGE = (0.15, 0.6)

DTW_BAND = 0.2
# overallScore = 100 * exp(-max(0, d - SCORE_D_FLOOR) / SCORE_D0), d = mean aligned upper-body
# distance (torso lengths). Phase-2 measurements (2 real clips, pipeline.md 13):
#   pro swing 1 vs swing 2 (same golfer, same camera)  d = 0.62 (0.45-0.55 w/o truncated takeaway)
#   user vs pro                                        d = 0.69
#   user vs pro's truncated half swing                 d = 0.91
# Without the floor (old d0 = 0.5) the same golfer scored ~30, i.e. measurement/pose noise
# dominated the scale. Provisional; recalibrate with same-person repeat videos.
SCORE_D_FLOOR = 0.4
SCORE_D0 = 0.5

HIGHLIGHT_THRESHOLD = {"DEGREE": 15.0, "TORSO_LENGTH": 0.15}
