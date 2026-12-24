# AI 분석 파이프라인 설계 (v0.2.1, 2단계 구현 메모 포함)

사용자 스윙 영상 1개와 프로 기준 포즈 시퀀스 1개를 받아, 시간 정렬 후 구간별 관절 각도·위치 차이를 계산해 결과 JSON을 만드는 과정이다.
관련 계약: [`contracts/pose/pose-sequence.md`](../../contracts/pose/pose-sequence.md), [`contracts/messages/analysis-result.schema.json`](../../contracts/messages/analysis-result.schema.json)(성공), [`contracts/messages/analysis-error.schema.json`](../../contracts/messages/analysis-error.schema.json)(실패), 입력은 백엔드 소유 [`contracts/messages/analysis-request.schema.json`](../../contracts/messages/analysis-request.schema.json)
기준 결정: [`docs/decisions/003-phase1-pm-decisions.md`](../../docs/decisions/003-phase1-pm-decisions.md) (D1 결과 반영 A, D2 `error.json` 분리, D3 15초·200MiB, D5 기타)

## 0. 전제와 한계 (먼저 읽을 것)

- **2D 단일 카메라**다. MediaPipe가 z(깊이)도 내주지만 단안 영상에서 추정한 값이라 골프처럼 몸이 카메라 축 방향으로 회전하는 동작에서는 믿기 어렵다. v0.1은 **이미지 평면(x, y) 좌표만** 사용한다. 따라서 모든 각도는 "실제 3D 관절 각도"가 아니라 "카메라에 투영된 각도"다. 결과 화면에도 이 점을 표시해야 한다(결과의 `reliability` 필드).
- 같은 지표라도 **촬영 각도(FACE_ON / DOWN_THE_LINE)에 따라 측정 가능 여부와 신뢰도가 다르다** (5절 표). 사용자 영상과 기준 시퀀스의 `cameraView`가 다르면 비교하지 않는다(`CAMERA_VIEW_MISMATCH`).
- 촬영 조건이 비슷해야 비교가 의미 있다: 삼각대 고정, 전신이 화면 안, 카메라 높이 대략 허리~가슴, 정면(FACE_ON)은 몸통 정면에서, 후방(DOWN_THE_LINE)은 타깃 라인 뒤에서. 카메라가 비스듬하면 각도 값이 체계적으로 틀어진다(보정하지 않음).
- MediaPipe는 일반 동작으로 학습된 모델이라 **임팩트 전후(빠른 팔 움직임, 모션 블러)와 백스윙 탑(팔이 머리·몸에 겹침)에서 손목·팔꿈치 오차가 커진다.** 클럽은 추적하지 않는다(클럽 헤드 궤적·페이스 각도는 범위 밖).
- 골반(hip) 랜드마크는 옷 위에서 추정되는 점이라 어깨보다 부정확하다. 골반 회전 관련 지표는 신뢰도를 낮게 둔다.
- 손잡이(오른손/왼손 골퍼)에 따라 리드(타깃 쪽) 팔·다리가 바뀐다. 분석 요청 메시지의 선택 필드 `handedness.user`를 쓰고, 없으면 **RIGHT로 가정**한다(경고 `HANDEDNESS_ASSUMED`). 기준 손잡이는 `pose.json` 값을 쓴다.

## 1. 전체 흐름

```
SQS 메시지 수신 (analysisId, video{bucket,key}, reference{bucket,key}, output{bucket,prefix}, cameraView, clubType, handedness?)
  │
  ├─ (1) 입력 검증(1.1) · HeadObject로 크기 확인 · S3에서 영상 다운로드(/tmp) · 기준 pose.json 로드(웜 컨테이너 캐시)
  ├─ (2) 영상 디코딩 + 프레임 샘플링 (≤30fps)
  ├─ (3) MediaPipe Pose Landmarker (VIDEO 모드) → 33개 랜드마크 중 13개 사용
  ├─ (4) 결측 처리(visibility 임계값) → 짧은 구간 선형 보간 → 스무딩
  ├─ (5) 정규화 (골반 중심 원점, 몸통 길이 스케일, y축 위쪽)
  ├─ (6) 스윙 구간 분할 (ADDRESS / TAKEAWAY_END / TOP / IMPACT / FINISH 이벤트)
  ├─ (7) 특징 추출 (관절 각도·변위, 촬영 각도별 지표 선택)
  ├─ (8) 구간별 DTW 정렬 (이벤트를 앵커로 쓰는 piecewise DTW)
  ├─ (9) 구간별·키프레임별 차이 계산, 템포, 하이라이트
  └─ (10) 성공: {prefix}detail.json → {prefix}result.json 순서로 저장
           처리된 실패(어느 단계든): {prefix}error.json 하나만 저장
```

### 1.1 입력 검증과 결과 키 (결정 003 D2)

- 핸들러는 `Records[0].body`(배치 크기 1)를 JSON으로 파싱한다. 모르는 필드는 무시한다(tolerant reader).
- **결과 키는 메시지의 `output.prefix`를 기준으로 만든다.** 키 규칙을 코드에 하드코딩하지 않는다.
  - 성공: `{prefix}detail.json`, `{prefix}result.json` / 실패: `{prefix}error.json` / 선택: `{prefix}pose.json`
  - `prefix`는 `results/{analysisId}/`와 정확히 같아야 하고 `/`로 끝나야 한다. `output.bucket`·`video.bucket`·`reference.bucket`은 환경변수 `S3_MEDIA_BUCKET`과 같아야 한다.
- 검증 순서와 처리:

| 검사 | 실패 시 |
|---|---|
| 본문이 JSON이 아니거나 `analysisId`·`output`을 읽을 수 없음, `output.bucket ≠ S3_MEDIA_BUCKET`, `output.prefix ≠ results/{analysisId}/` | 결과를 쓸 위치를 믿을 수 없으므로 **아무것도 쓰지 않고 예외** → SQS 재시도 후 DLQ(알람) → 백엔드 스위퍼가 FAILED |
| 요청 `schemaVersion` 불일치(1.0 이후는 major 비교, 0.x 동안은 major.minor 비교 — 현재 `0.2.x`만 처리. 0.1→0.2에서 `output` 형식이 바뀌었기 때문), 필수 필드 누락·형식 위반, `video.bucket`/`reference.bucket ≠ S3_MEDIA_BUCKET`, `video.key`가 `uploads/`·`reference.key`가 `references/`로 시작하지 않음 | `error.json` `INVALID_REQUEST` |
| `HeadObject(video)` 404 | `VIDEO_NOT_FOUND` |
| `ContentLength > MAX_VIDEO_BYTES`(209,715,200 = 200MiB) — 다운로드하지 않음 | `VIDEO_UNSUPPORTED` (`detail.sizeBytes`) |
| 기준 `pose.json` 404 / 형식·major 불일치 | `REFERENCE_NOT_FOUND` / `REFERENCE_INVALID` |
| 요청 `cameraView` ≠ 기준 `cameraView` | `CAMERA_VIEW_MISMATCH` |

- 첫 행을 제외한 검사, 2절(길이·fps)과 4·5절(품질 게이트)의 실패는 모두 `error.json`을 쓰고 **정상 종료**한다(메시지 삭제, 재시도 없음).

### 1.2 기준 시퀀스

기준(프로) 시퀀스는 같은 (2)~(6) 코드를 **오프라인 배치 스크립트**로 1회 돌려 `references/{proGolferId}/{referenceSwingId}/pose.json`으로 저장하고, 나란히 보기용 원본 영상은 같은 폴더의 `source.{ext}`(`mp4`/`mov`)로 올린다(결정 003 D5, 배치 출력은 `contracts/pose/pose-sequence.md` 9절). 기준 시퀀스는 구간 경계를 사람이 확인·수정할 수 있다(`phases.source: MANUAL`). 런타임에는 기준 영상을 다시 처리하지 않는다.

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

- **사용자·기준 시퀀스 모두 같은 모델(full)로 추출한다.** 모델이 다르면 같은 자세라도 랜드마크 위치에 체계적 편차가 생겨 비교 결과에 섞인다. 기준 시퀀스는 오프라인이라 heavy를 쓸 수도 있지만 일관성을 우선한다. 사용한 모델·MediaPipe 버전은 `pose.json`의 `extractor`에 기록하고, 다르면 경고를 남긴다.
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
- 저장되는 좌표는 영상 그대로(미러링하지 않음)다. 비교 단계에서만 정렬한다.
- **타깃 방향 부호**는 영상에서 자동 추정한다: FACE_ON은 어드레스에서 트레일 어깨 → 리드 어깨의 x 방향, DOWN_THE_LINE은 어드레스에서 골반 중심 → 손 중점의 x 방향(볼 쪽 = "전방").
- 사용자와 기준의 손잡이가 다르면(왼손 사용자 vs 오른손 프로) 사용자 좌표를 x 반전하고 left/right 라벨을 맞바꿔 비교한다. 결과의 `summary.orientation.mirrored`에 기록한다.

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
| **FINISH** | IMPACT 이후 v(t)가 처음으로 피크 속도의 10% 아래로 떨어져 0.2초 이상 유지되는 시작 프레임. 영상이 먼저 끝나면 마지막 프레임 + 경고(`FINISH_NOT_CAPTURED`). |

- 순서 검증: ADDRESS < TAKEAWAY_END < TOP < IMPACT ≤ FINISH 이고, 백스윙(ADDRESS→TOP) 0.4~2.0초, 다운스윙(TOP→IMPACT) 0.15~0.6초 범위를 벗어나면 `SWING_NOT_DETECTED`.
- 구간(phase)은 이벤트 사이 구간이다: `TAKEAWAY`[ADDRESS, TAKEAWAY_END], `BACKSWING`[TAKEAWAY_END, TOP], `DOWNSWING`[TOP, IMPACT], `FOLLOW_THROUGH`[IMPACT, FINISH].
- 키프레임 비교는 ADDRESS / TOP / IMPACT / FINISH 4개 시점에서 한다(TAKEAWAY_END는 경계용).
- 기준 시퀀스는 같은 휴리스틱으로 자동 분할한 뒤 사람이 영상을 보며 확인·수정한다.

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
| (손 궤적) | 손 중점 궤적(body 좌표). 차이는 정렬된 프레임 간 유클리드 거리. 스칼라 지표가 아니라서 `metricId`가 아닌 결과의 `summary.handPath` / `detail.handPath`로 따로 싣는다 | MEDIUM | MEDIUM (스윙 플레인의 대략적 근사) |

- 측정 불가(—)인 지표는 결과에서 **아예 빠진다**(null로 채우지 않음). `reliability`는 결과에 그대로 실린다.
- 신뢰도 등급의 의미: HIGH = 2D 투영으로 실제 값을 잘 대변(v0.1에는 없음), MEDIUM = 경향 비교에는 유효하나 절대값은 수~십여 도 오차 가능, LOW = 참고용(프론트에서 흐리게 표시 권장).
- 해당 프레임에 필요한 관절이 결측이면 그 프레임의 지표 값은 `null`.

## 7. DTW 정렬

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

## 8. 차이 계산

- DTW 경로로 **사용자 프레임마다 대응하는 기준 값**(여러 기준 프레임에 매칭되면 평균)을 만든다. → 시간축 곡선(사용자 시간 기준)과 오버레이에 사용.
- **키프레임 비교**: ADDRESS / TOP / IMPACT / FINISH 프레임에서 사용자 값, 기준 값, 차이(사용자 − 기준). 이벤트 프레임은 앵커이므로 DTW와 무관하게 정확히 대응한다. 노이즈를 줄이려고 이벤트 ±1프레임 평균을 쓴다.
- **구간 비교**: 구간별 정렬 쌍에 대해 평균 차이(부호 있음), 평균 절대 차이, 최대 절대 차이와 그 사용자 프레임.
- **템포**: 백스윙 시간(ADDRESS→TOP), 다운스윙 시간(TOP→IMPACT), 비율(백스윙/다운스윙). 프로는 보통 3:1 안팎. 이벤트 오차(±2프레임)를 고려하면 비율 오차가 ±0.3 정도 날 수 있다.
- **하이라이트**: 신뢰도 LOW 지표를 제외하고, 키프레임 차이를 지표별 기준값(각도 15°, 변위 0.15 몸통 길이 — 2단계에서 조정)으로 나눈 값이 큰 순서로 최대 3개. severity는 기준값의 1배↑ `MINOR`, 2배↑ `MAJOR`.
- **유사도 점수(overallScore, 0~100)**: 정렬된 특징 벡터 평균 거리 d에 대해 `100·exp(−d/d₀)`. d₀는 2단계에서 프로 영상끼리·본인 영상끼리 비교해 보정한다. **절대적인 실력 지표가 아니라 같은 기준 대비 상대 비교용**임을 결과 화면에 명시해야 한다.

## 9. 결과 생성과 저장 (결정 003 D1·D2)

- 형식: 성공은 `contracts/messages/analysis-result.schema.json`(요약 `result.json` 수 KB + 상세 `detail.json` 수십~수백 KB), 실패는 `contracts/messages/analysis-error.schema.json`(`error.json`, 1KB 미만).
- 위치: 모든 키는 메시지의 `output.prefix`(= `results/{analysisId}/`) 아래다(1.1). 버킷은 `output.bucket`. 모든 PUT에 `ContentType: application/json`.
- **저장 순서**
  - 성공: `detail.json` → `result.json`(**항상 마지막**). `result.json` 생성이 S3 이벤트(`ObjectCreated`, suffix `result.json`) → 결과 큐 → 백엔드 COMPLETED 반영의 신호다. 백엔드가 이벤트를 받았을 때 `detail.json`은 이미 있다.
  - 처리된 실패: `error.json` **하나만** 쓴다. `result.json`·`detail.json`은 쓰지 않는다. `error.json` 생성이 FAILED 반영의 신호다.
  - 선택 `pose.json`(사용자 시퀀스, 디버깅·재분석용)은 성공 시 `detail.json`보다 먼저 쓴다. 크기 약 50~250KB.
- **처리 상태 알림은 쓰지 않는다**(결정 003 D5). `PROCESSING`은 "백엔드가 분석 요청을 발행함"이라는 뜻이고 Lambda는 시작을 알리지 않는다. 결과 파일은 종료 상태(성공 또는 실패)만 나타낸다.
- **실패의 두 종류**
  - 처리된 실패(영상·포즈·기준 문제 등 재시도해도 같은 결과): `error.json`을 쓰고 정상 종료 → 메시지 삭제.
  - 일시 오류(S3 5xx, 스로틀 등): 예외를 던져 SQS 재시도(최대 `maxReceiveCount`=3)에 맡긴다. 단, **마지막 시도**(`ApproximateReceiveCount ≥ MAX_RECEIVE_COUNT`)이면 `error.json`(`INTERNAL_ERROR`, `retryable: true`)을 쓴 뒤 **예외를 다시 던진다**. 사용자는 스위퍼를 기다리지 않고 바로 실패를 보고, 메시지는 여전히 DLQ로 가 알람이 울린다. `MAX_RECEIVE_COUNT`가 설정되지 않았으면 이 동작을 하지 않는다(스위퍼에 맡김).
  - 남은 실행 시간(`context.get_remaining_time_in_millis()`)이 10초 미만이 되면 처리를 멈추고 `PROCESSING_TIMEOUT`(`retryable: true`) `error.json`을 쓴다.
  - 처리하지 못한 실패(메모리 초과, 하드 타임아웃, 크래시): 파일이 안 써진 채 재시도 후 DLQ로 간다. 백엔드 타임아웃 스위퍼가 FAILED로 바꾼다.
- **멱등**: 같은 `analysisId`로 다시 실행되면(SQS 중복 전달) 같은 키를 덮어쓴다. Lambda는 `results/*`를 읽거나 지울 권한이 없으므로 이전 시도의 파일을 확인·삭제하지 않는다. 드물게(일시 오류 마지막 시도와 중복 전달이 겹칠 때) `error.json`과 `result.json`이 둘 다 생길 수 있다 → 백엔드 처리 규칙 요청(`docs/agents/requests/ai-requests.md`).
- 로그: 단계별 1줄 JSON(`analysisId`, `stage`, `elapsedMs`, 실패 시 `errorCode`). 프레임별 로그·좌표 배열은 남기지 않는다.

## 10. 예상 처리 시간과 Lambda 설정 추정

> 아래는 **실측이 아닌 추정**이다. 2단계 로컬 CLI에서 프레임당 시간을 측정하고, 4단계에서 Lambda 메모리별(2048/3008MB)로 다시 잰다.

Lambda는 메모리에 비례해 CPU를 받는다(1,769MB ≈ 1 vCPU). MediaPipe CPU 추론(XNNPACK)은 코어 1~2개에서 잘 동작한다.

**5초, 30fps(150프레임), 1080p H.264 영상 기준, 메모리 2048MB(≈1.2 vCPU), x86_64**

| 단계 | 추정 시간 | 근거 |
|---|---|---|
| S3 다운로드(10~30MB) + pose.json 로드 | 0.3~1초 | 같은 리전 S3 |
| 디코딩 + 축소 | 1~2초 | 1080p H.264 프레임당 5~10ms, HEVC는 1.5~2배 |
| Pose Landmarker full × 150 | 5~12초 | CPU 프레임당 30~80ms 추정(256×256 입력, VIDEO 모드라 검출기는 대부분 생략) |
| 보간·스무딩·분할·특징·DTW | < 0.5초 | numpy, 프레임 수백 개 규모 |
| JSON 직렬화 + S3 업로드 | < 0.5초 | 수백 KB |
| **웜 실행 합계** | **약 7~15초** | |
| 콜드 스타트 추가분 | +3~8초 | 이미지 약 1GB(압축 후 300~400MB), 라이브러리 import + 모델 로드 |

- 15초(최대 허용) 영상: 30fps로 샘플링하므로 원본이 60fps여도 **최대 약 450프레임**을 추론한다(디코딩은 원본 프레임 전부). 웜 기준 약 20~40초, 3008MB(≈1.7 vCPU)에서는 그보다 짧을 것으로 본다.
- 메모리 사용량 추정: 프레임을 한 장씩 처리하고 좌표만 보관하면 피크 400~700MB. 메모리 설정은 메모리보다 **CPU 확보 목적**이다.
- `/tmp` 사용량: 영상 1개(≤200MiB) + 기준 pose.json 캐시(수백 KB). 영상은 처리 후 지운다(웜 컨테이너 누적 방지).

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
2. FACE_ON 회전 추정치(`*_TURN_EST`)가 쓸 만한지 — 아니면 v0.2에서 제거.
3. `overallScore` 보정 상수 d₀와 하이라이트 기준값.
4. 같은 사람이 같은 스윙을 두 번 찍었을 때 지표 차이(측정 노이즈 바닥)를 재서, 그보다 작은 차이는 "차이 없음"으로 표시하는 기준 마련.

## 13. 2단계 구현 메모 (로컬 CLI, `ai/golfswing/`)

설계와 달라졌거나 구체화한 부분만 적는다. 사용법은 [`ai/README.md`](../README.md).

- **스윙 선택(5절 보강)**: "최대 속도 ±3초 창" 대신 손 높이의 국소 최대점을 모두 TOP 후보로 보고, 후보마다 이벤트 5개를 구해 순서·시간 범위 검사를 통과한 것 중 점수가 가장 높은 1개를 고른다. 점수 = 0.35·탑 높이(어드레스 대비 손 상승 / 1.6 몸통) + 0.20·팔로스루 상승(/1.4) + 0.20·다운스윙 최대 손 속도(후보 중 최대 대비) + 0.10·템포(백/다운 2~5) + 0.05·어드레스 정지 + 0.10·핵심 관절 가시성. 0.35 미만이면 `SWING_NOT_DETECTED`. 실패 시 로컬은 `--start/--end` 또는 `--events`(MANUAL)로 지정.
- **팔로스루 정점 배제**: FACE_ON은 TOP 후보 시점에 손이 어깨 중심보다 타깃 쪽으로 0.25 몸통 이상 나가 있으면 버린다(타깃 방향 = 트레일→리드 어깨 x의 중앙값 부호). DOWN_THE_LINE은 정점 뒤 0.3초 평균 손 속도가 앞 0.3초보다 느리면 버린다.
- **ADDRESS**: 직전 정점 이후 손이 가장 낮은 점을 정지 위치 초기값으로 두고, TOP 전에 그 위치 0.1 몸통 안에 있던 마지막 프레임을 찾은 뒤, 속도가 줄어드는 동안 최대 0.3초 거슬러 올라가 움직임 시작점으로 맞춘다. 직전 0.3초 손 속도 80분위가 1.0 몸통/초를 넘으면 `ADDRESS_NOT_STABLE`.
- **FINISH**: "속도가 피크의 10% 아래로 0.2초 유지" 또는 "임팩트 후 손 높이 정점(임팩트 대비 +0.3 몸통 이상)" 중 먼저 오는 프레임. 연속 드릴은 정착하지 않으므로 후자가 쓰인다. 둘 다 없으면 마지막 프레임 + `FINISH_NOT_CAPTURED`.
- **crop / trim(로컬 옵션)**: `--crop x,y,w,h`는 디코딩 후 잘라서 모델에 넣고, 랜드마크는 원본 프레임 정규화 좌표로 되돌린다. `--start/--end`는 디코딩 구간만 줄이며 `timeSec`은 원본 영상 시각 그대로다.
- **디코딩**: OpenCV 우선, 열기·첫 프레임 디코딩 실패 시 `ffmpeg -f rawvideo -pix_fmt rgb24` 파이프 폴백. 건너뛸 프레임은 `grab()`만 한다.
- **DTW**: 거리 행렬은 브로드캐스팅으로 정확히 계산(NaN 차원 제외 후 D/유효차원으로 보정), 누적 비용은 안티대각선 단위 벡터화. 밴드로 끝점에 닿지 못하면 밴드를 넓혀 다시 계산한다. 300×300 수 ms.
- **유사도 점수**: d = 정렬 경로 전체의 프레임 거리 평균(상체 12차원, 몸통 길이 단위), d₀ = 0.5(임시).
- **오버레이·손 궤적**: 비교는 "정규 좌표"(타깃 +x, LEFT_* 슬롯 = 리드)에서 하고, 오버레이는 정규 좌표 → 사용자 방향·손잡이 → 사용자 몸통 길이·골반 중심으로 되돌린다.
- **pose.json 기계 검증**: 계약이 markdown이라 AI 내부 JSON Schema 사본(`golfswing/schema_files/pose-sequence.schema.json`)으로 검증한다(계약 이관 요청: ai-requests.md P2-1).
- **미검증**: 실제 모델 추론(모델 파일 미확보). 프레임당 추론 시간, 임계값(가시성 0.5, 품질 게이트, 점수 상수)은 모델 확보 후 조정.

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1 | 2026-12-01 | 초안 |
| 0.2 | 2026-12-21 | 결정 003 반영: 입력 `output{bucket,prefix}` 기준 키 생성(1.1), 실패는 `error.json` 분리·저장 순서 명시(9절), 영상 상한 15초·200MiB(2절), 처리 상태 알림 미사용, Lambda 시작 설정 3008MB/300초//tmp 1024MB와 실측 후 조정(10절), ECR 1~2개 보관 전제·기준 영상 키 `source.{ext}`(11절·1절) |
| 0.2.1 | 2026-12-24 | 2단계 구현 메모(13절): 여러 스윙 후보 평가·선택, 팔로스루 정점 배제, ADDRESS·FINISH 규칙 구체화, crop/trim, 디코딩 폴백, DTW 구현 세부 |
