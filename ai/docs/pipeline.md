# AI 분석 파이프라인 설계 (v0.4.1, 결정 004·005 반영)

사용자 스윙 영상 1개를 받아 포즈를 추출하고, 스윙 구간을 나눈 뒤 **지표별 일반 범위 규칙으로 진단(판정·피드백)** 한 결과 JSON을 만드는 과정이다. 요청에 이전 분석(baseline)이 있으면 그 포즈 시퀀스와 DTW로 정렬해 **이전 내 스윙과의 차이**를 덤으로 계산한다.
관련 계약: [`contracts/rules/swing-metrics.catalog.json`](../../contracts/rules/swing-metrics.catalog.json)(진단 규칙 기계용 원본, 설명본 [`swing-metrics.md`](../../contracts/rules/swing-metrics.md)), [`contracts/pose/pose-sequence.md`](../../contracts/pose/pose-sequence.md), [`contracts/messages/analysis-result.schema.json`](../../contracts/messages/analysis-result.schema.json)(성공), [`contracts/messages/analysis-error.schema.json`](../../contracts/messages/analysis-error.schema.json)(실패), 입력은 백엔드 소유 [`contracts/messages/analysis-request.schema.json`](../../contracts/messages/analysis-request.schema.json)
기준 결정: [`docs/decisions/003-phase1-pm-decisions.md`](../../docs/decisions/003-phase1-pm-decisions.md) (D1 결과 반영 A, D2 `error.json` 분리, D3 15초·200MiB, D5 기타), [`docs/decisions/004-rule-based-diagnosis.md`](../../docs/decisions/004-rule-based-diagnosis.md) (D1 규칙 기반 진단, D2 뷰별 지표, D3 래그·프로 비교 보류, D4 이전 스윙 비교 선택), [`docs/decisions/005-display-and-scoring.md`](../../docs/decisions/005-display-and-scoring.md) (D1 한글 표시 문구, D2 종합·구간별 점수)

## 0. 전제와 한계 (먼저 읽을 것)

- **2D 단일 카메라**다. MediaPipe가 z(깊이)도 내주지만 단안 영상에서 추정한 값이라 골프처럼 몸이 카메라 축 방향으로 회전하는 동작에서는 믿기 어렵다. v0.1은 **이미지 평면(x, y) 좌표만** 사용한다. 따라서 모든 각도는 "실제 3D 관절 각도"가 아니라 "카메라에 투영된 각도"다. 결과 화면에도 이 점을 표시해야 한다(결과 `checks[].confidence`, 시계열 `confidence`).
- 같은 지표라도 **촬영 각도(FACE_ON / DOWN_THE_LINE)에 따라 측정 가능 여부와 신뢰도가 다르다** (6절 표, `swing-metrics.md` 3절). 현재 영상과 baseline의 `cameraView`가 다르면 baseline 비교만 건너뛴다(경고 `BASELINE_VIEW_MISMATCH`, 진단은 정상).
- 촬영 조건이 규칙의 전제다(`swing-metrics.md` 7절): 삼각대 고정, 전신이 화면 안, 카메라 높이 대략 허리~가슴, 정면(FACE_ON)은 몸통 정면에서, 후방(DOWN_THE_LINE)은 타깃 라인 뒤에서. 카메라가 비스듬하거나 기울면 각도 값이 체계적으로 틀어진다(보정하지 않음, 열린 문제). 방송 화면 녹화처럼 카메라가 움직이는 영상은 어드레스 기준 변위 지표가 무효다.
- MediaPipe는 일반 동작으로 학습된 모델이라 **임팩트 전후(빠른 팔 움직임, 모션 블러)와 백스윙 탑(팔이 머리·몸에 겹침)에서 손목·팔꿈치 오차가 커진다.** 클럽은 추적하지 않는다(클럽 헤드 궤적·페이스 각도는 범위 밖).
- 골반(hip) 랜드마크는 옷 위에서 추정되는 점이라 어깨보다 부정확하다. 골반 회전 관련 지표는 신뢰도를 낮게 둔다.
- 손잡이(오른손/왼손 골퍼)에 따라 리드(타깃 쪽) 팔·다리가 바뀐다. 분석 요청 메시지의 `handedness.user`를 쓴다. 요청 스키마 0.3.x에서는 필수이고 백엔드가 항상 채우지만, 없으면 `INVALID_REQUEST`로 실패시키지 않고 **RIGHT로 가정**한다(경고 `HANDEDNESS_ASSUMED`, 1.1의 필수 필드 검사에서 예외). baseline 손잡이는 baseline `pose.json` 값을 쓴다.

## 1. 전체 흐름

```
SQS 메시지 수신 (analysisId, video{bucket,key}, output{bucket,prefix}, cameraView, clubType, handedness?, baseline{analysisId,bucket,key}?)
  │
  ├─ (1) 입력 검증(1.1) · HeadObject로 크기 확인 · S3에서 영상 다운로드(/tmp)
  ├─ (2) 영상 디코딩 + 프레임 샘플링 (≤30fps)
  ├─ (3) MediaPipe Pose Landmarker (VIDEO 모드) → 33개 랜드마크 중 13개 사용
  ├─ (4) 결측 처리(visibility 임계값) → 짧은 구간 선형 보간 → 스무딩
  ├─ (5) 정규화 (골반 중심 원점, 몸통 길이 스케일, y축 위쪽)
  ├─ (6) 스윙 구간 분할 (ADDRESS / TAKEAWAY_END / TOP / IMPACT / FINISH 이벤트)
  ├─ (7) 특징 추출: 시계열 지표(seriesId, 6절) + 템포
  ├─ (8) ★ 규칙 평가: swing-metrics.md 규칙으로 checks[] 판정·피드백 (6.1절)
  ├─ (8') ★ 점수: 규칙 점수·감점 → 구간 점수(7개) → 종합 점수, 상위 개선 포인트 (6.2절)
  ├─ (9) [baseline 있을 때만] baseline pose.json 로드 → 구간별 DTW 정렬 → 차이 계산 → baselineComparison (7·8절)
  │       baseline 실패(없음·형식 불일치·촬영 각도 다름)는 비교만 건너뛰고 경고 BASELINE_*
  └─ (10) 성공: {prefix}pose.json → {prefix}detail.json → {prefix}result.json 순서로 저장
           처리된 실패(어느 단계든): {prefix}error.json 하나만 저장
```

### 1.1 입력 검증과 결과 키 (결정 003 D2)

- 핸들러는 `Records[0].body`(배치 크기 1)를 JSON으로 파싱한다. 모르는 필드는 무시한다(tolerant reader).
- **결과 키는 메시지의 `output.prefix`를 기준으로 만든다.** 키 규칙을 코드에 하드코딩하지 않는다.
  - 성공: `{prefix}pose.json`, `{prefix}detail.json`, `{prefix}result.json` / 실패: `{prefix}error.json`
  - `prefix`는 `results/{analysisId}/`와 정확히 같아야 하고 `/`로 끝나야 한다. `output.bucket`·`video.bucket`·(있으면) `baseline.bucket`은 환경변수 `S3_MEDIA_BUCKET`과 같아야 한다.
  - 요청에 0.2.x의 `reference`·`referenceSwingId`가 남아 있어도 무시한다(tolerant reader).
- 검증 순서와 처리:

| 검사 | 실패 시 |
|---|---|
| 본문이 JSON이 아니거나 `analysisId`·`output`을 읽을 수 없음, `output.bucket ≠ S3_MEDIA_BUCKET`, `output.prefix ≠ results/{analysisId}/` | 결과를 쓸 위치를 믿을 수 없으므로 **아무것도 쓰지 않고 예외** → SQS 재시도 후 DLQ(알람) → 백엔드 스위퍼가 FAILED |
| 요청 `schemaVersion` 불일치(1.0 이후는 major 비교, 0.x 동안은 major.minor 비교 — 0.3·0.4 Lambda는 요청 `0.3.x`만 처리. 0.2→0.3에서 `reference` 필수가 선택 `baseline`으로 바뀌었기 때문. 0.4 Lambda도 요청 형식은 그대로이고 결과만 0.4.0), 필수 필드 누락(`handedness` 제외 — 0절)·형식 위반, `video.bucket`/`baseline.bucket ≠ S3_MEDIA_BUCKET`, `video.key`가 `uploads/`로 시작하지 않음, `baseline.key`가 `results/{uuid}/pose.json` 형식이 아니거나 그 uuid ≠ `baseline.analysisId`, `baseline.analysisId` = 요청 `analysisId` | `error.json` `INVALID_REQUEST` |
| `HeadObject(video)` 404 | `VIDEO_NOT_FOUND` |
| `ContentLength > MAX_VIDEO_BYTES`(209,715,200 = 200MiB) — 다운로드하지 않음 | `VIDEO_UNSUPPORTED` (`detail.sizeBytes`) |
| (baseline 있을 때) baseline `pose.json` 404·403 / 형식·major 불일치 / `cameraView` 다름 | **실패 아님.** 진단은 계속하고 비교만 건너뜀 → `result.json` 경고 `BASELINE_NOT_FOUND` / `BASELINE_INVALID` / `BASELINE_VIEW_MISMATCH`, `baselineComparison` 없음 |

- 첫 행을 제외한 검사, 2절(길이·fps)과 4·5절(품질 게이트)의 실패는 모두 `error.json`을 쓰고 **정상 종료**한다(메시지 삭제, 재시도 없음).

### 1.2 baseline(이전 내 스윙) 시퀀스 — 결정 004 D4

- baseline = 사용자가 고른 **이전 분석의 `results/{baselineAnalysisId}/pose.json`**. 0.3 Lambda가 성공한 분석마다 쓰는 파일이다(`pose-sequence.md` 0.3.0). 원본 영상은 30일 후 지워져도 `pose.json`은 남는다.
- baseline은 요청마다 다르므로 캐시하지 않는다. 읽기 권한은 `results/*/pose.json` GET만 필요하다(클라우드 요청).
- baseline 단계의 실패는 분석 실패로 만들지 않는다(1.1 표 마지막 행). 진단이 핵심 기능이고 비교는 덤이기 때문이다.
- baseline은 두 층에서 확인한다: 백엔드가 분석 요청 시 422(BASELINE_NOT_FOUND·BASELINE_NOT_COMPLETED·BASELINE_VIEW_MISMATCH·BASELINE_POSE_UNAVAILABLE)로 사전 검증하고, 통과한 뒤에도 Lambda 실행 시점에 baseline pose.json을 읽지 못하거나 형식·촬영 각도가 맞지 않으면 분석을 실패시키지 않고 비교만 건너뛰어 result.json 경고(BASELINE_*)로 알린다. 백엔드는 baseline 결과의 `schemaVersion`이 0.3.0 이상(= 0.3 이후 Lambda가 만든 COMPLETED 분석, `pose.json` 보장)인 분석만 baseline으로 보낸다. 요청의 baseline 필드는 `baseline{analysisId, bucket, key}`(요청 스키마 0.3.x)로 1절 흐름의 입력과 같다.
- 이전 0.2 설계의 프로 기준 시퀀스 배치(`references/`)는 보류(004 D3). 배치 CLI(`build-reference`)는 v0.4.1에서 제거했다(재도입 시 git 이력에서 복원, `pose.json` 형식의 `kind: REFERENCE`는 그대로 읽힌다).

## 2. 영상 디코딩과 프레임 샘플링

- 라이브러리: OpenCV(`opencv-python-headless`) `cv2.VideoCapture` (FFmpeg 백엔드).
- **샘플링 목표: 원본 fps가 30 이하이면 전부, 그보다 높으면 약 30fps가 되도록 정수 간격으로 건너뛴다** (60fps → 2프레임마다 1개, 120fps → 4프레임마다 1개). 건너뛸 프레임은 `grab()`만 하고 `retrieve()`를 생략해 디코딩 비용을 줄인다(코덱 특성상 완전히 생략되지는 않음).
  - 이유: 몸통·팔 관절은 30fps로 충분히 따라간다. 임팩트 순간 손 속도는 30fps에서 프레임당 이동량이 크지만, 프레임을 늘려도 모션 블러 때문에 포즈 정확도가 비례해서 오르지 않고 처리 시간만 선형으로 늘어난다.
  - 24fps 미만 영상은 `VIDEO_UNSUPPORTED`로 거절한다.
- 프레임 시간은 `CAP_PROP_POS_MSEC`로 읽어 저장한다(가변 프레임레이트 영상 대비). MediaPipe VIDEO 모드는 단조 증가하는 ms 타임스탬프가 필요하므로 이 값을 그대로 쓰되, 역전되면 `이전값+1`로 보정한다.
- 해상도: 긴 변이 1280px을 넘으면 1280px로 축소한다. 모델 입력이 256×256이라 정확도 손실은 거의 없고 변환 비용이 준다.
- 회전 메타데이터: 휴대폰 세로 영상의 회전 정보는 최신 OpenCV(FFmpeg 백엔드)에서 자동 적용된다(`CAP_PROP_ORIENTATION_AUTO`). 결과에 기록하는 `width`/`height`는 **회전 적용 후** 값이다. 2단계에서 iPhone(HEVC, .mov) 세로 영상으로 반드시 확인한다.
- **길이 제한(결정 003 D3)**: 디코딩 전에 컨테이너 메타데이터(`CAP_PROP_FRAME_COUNT / CAP_PROP_FPS`, 값이 이상하면 디코딩하며 마지막 타임스탬프)로 길이를 구해 **15초(`MAX_VIDEO_SECONDS`, 기본 15) 초과면 `VIDEO_TOO_LONG`**, 1.5초 미만이면 `VIDEO_TOO_SHORT`로 `error.json`을 쓴다. 메타데이터 길이를 믿을 수 없는 영상은 디코딩 중 15초를 넘는 순간 중단하고 같은 코드로 실패한다(비용 보호). 업로드 시점에는 길이를 검사하지 않으므로(프론트가 업로드 전 안내) Lambda가 최종 방어선이다.
- **크기 제한**: 200MiB(209,715,200 bytes, `MAX_VIDEO_BYTES`). 백엔드가 presigned PUT 서명에 크기를 넣어 막고, Lambda는 1.1의 `HeadObject`로 한 번 더 확인한다.
- 허용 형식: `video/mp4`, `video/quicktime`(H.264 또는 HEVC). 사용자에게 "스윙 1회만, 앞뒤 여유 1~2초"로 촬영하도록 안내 필요(프론트).
- 슬로모션(120/240fps) 영상: 컨테이너 fps가 재생 fps(30)로 기록되는 경우가 있어 실제 시간과 어긋날 수 있다. v0.1은 컨테이너 메타데이터를 그대로 믿고, 템포 값에 경고(`warnings`)만 남긴다.

## 3. 포즈 추정: MediaPipe Pose Landmarker

### API
- **MediaPipe Tasks API의 `PoseLandmarker`를 사용한다** (`mediapipe.tasks.python.vision.PoseLandmarker`, `RunningMode.VIDEO`, `detect_for_video(image, timestamp_ms)`).
- 레거시 `mp.solutions.pose`는 2023년에 Tasks API로 대체되었고, 현재 PyPI 최신(`mediapipe` 1.2.x, 2026-11 기준) 휠에는 `mediapipe.solutions` 패키지가 아예 없다. → 레거시 예제 코드 참고 금지.
- VIDEO 모드는 이전 프레임 결과로 추적(tracking)하므로 매 프레임 사람 검출기를 돌리지 않아 IMAGE 모드보다 빠르고 프레임 간 떨림이 적다.
- 옵션: `num_poses=1`, `min_pose_detection_confidence=0.5`, `min_pose_presence_confidence=0.5`, `min_tracking_confidence=0.5`, `output_segmentation_masks=False`. 2단계에서 임계값을 조정한다.
- 출력 중 `pose_landmarks`(이미지 정규화 좌표 x, y ∈ [0,1], visibility)만 사용한다. `pose_world_landmarks`(미터 단위 3D)는 v0.1에서 쓰지 않는다(0절 이유). 다만 2단계 실험용으로 로컬 CLI에서는 덤프할 수 있게 둔다.

### 모델 선택: **full**
| 모델 | 특징 | 판단 |
|---|---|---|
| lite | 가장 빠름, 정확도 가장 낮음 | 탑·임팩트처럼 팔이 겹치는 자세에서 손목 오차가 커서 비교 지표 품질이 떨어짐 |
| **full** | 중간 | **채택.** Lambda CPU(1~2 vCPU)에서 5초 영상이 10초 안팎으로 처리될 것으로 예상되고 정확도·속도 균형이 가장 좋음 |
| heavy | 가장 정확, 레거시 벤치마크 기준 full 대비 지연 약 1.5~2배(GPU 기준) | CPU에서 지연이 더 벌어질 가능성. 2단계에서 정확도 개선 폭이 크면 재검토 |

- **모든 시퀀스를 같은 모델(full)로 추출한다.** 모델이 다르면 같은 자세라도 랜드마크 위치에 체계적 편차가 생겨 baseline 비교와 규칙 범위 판정에 섞인다. 사용한 모델·MediaPipe 버전은 `pose.json`의 `extractor`에 기록하고, baseline과 다르면 경고(`BASELINE_MODEL_MISMATCH`)를 남긴다. 모델을 바꾸면 규칙 범위(특히 경계 근처)를 다시 점검한다.
- 모델 파일(`pose_landmarker_full.task`, 수 MB)은 **컨테이너 이미지에 포함**한다(런타임 다운로드 금지). 버전 고정 URL로 빌드 시점에 받는다.

### 사용하는 랜드마크 (13개)
`nose(0)`, `left/right_shoulder(11/12)`, `left/right_elbow(13/14)`, `left/right_wrist(15/16)`, `left/right_hip(23/24)`, `left/right_knee(25/26)`, `left/right_ankle(27/28)`.
얼굴 세부점·손가락·발끝은 골프 비교에 기여가 작고 노이즈가 커서 제외한다. 정확한 목록과 순서는 계약 문서에 고정한다.
MediaPipe의 left/right는 **사람 기준(해부학적)** 좌우다.

## 4. 결측 처리 · 보간 · 스무딩 · 정규화

### 결측
- 프레임에서 사람이 검출되지 않으면 13개 전부 결측.
- 검출되었더라도 `visibility < 0.5`인 관절은 결측으로 본다.

### 보간
- 관절별로, **연속 결측 길이 ≤ 5프레임(30fps 기준 약 0.17초)** 이면 앞뒤 유효값으로 선형 보간한다. 그보다 길면 결측(`null`)으로 남긴다.
- 품질 게이트(제안 값, 2단계에서 조정):
  - 사람 검출 프레임 비율 < 60% → `POSE_NOT_DETECTED`
  - 핵심 관절(양 어깨, 양 골반, 양 손목) 중 하나라도 보간 후 결측 비율 > 20% → `LOW_POSE_QUALITY`

### 스무딩
- 관절 좌표(x, y) 시계열에 **Savitzky-Golay 필터(창 7프레임, 2차)** 를 적용한다. 이동평균보다 피크(탑·임팩트)를 덜 뭉갠다.
- SciPy 의존성을 피하려고(이미지 크기) 계수는 numpy 최소제곱으로 직접 계산한다(10줄 내외).
- 원본(스무딩 전) 좌표는 결과에 넣지 않는다. 오버레이도 스무딩된 좌표를 쓴다(떨림 감소).

### 정규화 (body 좌표계)
1. 이미지 정규화 좌표를 **픽셀로 변환**한다: `px = x·W`, `py = y·H`. (MediaPipe x, y는 각각 폭·높이로 나눈 값이라 그대로 각도를 계산하면 종횡비만큼 왜곡된다. 모든 각도 계산은 픽셀 또는 body 좌표에서 한다.)
2. **원점 = 해당 프레임의 골반 중심**(left_hip·right_hip 중점).
3. **스케일 S = 어드레스 구간의 몸통 길이 중앙값**(어깨 중점–골반 중점 거리, 픽셀). 영상 전체에 하나의 상수.
   - 매 프레임 몸통 길이로 나누면 상체를 숙이거나 회전할 때 2D 몸통 길이가 변하면서 스케일이 흔들린다. 그래서 상수로 둔다.
   - 어드레스 구간은 구간 분할 후에 알 수 있으므로, 먼저 전체 프레임 중앙값 S₀로 임시 정규화 → 구간 분할 → 어드레스 구간(어드레스 프레임 이전 최대 0.5초)으로 S를 다시 계산하는 2단계로 한다.
4. **y축을 위쪽 양수로 뒤집는다**: `bx = (px − pelvisX)/S`, `by = −(py − pelvisY)/S`.
5. 골반 중심의 이동(스웨이 등)은 원점에서 사라지므로, 변위 지표는 "어드레스 프레임 골반 위치 기준 픽셀 변위 / S"로 별도 계산한다.

### 방향 정규화 (손잡이 · 타깃 방향)
- 저장되는 좌표는 영상 그대로(미러링하지 않음)다. 규칙 평가는 손잡이·타깃 방향 부호를 지표 계산에 반영하고, baseline 비교 단계에서만 좌표를 정렬한다.
- **타깃 방향 부호**는 영상에서 자동 추정한다: FACE_ON은 어드레스에서 트레일 어깨 → 리드 어깨의 x 방향, DOWN_THE_LINE은 어드레스에서 골반 중심 → 손 중점의 x 방향(볼 쪽 = "전방").
- 현재와 baseline의 손잡이가 다르면 현재 좌표를 x 반전하고 left/right 라벨을 맞바꿔 비교한다. 결과의 `baselineComparison.orientation.mirrored`에 기록한다.

## 5. 스윙 구간 분할 (휴리스틱)

기준 신호: **손 중점 H(t)** = 양 손목 중점의 body 좌표(정규화 후, y 위쪽). 손 속도 v(t) = |H(t) − H(t−1)| × fps (몸통 길이/초).
클럽을 추적하지 않으므로 이벤트는 모두 "손·몸 기준 근사치"다. 임팩트 오차는 30fps에서 ±2프레임(약 ±0.07초) 정도를 목표로 한다.

| 이벤트 | 정의(휴리스틱) |
|---|---|
| (스윙 창) | v(t)가 최대인 프레임 주변 ±3초를 스윙 창으로 잡는다. 영상에 연습 스윙·왜글이 섞여도 가장 빠른 동작 1회를 고른다. |
| **TOP** | 최대 속도 프레임 **이전**에서 H.y가 최대인 프레임. 같은 높이가 여러 프레임이면 속도가 최소인 프레임. |
| **ADDRESS** | TOP 이전으로 거슬러 가며, H가 "정지 위치"(TOP 이전 구간 처음 0.5초의 H 중앙값)에서 0.1·S 이상 벗어나기 시작한 프레임(테이크어웨이 시작) 바로 전 프레임. 정지 구간이 없으면 창 시작 프레임 + 경고. |
| **TAKEAWAY_END** | ADDRESS~TOP 사이에서 H.y가 처음으로 `H.y(ADDRESS) + 0.4·(H.y(TOP) − H.y(ADDRESS))`를 넘는 프레임. (대략 손이 허리 높이를 지나는 시점. "리드 팔 지면 평행"을 직접 쓰지 않는 이유: DOWN_THE_LINE에서 리드 팔이 몸에 가려 불안정) |
| **IMPACT** | TOP 이후, H.y가 처음으로 H.y(ADDRESS) + 0.15 이하로 내려온 프레임을 찾고, 그 ±3프레임 안에서 H와 어드레스 손 위치의 거리가 최소인 프레임. 해당 범위에서 손 속도가 상위 20% 안이어야 유효(아니면 경고). |
| **FINISH** | 피니시 **자세**: IMPACT 이후 손이 높은 첫 구간(임팩트 높이 + 백스윙 손 상승의 35% 이상) 안에서, 손 속도가 다운스윙 피크의 15% 아래로 0.2초 이상 유지되는 시작 프레임. 없으면(연속 드릴 등) 첫 팔로스루 정점 뒤 0.6초 안에서 손이 높은 가장 느린 프레임. 둘 다 없으면 마지막 프레임 + 경고(`FINISH_NOT_CAPTURED`). (v0.4.1 변경, 13.7) |

- 순서 검증: ADDRESS < TAKEAWAY_END < TOP < IMPACT ≤ FINISH 이고, 백스윙(ADDRESS→TOP) 0.4~2.0초, 다운스윙(TOP→IMPACT) 0.15~0.6초 범위를 벗어나면 `SWING_NOT_DETECTED`.
- 구간(phase)은 이벤트 사이 구간이다: `TAKEAWAY`[ADDRESS, TAKEAWAY_END], `BACKSWING`[TAKEAWAY_END, TOP], `DOWNSWING`[TOP, IMPACT], `FOLLOW_THROUGH`[IMPACT, FINISH].
- 키프레임 비교는 ADDRESS / TOP / IMPACT / FINISH 4개 시점에서 한다(TAKEAWAY_END는 경계용).
- 사용자 시퀀스(따라서 baseline도)는 항상 자동 분할(`phases.source: AUTO`)이다. FINISH가 팔로스루 도중으로 이르게 잡히던 문제(실측: 임팩트 0.2초 뒤)는 v0.4.1에서 고쳤다(13.7).

## 6. 특징 추출

모든 각도는 **픽셀 좌표(= 종횡비 보정)에서 계산한 2D 투영 각도**, 단위 degree. 변위는 몸통 길이(S) 단위.
"리드"는 타깃 쪽(오른손 골퍼의 왼쪽), "트레일"은 반대쪽.

| metricId | 정의 | FACE_ON | DOWN_THE_LINE |
|---|---|---|---|
| `LEAD_ARM_ANGLE` | 리드 어깨–팔꿈치–손목 내각 (180 = 쭉 폄) | MEDIUM (어드레스·임팩트는 양호, 탑에서는 팔이 카메라 쪽으로 향해 단축 왜곡) | LOW (리드 팔이 몸통에 가려짐) |
| `SPINE_SIDE_BEND` | 골반 중점→어깨 중점 선이 수직에서 기운 각도, 트레일 쪽 기울기 + | MEDIUM | — (측정 불가) |
| `SPINE_FORWARD_BEND` | 같은 선의 수직 대비 각도, 볼 쪽 숙임 + | — | MEDIUM (어드레스·임팩트 양호, 회전 중에는 측면 기울기가 섞임) |
| `SHOULDER_TILT` | 어깨선이 수평에서 기운 각도, 리드 어깨가 낮으면 + | MEDIUM | — (회전과 기울기가 섞여 해석 불가) |
| `SHOULDER_TURN_EST` | 어깨 회전 추정: `arccos(clamp(w(t)/w(ADDRESS), 0, 1))`, w = 어깨 폭(x 방향) | LOW (부호 없음, 0~90°에서 포화 — 프로의 90° 이상 회전 구분 불가) | — |
| `HIP_TURN_EST` | 골반 회전 추정, 어깨와 같은 방식(골반 폭) | LOW (골반 랜드마크 자체 오차 큼) | — |
| `LEAD_KNEE_FLEX` | 180 − (리드 골반–무릎–발목 내각) | LOW (굽힘이 깊이 방향) | LOW (반대쪽 다리에 가려짐) |
| `TRAIL_KNEE_FLEX` | 트레일 쪽 동일 | LOW | MEDIUM |
| `PELVIS_SWAY` | 골반 중심의 어드레스 대비 수평 변위, 타깃 방향 + (몸통 길이) | MEDIUM | — |
| `PELVIS_THRUST` | 골반 중심의 어드레스 대비 수평 변위, 볼 방향 + (얼리 익스텐션 지표) | — | MEDIUM |
| `HEAD_SWAY` | 코의 어드레스 대비 수평 변위, 타깃 방향 + | MEDIUM | — |
| `HEAD_LIFT` | (0.3 추가) 코의 어드레스 대비 수직 변위, 위쪽 + (몸통 길이) | HIGH | HIGH |
| `PELVIS_STANCE_POSITION` | (0.3 추가) `(골반중심.x − 트레일발목.x)/(리드발목.x − 트레일발목.x)`, 0 = 트레일 발목, 1 = 리드 발목 | MEDIUM | — |
| (손 궤적) | 손 중점 궤적(body 좌표). 스칼라 지표가 아니라서 `detail.handPath`로 따로 싣는다. baseline 비교 시 차이는 정렬된 프레임 간 유클리드 거리(`baselineComparison.handPath`) | MEDIUM | MEDIUM (스윙 플레인의 대략적 근사) |

- 표의 id는 **시계열 id(`seriesId`)** 다. 판정 지표(`metricId`, 예: `PELVIS_SWAY_TOP`)는 이 시계열의 특정 시점 값·변화량으로 만들며 정의는 `swing-metrics.md`에 있다.
- 측정 불가(—)인 시계열은 `detail.timeSeries`에서 **아예 빠진다**(null로 채우지 않음). 이 표의 신뢰도는 시계열 곡선의 신뢰도이고, 판정 지표의 신뢰도는 `swing-metrics.md` 3절을 따른다(시점에 따라 다름. 예: `LEAD_ARM_ANGLE` 곡선은 MEDIUM, `LEAD_ARM_TOP` 판정은 LOW).
- 신뢰도 등급의 의미: HIGH = 2D 투영으로 실제 값을 잘 대변(v0.1에는 없음), MEDIUM = 경향 비교에는 유효하나 절대값은 수~십여 도 오차 가능, LOW = 참고용(프론트에서 흐리게 표시 권장).
- 해당 프레임에 필요한 관절이 결측이면 그 프레임의 지표 값은 `null`.

### 6.1 규칙 평가 (0.3 추가, 결정 004 D1)

입력: 시계열(6절), 이벤트(5절), 템포, 경고, `cameraView`, `clubType`, 손잡이. 출력: `result.json`의 `checks[]`, `summary`, `pipeline.rulesVersion`. 규칙의 기계용 원본은 [`contracts/rules/swing-metrics.catalog.json`](../../contracts/rules/swing-metrics.catalog.json)(설명본 `swing-metrics.md`)이고, 코드는 이 JSON을 이미지에 넣어 읽는 것을 권장한다(`rulesVersion` = `catalogVersion`). `checks[]`에는 지표마다 항목 하나만 넣는다(`metricId`는 결과 안에서 유일 — 백엔드 추이 API가 이 값으로 항목을 고른다).

1. `cameraView`로 지표 세트를 고른다(`swing-metrics.md` 3절). `WEDGE`는 `IRON` 범위.
2. 지표별 값 계산: 이벤트 시점 값(±1프레임 평균), 변화량(event − baseEvent), 또는 시간 비(템포). 필요한 관절이 null이면 `UNAVAILABLE`. 값은 단위별 정밀도(카탈로그 `scoring.valuePrecision`: DEGREE 1, TORSO_LENGTH 3, RATIO 2자리)로 **먼저 반올림**하고, 판정·점수는 반올림한 값으로 계산한다(결과만으로 재현 가능).
3. 신뢰도 = 지표 기본값 → 경고·가시성으로 낮춤(`swing-metrics.md` 2.3). `LOW`면 `INFO`.
4. 판정: GOOD / CAUTION / NEEDS_WORK, 근거 강도 C는 최대 CAUTION(`swing-metrics.md` 2.1). `deviation`으로 피드백 문구 선택. 한글 표시 문구 `verdictLabel` = 카탈로그 `verdictLabels[verdict]`, 구간 `phaseId` = 카탈로그 `metrics[].phaseId`를 함께 싣는다(결정 005 D1).
5. 점수와 `summary`: 6.2절.
6. (선택) `detail.checkOverlays`: 판정 지표를 영상 위에 그릴 기준선·측정점(예: 어드레스 골반 위치 수직선과 탑 골반 점).

비용: 지표 10개 남짓의 산술이라 처리 시간 영향 없음(< 10 ms).

### 6.2 점수 계산 (0.4 추가, 결정 005 D2)

입력: 6.1의 `checks[]`(판정·`confidence`·`phaseId`), 카탈로그 `scoring`·`phases`. 출력: `checks[].score`·`deduction`·`weight`, `summary.overallScore`·`overallUnavailableReason`·`overallUnavailableMessage`·`phaseScores[]`·`topImprovements`·`verdictCounts`. 공식의 정본은 [`swing-metrics.md`](../../contracts/rules/swing-metrics.md) 2.5(상수는 카탈로그 `scoring`) — 코드는 상수를 하드코딩하지 않고 카탈로그에서 읽는다.

1. **규칙 점수**(GOOD·CAUTION·NEEDS_WORK만): 이탈도 `d` = GOOD 경계 밖 거리 / 같은 쪽 CAUTION 띠 폭 → `s` = 100(d = 0), 100 − 40·d(0 < d ≤ 1), max(0, 60 − 60·(d − 1))(d > 1), 근거 C는 max(s, 60) → 정수 반올림(0.5 올림) → CAUTION은 최대 99, NEEDS_WORK는 최대 59. `deduction` = 100 − s. INFO·UNAVAILABLE은 `score`·`deduction`·`weight` = null.
2. **규칙 가중치** `w` = 신뢰도(2.3 조정 후 `confidence`: HIGH 1.0, MEDIUM 0.7) × 근거 강도(A 1.0, B 0.8, C 0.5), 소수 2자리.
3. **구간 점수**: 카탈로그 `phases[]` 순서로 7개 모두 만든다. 구간 안 점수 대상 규칙의 `w` 가중 평균(정수 규칙 점수 사용) → 정수 반올림. 규칙별 `phaseDeduction` = w/Σw × deduction(소수 1자리), `deductions[]`는 그 내림차순. 점수 대상이 없으면 `score` = null과 사유: 카탈로그에 그 구간 지표 없음 `NOT_MEASURED`(문구 = `phases[].unmeasuredReason`) → 이 촬영 각도 지표 없음 `NO_METRIC_FOR_VIEW` → 모두 INFO `INFO_ONLY` → 그 밖 `UNAVAILABLE`(문구 = `scoring.phaseUnavailableReasons`).
4. **종합 점수**: 점수 대상 규칙 < 4 → null(`TOO_FEW_SCORED_RULES`), 점수 있는 구간 가중치 합 < 50 → null(`LOW_PHASE_COVERAGE`), 아니면 점수 있는 구간의 `phases[].weight` 가중 평균(정수 구간 점수 사용, 재정규화) → 정수 반올림. `effectiveWeight` = weight/Σweight × 100(소수 1자리).
5. **상위 개선 포인트**: CAUTION·NEEDS_WORK 중 감점 내림차순 → `w` 내림차순 → 카탈로그 순서, 최대 3개(`swing-metrics.md` 2.4).
6. 실측 예(사용자 FACE_ON 아이언 영상): 임팩트 상체 기울기 2.6° → 39점(감점 61), 탑 골반 스웨이 −0.073 S → 82점(감점 18), 나머지 판정 지표 100점 → 구간 어드레스 100 · 백스윙 탑 95 · 임팩트 70 · 피니시 100 · 스윙 전체 100, 테이크어웨이·다운스윙 측정 불가 → 종합 89([`analysis-result.example.json`](../../contracts/messages/analysis-result.example.json)).

비용: 산술 수십 번, 처리 시간 영향 없음.

## 7. DTW 정렬 (baseline이 있을 때만)

> 0.3부터 DTW는 요청에 `baseline`이 있고 baseline을 정상적으로 읽은 경우에만 실행한다. 아래 "기준"은 baseline(이전 내 스윙)이다.

### 방식: 이벤트 앵커 piecewise DTW
- 전체 시퀀스에 DTW를 한 번 돌리면 백스윙 일부를 다운스윙에 매칭하는 식의 비정상 정렬이 생길 수 있다(자세가 비슷한 지점이 있으므로). 그래서 **구간(TAKEAWAY, BACKSWING, DOWNSWING, FOLLOW_THROUGH)마다 따로 DTW**를 돌리고 이어 붙인다. 이벤트 프레임은 서로 정확히 대응한다.
- 어드레스 이전·피니시 이후 프레임은 정렬하지 않는다(키프레임 비교만).
- 각 구간에 Sakoe-Chiba 밴드(구간 길이를 [0,1]로 맞춘 뒤 폭 0.2)를 적용해 과도한 휨을 막는다.

### 특징 벡터 (프레임당 12차원)
- 양 어깨·팔꿈치·손목 6개 관절의 **body 좌표 (x, y)**, 방향 정규화(타깃 방향 +x, 손잡이 맞춤) 적용 후.
- 각도 대신 좌표를 쓰는 이유: 단위가 통일(몸통 길이)되어 가중치 튜닝이 필요 없고, 각도는 관절이 겹칠 때 불연속이 생긴다. 하체는 상체보다 움직임이 작아 정렬 신호로 기여가 작다.
- 결측(null) 관절이 있는 프레임은 그 관절 차원을 빼고 거리를 계산한 뒤 차원 수로 보정한다.
- 거리: 유클리드.

### 구현
- **numpy로 직접 구현**한다(누적 비용 행렬 + 역추적, 밴드 적용). 구간당 길이가 수십~150프레임이라 O(N·M) 계산이 수 ms 수준이다. `dtaidistance`/`fastdtw` 같은 라이브러리는 이 규모에서 이점이 없고 의존성만 는다. 대신 pytest로 알려진 예제(같은 시퀀스를 늘린 것 → 대각 경로)를 검증한다.

## 8. 차이 계산 (baseline이 있을 때만) → `baselineComparison`

- DTW 경로로 **사용자 프레임마다 대응하는 기준 값**(여러 기준 프레임에 매칭되면 평균)을 만든다. → 시간축 곡선(사용자 시간 기준)과 오버레이에 사용.
- **키프레임 비교**: ADDRESS / TOP / IMPACT / FINISH 프레임에서 사용자 값, 기준 값, 차이(사용자 − 기준). 이벤트 프레임은 앵커이므로 DTW와 무관하게 정확히 대응한다. 노이즈를 줄이려고 이벤트 ±1프레임 평균을 쓴다.
- **구간 비교**: 구간별 정렬 쌍에 대해 평균 차이(부호 있음), 평균 절대 차이, 최대 절대 차이와 그 사용자 프레임.
- **템포**: (baseline과 무관하게 항상 계산해 `swing.tempo`와 `TEMPO_RATIO` 판정에 쓴다) 백스윙 시간(ADDRESS→TOP), 다운스윙 시간(TOP→IMPACT), 비율(백스윙/다운스윙). 투어 평균은 흔히 말하는 3:1보다 큰 3.7~3.9:1(`swing-metrics.md` 4.1). 이벤트 오차(±2프레임)를 고려하면 비율 오차가 ±0.3 정도 날 수 있다. baseline이 있으면 `baselineComparison.baselineTempo`도 싣는다.
- **규칙 지표 비교**: baseline 시퀀스에도 6.1 규칙 평가를 똑같이 돌려 `baselineComparison.checks[]`(현재 값·이전 값·차이·두 판정)를 만든다. "이전보다 개선/악화"를 보여 주는 핵심 데이터다.
- **하이라이트**: 0.3에서 제거(진단의 `summary.topImprovements`가 대신한다).
- **유사도 점수(`baselineComparison.similarityScore`, 0~100)**: 정렬된 특징 벡터 평균 거리 d에 대해 `100·exp(−d/d₀)`. 0.2의 `overallScore`를 이름만 바꿨다. **이전 스윙과 얼마나 비슷한지**일 뿐 좋고 나쁨이 아니다. 진단의 `summary.overallScore`(규칙 통과율)와 다르다.
- 결과 필드 이름은 0.2 구조를 재사용하되 `user`→`current`, `reference`→`baseline`으로 바꿨다(`analysis-result.schema.json` `$defs/baselineComparison`).

## 9. 결과 생성과 저장 (결정 003 D1·D2)

- 형식: 성공은 `contracts/messages/analysis-result.schema.json`(요약 `result.json` 약 8~15KB(0.4.0에서 구간 점수 추가) + 상세 `detail.json` 수십~수백 KB) + `pose.json`(`contracts/pose/pose-sequence.md`), 실패는 `contracts/messages/analysis-error.schema.json`(`error.json`, 1KB 미만).
- 위치: 모든 키는 메시지의 `output.prefix`(= `results/{analysisId}/`) 아래다(1.1). 버킷은 `output.bucket`. 모든 PUT에 `ContentType: application/json`.
- **저장 순서**
  - 성공: `pose.json` → `detail.json` → `result.json`(**항상 마지막**). `result.json` 생성이 S3 이벤트(`ObjectCreated`, suffix `result.json`) → 결과 큐 → 백엔드 COMPLETED 반영의 신호다. 백엔드가 이벤트를 받았을 때 `detail.json`은 이미 있다.
  - 처리된 실패: `error.json` **하나만** 쓴다. `result.json`·`detail.json`·`pose.json`은 쓰지 않는다. `error.json` 생성이 FAILED 반영의 신호다.
  - `pose.json`(사용자 시퀀스)은 0.3부터 **성공 시 항상** 쓴다. 이후 분석의 baseline이 되기 때문이다(결정 004 D4). 크기 약 50~250KB. `result.json`의 `poseRef`에 위치를 싣는다.
- **처리 상태 알림은 쓰지 않는다**(결정 003 D5). `PROCESSING`은 "백엔드가 분석 요청을 발행함"이라는 뜻이고 Lambda는 시작을 알리지 않는다. 결과 파일은 종료 상태(성공 또는 실패)만 나타낸다.
- **실패의 두 종류**
  - 처리된 실패(영상·포즈 문제 등 재시도해도 같은 결과): `error.json`을 쓰고 정상 종료 → 메시지 삭제.
  - 일시 오류(S3 5xx, 스로틀 등): 예외를 던져 SQS 재시도(최대 `maxReceiveCount`=3)에 맡긴다. 단, **마지막 시도**(`ApproximateReceiveCount ≥ MAX_RECEIVE_COUNT`)이면 `error.json`(`INTERNAL_ERROR`, `retryable: true`)을 쓴 뒤 **예외를 다시 던진다**. 사용자는 스위퍼를 기다리지 않고 바로 실패를 보고, 메시지는 여전히 DLQ로 가 알람이 울린다. `MAX_RECEIVE_COUNT`가 설정되지 않았으면 이 동작을 하지 않는다(스위퍼에 맡김).
  - 남은 실행 시간(`context.get_remaining_time_in_millis()`)이 10초 미만이 되면 처리를 멈추고 `PROCESSING_TIMEOUT`(`retryable: true`) `error.json`을 쓴다.
  - 처리하지 못한 실패(메모리 초과, 하드 타임아웃, 크래시): 파일이 안 써진 채 재시도 후 DLQ로 간다. 백엔드 타임아웃 스위퍼가 FAILED로 바꾼다.
- **멱등**: 같은 `analysisId`로 다시 실행되면(SQS 중복 전달) 같은 키를 덮어쓴다. Lambda는 `results/*`를 지울 권한이 없고 읽기는 baseline용 `results/*/pose.json`만 가지므로 이전 시도의 결과 파일을 확인·삭제하지 않는다. 드물게(일시 오류 마지막 시도와 중복 전달이 겹칠 때) `error.json`과 `result.json`이 둘 다 생길 수 있다 → 백엔드 처리 규칙 요청(`docs/agents/requests/ai-requests.md`).
- 로그: 단계별 1줄 JSON(`analysisId`, `stage`, `elapsedMs`, 실패 시 `errorCode`). 프레임별 로그·좌표 배열은 남기지 않는다.

## 10. 예상 처리 시간과 Lambda 설정 추정

> 아래는 **실측이 아닌 추정**이다. 2단계 로컬 CLI에서 프레임당 시간을 측정하고, 4단계에서 Lambda 메모리별(2048/3008MB)로 다시 잰다.

Lambda는 메모리에 비례해 CPU를 받는다(1,769MB ≈ 1 vCPU). MediaPipe CPU 추론(XNNPACK)은 코어 1~2개에서 잘 동작한다.

**5초, 30fps(150프레임), 1080p H.264 영상 기준, 메모리 2048MB(≈1.2 vCPU), x86_64**

| 단계 | 추정 시간 | 근거 |
|---|---|---|
| S3 다운로드(10~30MB) + (선택) baseline pose.json 로드 | 0.3~1초 | 같은 리전 S3 |
| 디코딩 + 축소 | 1~2초 | 1080p H.264 프레임당 5~10ms, HEVC는 1.5~2배 |
| Pose Landmarker full × 150 | 5~12초 | CPU 프레임당 30~80ms 추정(256×256 입력, VIDEO 모드라 검출기는 대부분 생략) |
| 보간·스무딩·분할·특징·규칙 평가·(선택) DTW | < 0.5초 | numpy, 프레임 수백 개 규모 |
| JSON 직렬화 + S3 업로드(pose·detail·result 3개) | < 0.5초 | 수백 KB |
| **웜 실행 합계** | **약 7~15초** | |
| 콜드 스타트 추가분 | +3~8초 | 이미지 약 1GB(압축 후 300~400MB), 라이브러리 import + 모델 로드 |

- 15초(최대 허용) 영상: 30fps로 샘플링하므로 원본이 60fps여도 **최대 약 450프레임**을 추론한다(디코딩은 원본 프레임 전부). 웜 기준 약 20~40초, 3008MB(≈1.7 vCPU)에서는 그보다 짧을 것으로 본다.
- 메모리 사용량 추정: 프레임을 한 장씩 처리하고 좌표만 보관하면 피크 400~700MB. 메모리 설정은 메모리보다 **CPU 확보 목적**이다.
- `/tmp` 사용량: 영상 1개(≤200MiB). baseline `pose.json`은 메모리로만 읽는다. 영상은 처리 후 지운다(웜 컨테이너 누적 방지).

### Lambda 설정 (결정 003 D5)

| 항목 | 시작값 | 비고 |
|---|---|---|
| 메모리 | **3008MB** | 클라우드 안. AI 추정(2048MB)보다 여유 있는 쪽으로 시작 |
| 타임아웃 | **300초** | 15초 영상 추정치(콜드 포함 50초 이하)의 6배 이상 여유. 가시성 타임아웃은 클라우드가 6배(1800초)로 맞춤 |
| `/tmp` | **1024MB** | 200MiB 영상 + 중간 파일 |
| 아키텍처 | x86_64 | arm64는 MediaPipe 동작 검증 후 재검토 |

- **위 값은 시작값이며, 2단계(로컬 CLI)에서 프레임당 시간을 재고 4단계에서 Lambda 메모리 2048/3008MB로 실측한 뒤 조정한다.** 측정 대상: 15초 영상 1080p 30fps / 1080p 60fps / (가능하면) 4K 60fps의 처리 시간과 최대 메모리(`Max Memory Used`). 결과는 `docs/agents/requests/ai-requests.md`에 기록해 클라우드에 전달한다.
- 비용 감각: 3008MB × 30~50초 ≈ 90~150 GB-초/건. 1인 사용량으로는 Lambda 상시 무료 한도에 닿지 않는다.

## 11. 이미지·의존성 메모 (2단계 구현 시)

- 베이스: `public.ecr.aws/lambda/python:3.12`. (python:3.11 Lambda 이미지는 Amazon Linux 2(glibc 2.26)라 `manylinux_2_28` 태그인 mediapipe 휠이 설치되지 않는다. 3.12부터 Amazon Linux 2023.)
- `mediapipe`는 의존성으로 `opencv-contrib-python`(GUI 포함, libGL 필요)과 `matplotlib`, `sounddevice`를 끌어온다. `mediapipe.tasks.python.vision` import 시 `cv2`와 `matplotlib`이 실제로 import된다(drawing_utils). → `pip install --no-deps mediapipe` 후 `absl-py`, `flatbuffers`, `numpy`, `matplotlib`, `opencv-python-headless`를 명시 설치해 libGL 의존과 중복 OpenCV를 피한다. 2단계에서 import 동작을 확인한다.
- SciPy 미사용(Savitzky-Golay·DTW는 numpy 구현).
- 버전 고정: `mediapipe==1.2.3`(2026-11 기준 최신, 확인 후 고정), 모델 파일 URL도 `latest`가 아닌 버전 경로로 고정.
- 이미지 크기: 압축 해제 약 1.0~1.3GB(목표 1.5GB 이하), ECR 저장(압축) 약 350~450MB 추정. `opencv-python-headless`, 빌드 도구 제외, 멀티 스테이지 빌드.
- **ECR은 최근 이미지 1~2개만 보관하는 것을 전제로 한다**(결정 003 D5, 프리티어 500MB). 이미지가 커져 2개가 500MB를 넘으면 클라우드에 알리고 1개 보관 또는 크기 축소를 택한다.
- 환경변수: `S3_MEDIA_BUCKET`, `MAX_VIDEO_BYTES`(209715200), `MAX_VIDEO_SECONDS`(15), `MAX_RECEIVE_COUNT`(3, 클라우드에 추가 요청), `LOG_LEVEL`. 모델 경로는 이미지 내부 고정.

## 12. 열린 문제 (2단계에서 검증)

1. 탑·임팩트 근처 손목 랜드마크 품질 — 나쁘면 heavy 모델 또는 이벤트 휴리스틱 보강.
2. FACE_ON 회전 추정치(`*_TURN_EST`)가 쓸 만한지 — 아니면 시계열에서도 제거.
3. `similarityScore` 보정 상수 d₀(본인 영상끼리 비교로 보정).
4. 같은 사람이 같은 스윙을 두 번 찍었을 때 지표 차이(측정 노이즈 바닥)를 재서, 규칙의 CAUTION 띠와 baseline 비교의 "차이 없음" 기준을 정한다.
5. ~~FINISH 이벤트가 이르게 잡히는 문제~~ → v0.4.1에서 "손이 높고 느려진 피니시 자세"로 수정(13.7, 사용자 영상 6.80초 → 7.13초, 골반 위치 0.87 → 1.04). 남은 점: 피니시를 0.2초도 유지하지 않고 바로 팔을 내리는 스윙은 팔로스루 정점 기반 대체 규칙을 쓴다(실영상 미검증).
6. 카메라 기울기 보정(어드레스 양 발목 선 기준) — 기울기 지표(`SHOULDER_TILT_ADDRESS`, `SPINE_TILT_IMPACT`, `SPINE_FORWARD_BEND_ADDRESS`)에 1:1로 더해지는 오차.
7. 규칙 범위의 근거 B·C 지표를 실제 사용자 데이터로 보정(`swing-metrics.md` 8절).
8. 점수 계수(CAUTION 40점·NEEDS_WORK 60점·바닥 d = 2)와 구간 가중치는 AI 설계값이다. 4번의 노이즈 바닥 측정 때 같은 스윙 반복 촬영의 종합·구간 점수 변동폭도 함께 재서 화면에 "±N점 오차 가능"을 표시할지 정한다.
9. 테이크어웨이·다운스윙 구간 지표(`swing-metrics.md` 2.6 검토 표): 클럽 샤프트 검출 또는 60fps 이상 영상에서 다시 검토.

## 13. 2단계 구현 메모 (로컬 CLI, `ai/golfswing/`)

> 13.1~13.6은 계약 0.2.x(프로 비교) 기준 1차 구현의 기록이다. 0.4.0(규칙 평가 6.1·점수 6.2·baseline 비교) 구현은 13.7.


설계와 달라졌거나 구체화한 부분만 적는다. 사용법은 [`ai/README.md`](../README.md). 13.2~13.5는 실제 영상 2개(사용자 정면 720×1280 HEVC 7.6초, 프로 쇼츠 화면 촬영 1080×1920 8.1초)와 `pose_landmarker_full.task`로 확인한 결과다.

### 13.1 구현 세부
- **스윙 선택(5절 보강)**: "최대 속도 ±3초 창" 대신 손 높이의 국소 최대점을 모두 TOP 후보로 보고, 후보마다 이벤트 5개를 구해 순서·시간 범위 검사를 통과한 것 중 점수가 가장 높은 1개를 고른다. 점수 = 0.30·탑 높이(어드레스 대비 손 상승 / 1.6 몸통) + 0.15·팔로스루 상승(/1.4) + 0.15·다운스윙 최대 손 속도(후보 중 최대 대비) + 0.10·템포(백/다운 2~5) + 0.10·어드레스 정지 + 0.10·시작 포착(ADDRESS가 클립/컷 시작에서 0.3초 이상 뒤) + 0.10·핵심 관절 가시성. 0.35 미만이면 `SWING_NOT_DETECTED`. 실패 시 로컬은 `--start/--end` 또는 `--events`(MANUAL).
- **컷(장면 전환) 처리**: 추출 중 프레임마다 48×64 회색 썸네일 차이(0~255 평균 절대차)를 구해, 6 이상이면서 앞뒤 ±2프레임 최대값의 3배 이상인 고립 스파이크를 컷으로 본다. 컷 사이 구간마다 따로 보간·스무딩하고(스무딩이 컷을 가짜 다운스윙으로 만들지 않게), 스윙 후보는 컷을 넘지 않는다. 실측: 프로 루프 지점 11.4(주변 ≤3.0), 사용자 다운스윙 최대 6.2(주변 5.9, 고립 아님).
- **팔로스루 정점 배제**: FACE_ON은 TOP 후보 시점에 손이 어깨 중심보다 타깃 쪽으로 0.25 몸통 이상 나가 있으면 버린다(타깃 방향 = 트레일→리드 어깨 x의 중앙값 부호). DOWN_THE_LINE은 정점 뒤 0.3초 평균 손 속도가 앞 0.3초보다 느리면 버린다.
- **TOP**: 손 높이 최대점 주변 ±0.03 몸통 이내 연속 구간에서 손 속도 최소 프레임(5절 "같은 높이면 속도 최소" 규칙).
- **ADDRESS**: 직전 정점(또는 컷) 이후 손이 가장 낮은 점을 정지 위치 초기값으로 두고, TOP 전에 그 위치 0.1 몸통 안에 있던 마지막 프레임을 찾은 뒤, 속도가 줄어드는 동안 최대 0.3초 거슬러 올라가 움직임 시작점으로 맞춘다. 직전 0.3초 손 속도 80분위가 1.0 몸통/초를 넘거나 시작이 포착되지 않으면 `ADDRESS_NOT_STABLE`.
- **IMPACT**: 기준 높이를 `ADDRESS + max(0.15, 0.25·손 상승)`으로 완화. 프로는 임팩트 손 높이가 어드레스보다 0.24 몸통 높아(핸드 퍼스트·골반 회전) 고정 0.15로는 임팩트를 못 찾았다.
- **FINISH**(0.2.x 구현, 13.7에서 교체): "속도가 다운스윙 피크의 10% 아래로 0.2초 유지" 또는 "임팩트 대비 (백스윙 손 상승의 50%) 이상 올라간 첫 손 높이 정점" 중 먼저 오는 프레임. 임팩트 직후 손목 블러로 생기는 +0.35 정도의 작은 봉우리를 피니시로 잡던 문제를 막았지만, 정상 스윙에서도 손이 머리 위를 지나는 팔로스루 정점(사용자 6.80초)을 피니시로 잡았다.
- **손 신호**: 이벤트 검출용 손 중점은 손목을 각각 보간한 뒤 평균한다(한쪽 손목이 가려질 때 "양손 평균 → 한 손"으로 바뀌며 생기던 가짜 급변 제거).
- **품질 게이트(4절 수정)**: (1) 영상 전체: 사람 검출 60% 이상, 어깨·골반 결측 50% 이하. (2) 선택된 스윙 ADDRESS ~ IMPACT+0.2초: 어깨·골반 각 20% 이하, 양 손목이 동시에 없는 프레임 20% 이하, 한쪽 손목 50% 이하(정면 탑에서 트레일 손목이 머리 뒤로 가려짐 — 프로 실측 오른손목 결측 24%). (3) 그 뒤 ~ FINISH: 어깨·골반만 20% 이하(피니시 손목 가림 허용 — 프로 실측 왼손목은 피니시 구간에서만 visibility < 0.5). 스윙 검출에 실패했는데 손목 결측이 20%를 넘으면 원인을 `LOW_POSE_QUALITY`로 알린다.
- **crop / trim(로컬 옵션)**: `--crop x,y,w,h`는 디코딩 후 잘라서 모델에 넣고, 랜드마크는 원본 프레임 정규화 좌표로 되돌린다(실영상 렌더로 확인, 13.4). `--start/--end`는 디코딩 구간만 줄이며 `timeSec`은 원본 영상 시각 그대로다.
- **디코딩**: OpenCV 우선, 열기·첫 프레임 디코딩 실패 시 `ffmpeg -f rawvideo -pix_fmt rgb24` 파이프 폴백. 건너뛸 프레임은 `grab()`만 한다. OpenCV 5.0은 HEVC 세로 영상을 회전 적용해 정상 디코딩했다.
- **DTW**: 거리 행렬은 브로드캐스팅으로 정확히 계산(NaN 차원 제외 후 D/유효차원으로 보정), 누적 비용은 안티대각선 단위 벡터화. 밴드로 끝점에 닿지 못하면 밴드를 넓혀 다시 계산한다. 300×300 수 ms.
- **오버레이·손 궤적**: 비교는 "정규 좌표"(타깃 +x, LEFT_* 슬롯 = 리드)에서 하고, 오버레이는 정규 좌표 → 사용자 방향·손잡이 → 사용자 몸통 길이·골반 중심으로 되돌린다.
- **pose.json 기계 검증**: 계약이 markdown이라 AI 내부 JSON Schema 사본(`golfswing/schema_files/pose-sequence.schema.json`)으로 검증한다(계약 이관 요청: ai-requests.md P2-1).

### 13.2 실영상 이벤트 (자동, 구간 지정 없음)

| 이벤트 | 프로(`--crop 40,200,860,1340`, 컷 프레임 108 = 3.60초) | 사용자 |
|---|---|---|
| ADDRESS | 135 / 4.50초 | 157 / 5.23초 |
| TAKEAWAY_END | 157 / 5.23초 | 174 / 5.80초 |
| TOP | 183 / 6.10초 | 188 / 6.27초 |
| IMPACT | 195 / 6.50초 | 198 / 6.60초 |
| FINISH | 219 / 7.30초 (v0.4.1: 218 / 7.27초) | 204 / 6.80초 (v0.4.1: **214 / 7.13초**) |
| 선택 신뢰도 | 0.99 (컷 앞 불완전 스윙 0.74는 시작 미포착으로 탈락) | 1.00 (왜글·어드레스 구간 후보는 모두 "top too low") |

- 프로 IMPACT는 프레임을 직접 보고 확인했다: 6.33초는 손이 아직 골반 높이(다운스윙), 6.43~6.47초에 손이 몸 중앙 최저점, 6.53초는 임팩트 직후. 자동값 6.50초는 시각 판단보다 1~2프레임 늦다(30fps 한계 안). 오케스트레이터 그래프 판독값 "≈6.3초"는 프레임 확인 결과 다운스윙 중간이다.
- 프로 TOP: 손 높이 정점 구간 5.93~6.13초(최대 6.07초). 6.10초는 그 구간에서 손 속도가 가장 낮은 프레임.
- 회귀 테스트: `ai/tests/test_real_videos.py`(모델 경로가 있을 때만 실행)에 ±3프레임 안팎의 허용 범위로 고정.

### 13.3 처리 시간 실측 (CPU 2코어, x86_64, `pose_landmarker_full`, mediapipe 1.2.3, XNNPACK)

| 영상 | 프레임 | 포즈 추정 ms/프레임 | 디코딩·crop·축소 포함 pose 단계 | compare 전체(영상 입력) |
|---|---|---|---|---|
| 사용자 720×1280 HEVC 7.6초 | 229 | 23.4 | 7.1초 | 9.0초 |
| 프로 1080×1920 HEVC 8.1초, crop | 242 | 22.4~23.5 | 9.9~10.3초 | (build-reference 11.6초) |

- 10절 추정(30~80ms/프레임)보다 빠르다. 15초 30fps(450프레임) 영상이면 추론 약 10.5초 + 1080p HEVC 디코딩 약 7초 ≈ 18~20초(웜, 2코어 기준). (추정, 미실측) Lambda 1.7 vCPU(3008MB)에서도 같은 자릿수로 본다. 모델 로드 시간은 따로 재지 않았다(pose 단계 시간에 포함).
- 정규화·구간 분할·DTW·비교·JSON 쓰기는 합쳐 0.3~0.8초. `render`(디버그)는 6초.

### 13.4 렌더 확인
- `side_by_side.mp4` 프레임을 직접 열어 확인: 사용자 스켈레톤이 몸 위에 정확히 겹치고, 프로 스켈레톤도 crop 영역 안에서 몸에 맞는다(= crop → 원본 좌표 복원이 맞음). DTW로 맞춘 프로 자세(주황)는 사용자 골반·몸통 길이에 맞춰 겹쳐진다.
- 프로 영상의 임팩트 직후(6.6~6.7초) 손목이 모션 블러로 몇 프레임 튄다 → 프로 `LEAD_ARM_ANGLE`이 77°까지 떨어지는 스파이크, FOLLOW_THROUGH 구간 평균 |차이| 과대. 스파이크 필터는 미구현(13.6).

### 13.5 점수·하이라이트 상수 판단
- 같은 기준 대비 정렬 거리 d(상체 6관절 12차원, 몸통 길이 단위): 프로 스윙1 vs 스윙2(같은 사람·같은 카메라, 스윙1은 앞부분이 잘린 하프 스윙) 0.62(테이크어웨이 제외 구간 0.45~0.55), 사용자 vs 프로 0.69, 사용자 vs 프로 스윙1 0.91.
- 기존 `100·exp(−d/0.5)`이면 같은 프로끼리도 약 30점이라, 측정 잡음·2D 투영 차이가 점수 대부분을 차지한다. → `100·exp(−max(0, d − 0.4)/0.5)`로 바꿨다: 같은 프로 약 74점(0.55 기준), 사용자 56.2점, 사용자 vs 하프 스윙 37점, 동일 시퀀스 100점. **표본 1쌍으로 정한 임시값**이며, 같은 사람이 같은 스윙을 2~3번 찍은 영상으로 d_floor를 다시 정해야 한다(12절 4).
- 하이라이트 기준(각도 15°, 변위 0.15 몸통)은 유지: 실측 사용자 결과에서 골반 좌우 이동(탑 −0.26, 임팩트 −0.19), 머리 좌우 이동(피니시 −0.26)이 걸렸고, 척추 측면 기울기는 모든 키프레임에서 −8~−10°로 일정한 차이(자세 차이 또는 카메라 기울기)라 기준 미만. 발목 위치는 어드레스 대비 0.03~0.10 몸통만 움직여 골반 이동은 카메라 흔들림이 아니라 실제 체중 이동으로 판단했다.

### 13.6 남은 문제
- 손목 스파이크(모션 블러) 필터, `*_TURN_EST`가 2D 폭 증가 시 0으로 포화(프로 골반 회전 곡선) — 12절 2와 함께 재검토.
- 프로 영상은 모니터를 휴대폰으로 찍은 것이라 원근 왜곡이 있고 원본 촬영 각도도 사용자와 다르다. 척추 측면 기울기의 일정한 차이 일부가 여기서 올 수 있다.
- 표본이 영상 2개뿐이라 휴리스틱 상수(0.25·0.5 비율, 컷 임계 6·3배, 점수 가중치)가 과적합일 수 있다. 다운더라인 실영상은 아직 없다.

### 13.7 계약 0.4.0 구현 (v0.4.1, 2026-12-28)

**구조**: `request.py`(요청 0.3.x 검증) → `handler.py`(메시지 1건 = Lambda 1회, `Storage` 추상화: `LocalStorage`·`S3Storage`) → `pipeline.analyze`(영상 또는 pose.json [+ baseline]) → `report.py`(결과 조립) ← `rules.py`(카탈로그 기반 측정·판정·점수) · `baseline.py`(DTW 비교) · `catalog.py`(카탈로그 로더). 프로 비교 `compare.py`·`build-reference`·`compare` 명령은 제거했다(DTW·정렬·오버레이 코드는 `baseline.py`로 이동).

- **카탈로그는 런타임에 읽는다**: 지표 목록·뷰·시점·구간·단위·범위·신뢰도·근거·피드백·판정 문구·구간 정의·점수 상수 모두 JSON에서. 코드가 아는 것은 "시점 정의대로 시계열에서 값을 읽는 방법"(`AT_EVENT`/`CHANGE`/`INTERVAL`)과 부호를 뒤집는 지표 2개(`SHOULDER_TILT_ADDRESS` = −`SHOULDER_TILT`, `TRAIL_KNEE_EXTENSION_TOP` = ADDRESS − TOP)뿐이다. 카탈로그에 구현 없는 지표가 있으면 오류(테스트가 모든 지표를 확인). 경로: `--rules` → `GOLFSWING_RULES_CATALOG` → `GOLFSWING_CONTRACTS_DIR/rules/` → 레포 `contracts/rules/`.
- **새 시계열**: `HEAD_LIFT`(코 y, 위 +, 두 뷰 HIGH), `PELVIS_STANCE_POSITION`(트레일 발목 0 ~ 리드 발목 1, FACE_ON MEDIUM). DTL 지표(`SPINE_FORWARD_BEND_ADDRESS`, `TRAIL_KNEE_EXTENSION_TOP`, `PELVIS_THRUST_IMPACT`, `FORWARD_BEND_CHANGE_IMPACT`)는 기존 시계열로 측정. 2.3 visibility 규칙용으로 시계열별 필요 관절(`features.series_joints`)을 둔다: 이벤트(±1)·기준 이벤트(±1) 프레임 중 하나라도 visibility < 0.5면 한 단계 낮춤.
- **값 반올림**: 0.5 올림(`round_half_up`). **결과는 저장되는 pose.json(좌표 소수 4자리, 시각 소수 3자리)으로 계산**한다 → 같은 pose.json으로 같은 결과가 재현되고 baseline 비교의 이전 값이 그 분석의 결과와 같다. 그래서 템포는 `frames.timeSec`(3자리)로 계산해 사용자 영상에서 3.11이 된다(계약 예시는 프레임/fps로 계산한 3.10. 판정·점수 같음).
- **측정 불가 check의 피드백**: 카탈로그에 지표별 "측정 불가" 문구가 없어 `scoring.phaseUnavailableReasons.UNAVAILABLE`를 쓴다(ai-requests.md 9절 요청).
- **checkOverlays**: 변위 지표(골반·머리 좌우/상하/볼 쪽) = 기준 이벤트 위치 기준선 + 측정점, `FINISH_BALANCE` = 두 발목 선 + 골반점, 기울기 지표 = 수직/수평 기준선 + 측정선.
- **baseline**: 읽기 실패 `BASELINE_NOT_FOUND`, JSON·스키마·major·analysisId 불일치 `BASELINE_INVALID`, 촬영 각도 다름 `BASELINE_VIEW_MISMATCH`(비교 생략), 클럽·모델 다름은 비교 후 경고. baseline 판정은 baseline 자신의 손잡이·클럽으로 같은 규칙을 적용.
- **핸들러**: 출력 위치(`analysisId`·`output.bucket`·`output.prefix`)를 믿을 수 없으면 아무것도 쓰지 않고 예외. 일시 오류는 예외(재시도), `ApproximateReceiveCount ≥ MAX_RECEIVE_COUNT`면 `INTERNAL_ERROR`(retryable) error.json을 쓴 뒤 예외. 단계 경계에서 남은 시간 < 10초면 `PROCESSING_TIMEOUT`.
- **의존성**: `pip install --no-deps mediapipe==1.2.3` 환경에서 `mediapipe.tasks.python.core.base_options`가 `certifi`를 import한다 → requirements.txt에 `certifi` 추가, `flatbuffers~=25.9`(mediapipe 요구)로 고정. CI에 MediaPipe import 스모크 단계 추가.

**FINISH 수정(12절 5)**: 사용자 영상 손 높이(몸통 길이, 골반 기준): 임팩트 6.60초 −0.43 → 6.80초 **2.03(팔로스루 중 머리 위 통과, 속도 12)** → 7.00초 1.28 → 7.13초부터 약 1.0에서 정지(속도 < 1.8). 0.2.x 규칙은 6.80초의 정점을 잡았다. 새 규칙은 "손이 높은 첫 구간 안에서 손 속도 < 피크 15%가 0.2초 유지"되는 시작 = 7.13초(프레임 214). 원본 프레임으로 확인: 6.80초는 몸통이 아직 돌아가는 중, 7.13초는 몸이 타깃을 향하고 트레일 발꿈치가 들린 피니시 자세. `FINISH_BALANCE` 0.87 → **1.04**(GOOD, 점수 100 그대로). 연속 드릴은 다음 백스윙 탑도 "높고 느림"이라 첫 high 구간으로 탐색을 제한했다. 프로 화면 녹화 FINISH 7.30 → 7.27초.

**실영상 결과**(사용자 정면 아이언, `pose_landmarker_full`, 처리 약 9초): ADDRESS 5.23 · TAKEAWAY_END 5.80 · TOP 6.27 · IMPACT 6.60 · FINISH 7.13초. 종합 **89**(계약 예시와 같음), 구간 어드레스 100 · 백스윙 탑 95 · 임팩트 70 · 피니시 100 · 스윙 전체 100 · 테이크어웨이·다운스윙 `NOT_MEASURED`. 감점: 임팩트 상체 기울기 2.6° → 39점(−61, 구간 몫 30.5), 탑 골반 스웨이 −0.073 → 82점(−18, 몫 5.5). 예시와 다른 값은 템포 3.11(예시 3.1)과 피니시 골반 위치 1.04(예시 0.87)뿐이고 둘 다 GOOD이라 점수는 같다. 자기 자신 pose.json을 baseline으로 넣으면 유사도 100, 모든 차이 0.

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1 | 2026-12-01 | 초안 |
| 0.2 | 2026-12-21 | 결정 003 반영: 입력 `output{bucket,prefix}` 기준 키 생성(1.1), 실패는 `error.json` 분리·저장 순서 명시(9절), 영상 상한 15초·200MiB(2절), 처리 상태 알림 미사용, Lambda 시작 설정 3008MB/300초//tmp 1024MB와 실측 후 조정(10절), ECR 1~2개 보관 전제·기준 영상 키 `source.{ext}`(11절·1절) |
| 0.3 | 2026-12-24 | 결정 004 반영: 프로 기준 시퀀스 필수 조건 제거, 입력 `reference` → 선택 `baseline{analysisId,bucket,key}`(이전 분석의 `pose.json`), 규칙 평가 단계(6.1, `contracts/rules/swing-metrics.md`) 추가, DTW·차이 계산은 baseline이 있을 때만(7·8절), baseline 문제는 실패가 아닌 경고 `BASELINE_*`(1.1), `pose.json` 성공 시 필수·저장 순서 pose → detail → result(9절), 시계열 `HEAD_LIFT`·`PELVIS_STANCE_POSITION` 추가, 하이라이트 제거·유사도 점수 이름 변경, 열린 문제 5~7 추가 |
| 0.3.1 | 2026-12-24 | **정합성 조정**(오케스트레이터): 규칙 원본을 기계용 `swing-metrics.catalog.json`으로(6.1), `checks[].metricId` 결과 안 유일 명시, baseline 두 층 동작(백엔드 422 사전 검증 + Lambda `BASELINE_*` 경고)과 백엔드의 0.3.0 이상 결과만 baseline 허용을 1.2에 명시, `handedness` 누락 시 `INVALID_REQUEST`가 아닌 RIGHT 가정(0절·1.1 표현 정리) |
| 0.4 | 2026-12-28 | 결정 005 반영: 점수 계산 단계(6.2) 추가 — 규칙 점수·감점·가중치, 구간 점수 7개(측정 불가 사유 코드), 종합 점수(재정규화, null 조건), 상위 개선 포인트 감점순. 규칙 평가(6.1)에 `value` 정밀도 반올림 후 판정, `verdictLabel`·`phaseId` 추가. 흐름도 (8'). 결과 스키마 0.4.0·규칙 0.2.0 기준. 열린 문제 8·9 추가 |
| 0.4.1 | 2026-12-28 | 0.4.0 구현(13.7): 카탈로그 런타임 로딩·규칙 평가·점수·baseline 비교·요청 0.3.x 핸들러, FINISH를 "손이 높고 느려진 피니시 자세"로 수정(5절 표·12절 5), 의존성 `certifi`·`flatbuffers~=25.9` |
