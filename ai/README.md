# ai — 스윙 포즈 추출·비교 파이프라인 (2단계: 로컬 CLI)

> ⚠️ **현재 상태**: 이 코드는 계약 **0.2.x(프로 스윙 비교)** 기준 1차 구현입니다. 결정 004·005의 규칙 평가·구간별 점수(결과 스키마 0.4.0)는 다음 작업에서 반영합니다. 포즈 추출·스윙 구간 검출·지표 계산은 그대로 재사용됩니다.

담당: AI 에이전트 ([docs/agents/ai.md](../docs/agents/ai.md)) · 설계: [docs/pipeline.md](docs/pipeline.md) · 계약: [`contracts/pose/pose-sequence.md`](../contracts/pose/pose-sequence.md), [`analysis-result.schema.json`](../contracts/messages/analysis-result.schema.json), [`analysis-error.schema.json`](../contracts/messages/analysis-error.schema.json)

AWS 없이 로컬에서 `영상 → pose.json → DTW 비교 → result.json/detail.json(또는 error.json)`까지 돌린다. Lambda 핸들러·Dockerfile은 4단계에서 이 패키지를 감싸서 만든다.

## 구조

```
ai/
├── golfswing/
│   ├── cli.py            # python -m golfswing {extract,build-reference,compare,render,synth}
│   ├── pipeline.py       # 단계 조립(extract_sequence, analyze = Lambda 1회 호출과 같은 흐름)
│   ├── video_io.py       # probe, 길이·fps·크기 검사, OpenCV 디코딩 + ffmpeg rgb24 폴백, crop/trim/stride/축소
│   ├── pose_extract.py   # MediaPipe Tasks PoseLandmarker(VIDEO) 래퍼, crop 좌표 → 원본 좌표 환원
│   ├── normalize.py      # visibility 결측, ≤5프레임 선형 보간, Savitzky-Golay(numpy), body 좌표
│   ├── segment.py        # 이벤트 검출 + 여러 스윙 중 가장 완전한 스윙 선택(신뢰도 점수), 수동 이벤트
│   ├── features.py       # 지표 11종(촬영 각도별), 손잡이·타깃 방향 정규화, DTW 특징
│   ├── dtw.py            # numpy DTW(안티대각선 벡터화, Sakoe-Chiba 밴드, NaN 차원 보정)
│   ├── compare.py        # 구간별 DTW, 키프레임·구간 차이, 템포, 하이라이트, 점수, 오버레이
│   ├── result_writer.py  # [pose.json] → detail.json → result.json / error.json, 스키마 검증
│   ├── sequence.py       # PoseSequence(= pose.json) 생성·직렬화·로드
│   ├── schemas.py        # contracts/ JSON Schema 검증
│   ├── schema_files/pose-sequence.schema.json  # pose.json 기계 검증용(AI 내부 사본)
│   ├── render.py         # 나란히/오버레이 mp4, 지표 비교 PNG
│   ├── synthetic.py      # 사람 스윙을 흉내 낸 합성 포즈 생성기(테스트·데모)
│   └── errors.py         # 에러 코드 14종 → 한국어 메시지·retryable
├── tests/                # pytest (모델 없이 전부 실행, 실제 모델 테스트는 환경변수 있을 때만)
├── requirements.txt / requirements-dev.txt / pyproject.toml
└── docs/pipeline.md
```

## 설치

Python 3.11+ (개발 환경은 3.13). `mediapipe`는 opencv-contrib·sounddevice를 끌어오지 않도록 `--no-deps`로 따로 설치한다(pipeline.md 11절).

```bash
cd ai
pip install --no-deps mediapipe==1.2.3
pip install -r requirements-dev.txt          # 또는 pip install -e ".[dev]"
# ffmpeg은 선택: OpenCV가 영상을 못 읽을 때의 폴백 디코더, render의 H.264 인코딩에 사용
```

### 포즈 모델 (.task)
모델 파일은 레포에 넣지 않는다(`.gitignore`). 버전 고정 URL에서 받아 경로를 넘긴다.

```bash
# 예: https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task
export GOLFSWING_POSE_MODEL=/path/to/pose_landmarker_full.task   # 또는 각 명령에 --model
```

## 실행 (예시 영상 2개 기준)

모든 명령은 `ai/`에서 실행한다. `-v`를 붙이면 단계별 1줄 JSON 로그가 stderr로 나온다.

### 프로 영상의 crop 좌표
`pro_swing.mp4`(1080×1920)는 모니터 화면을 휴대폰으로 찍은 것이라 영상 영역 밖에 UI 아이콘(오른쪽)과 자막·채널 정보(아래)가 있다. ffmpeg으로 0.5/2/4/6/7.5초 프레임을 뽑아 격자를 대 보고 정한 영상 영역(골퍼 전신 포함, 오른쪽 아이콘·아래 자막 제외):

```
--crop 40,200,860,1340      # x,y,w,h (원본 픽셀, 회전 적용 후)
```
확인 방법: `ffmpeg -ss 4 -i pro_swing.mp4 -frames:v 1 -vf "crop=860:1340:40:200" check.png`

crop은 포즈 추정 입력에만 적용되고, `pose.json`의 `image` 좌표·`width/height`는 **원본 프레임 기준**으로 되돌려 저장한다(원본 영상 위 오버레이가 맞도록).

### 1) 프로 기준 시퀀스 만들기
```bash
python -m golfswing -v build-reference \
  --video /home/claude/work/videos/pro_swing.mp4 --crop 40,200,860,1340 \
  --camera-view FACE_ON --club-type IRON --handedness RIGHT \
  --out-root out/refs --copy-source --report out/pro_report.json \
  --source-description "채찍 스윙 드릴 쇼츠 화면 촬영"
```
- 출력: `out/refs/references/{proGolferId}/{referenceSwingId}/pose.json`, `source.mp4`(`--copy-source`), `seed.json`. 표준 출력은 백엔드 시드 JSON(pose-sequence.md 9절).
- 영상 안에 스윙이 여러 개라 **자동으로 가장 완전한 스윙 1개**를 고른다. 후보·점수는 `--report` 파일의 `segmentation.candidates`에서 확인한다.
- 자동 선택이 틀리면 (a) `--start/--end`(초)로 스윙 1개 구간만 주거나 (b) 영상을 보고 `--events ADDRESS=..,TAKEAWAY_END=..,TOP=..,IMPACT=..,FINISH=..`(샘플링 후 프레임 번호)로 직접 지정한다 → `phases.source = MANUAL`(기준 시퀀스 권장).
- 이미 추출한 pose.json을 기준으로 바꿀 때: `--pose out/user_pose.json` (모델 불필요).
- S3 업로드는 아직 하지 않는다(4단계). 로컬 폴더 구조가 S3 키와 같다.

### 2) 사용자 영상 → pose.json (선택, 디버깅용)
```bash
python -m golfswing -v extract /home/claude/work/videos/user_swing.mp4 -o out/user_pose.json \
  --camera-view FACE_ON --club-type IRON --handedness RIGHT --report out/user_report.json
# 앞부분 왜글을 확실히 빼려면: --start 4.3 --end 7.6
```

### 3) 비교 (Lambda 1회 실행과 같은 출력)
```bash
REF=$(ls out/refs/references/*/*/pose.json | head -1)
# 영상을 바로 넣어도 되고(--model 필요) 2)의 pose.json을 넣어도 된다
python -m golfswing -v compare --user /home/claude/work/videos/user_swing.mp4 --ref "$REF" \
  -o out/result --camera-view FACE_ON --club-type IRON --handedness RIGHT
```
- `out/result/`가 `output.prefix`(`results/{analysisId}/`) 역할을 한다. 성공: `pose.json → detail.json → result.json`(항상 마지막), 처리된 실패: `error.json`만. 시작 시 이전 실행의 네 파일을 지운다(로컬 전용 동작).
- 모든 출력은 쓰기 전에 계약 스키마로 검증한다. `--handedness`를 빼면 RIGHT 가정 + `HANDEDNESS_ASSUMED` 경고.
- 종료 코드: 0 성공, 1 처리된 실패(error.json), 2 인자·내부 오류.

### 4) 시연·디버그 렌더
```bash
python -m golfswing render --user-pose out/result/pose.json --ref-pose "$REF" --result-dir out/result \
  --user-video /home/claude/work/videos/user_swing.mp4 \
  --ref-video /home/claude/work/videos/pro_swing.mp4 --ref-crop 40,200,860,1340 \
  -o out/render --slow 2
```
- `side_by_side.mp4`: 왼쪽 사용자 영상 + 사용자 스켈레톤(파랑) + DTW로 맞춘 프로 자세(주황, 사용자 골반·몸통 길이에 맞춤), 오른쪽 프로 영상(crop) + 프로 스켈레톤. 사용자 ADDRESS−0.5초 ~ FINISH+0.5초.
- `metrics.png`: 지표별 사용자 곡선 vs 정렬된 프로 곡선(세로선 = 어드레스/탑/임팩트/피니시), 제목에 구간별 평균 |차이|.

### 모델 없이 돌려 보기
```bash
python -m golfswing synth -o out/synth --videos
python -m golfswing compare --user out/synth/user_pose.json --ref out/synth/ref_pose.json -o out/synth/result
python -m golfswing render --user-pose out/synth/user_pose.json --ref-pose out/synth/ref_pose.json \
  --result-dir out/synth/result --user-video out/synth/user_synth.mp4 --ref-video out/synth/ref_synth.mp4 -o out/synth/render
```

## 테스트
```bash
cd ai && python -m pytest -q
# 실제 영상 E2E(모델 필요): GOLFSWING_POSE_MODEL=/path/pose_landmarker_full.task python -m pytest -q tests/test_real_videos.py
```
모델이 필요한 테스트(`tests/test_real_videos.py`: 두 실영상의 이벤트 시각 범위·스키마·점수 범위 회귀)는 `GOLFSWING_POSE_MODEL`이 없으면 skip된다. 나머지(보간·스무딩·정규화·구간 분할·지표·DTW·비교·결과 작성·스키마 검증·디코딩·crop·렌더·CLI)는 합성 포즈와 합성 영상으로 검증한다. MediaPipe 자리는 합성 랜드마크를 돌려주는 가짜 검출기로 대신한다.

## 여러 스윙 중 1개 고르기 (segment.py)
1. 추출 중 썸네일 차이로 **컷**(루프된 쇼츠의 장면 점프)을 찾고, 컷 사이 구간마다 따로 보간·스무딩·후보 탐색을 한다.
2. 손 중점 높이의 국소 최대점을 모두 TOP 후보로 잡는다. FACE_ON은 손이 리드 쪽(타깃 방향)에 있는 최대점을 팔로스루 정점으로 보고 버린다. DOWN_THE_LINE은 정점 뒤에 손이 빨라지지 않으면 버린다.
3. 후보마다 ADDRESS · TAKEAWAY_END · TOP(정점 구간 중 최소 속도) · IMPACT(어드레스 높이 + max(0.15, 0.25·상승) 아래로 돌아온 시점) · FINISH(속도 정착 또는 충분히 높은 팔로스루 정점)를 구하고, 백스윙 0.4~2.0초·다운스윙 0.15~0.6초를 벗어나면 탈락.
4. 점수 = 0.30·탑 높이 + 0.15·팔로스루 높이 + 0.15·상대 다운스윙 손 속도 + 0.10·템포 + 0.10·어드레스 정지 + 0.10·시작 포착(클립/컷 시작 직후에 시작한 잘린 스윙 감점) + 0.10·가시성. 최고점이 0.35 미만이면 `SWING_NOT_DETECTED`.
5. 품질 검사는 **선택된 스윙 구간만** 본다. ADDRESS~IMPACT+0.2초는 엄격(어깨·골반 20%, 양손목 동시 결측 20%, 한쪽 손목 50%), 피니시는 손목 가림 허용.

실영상 결과(자동, 구간 지정 없음)와 처리 시간은 [docs/pipeline.md](docs/pipeline.md) 13.2~13.3절.

## 알려진 한계
- 실영상 검증은 영상 2개(정면)뿐이다. 휴리스틱 상수(컷 임계, IMPACT·FINISH 비율, 점수 가중치)가 이 두 영상에 맞춰졌을 수 있고, 다운더라인 실영상은 아직 없다.
- `overallScore`의 d_floor 0.4 / d₀ 0.5는 같은 프로의 두 스윙 1쌍으로 정한 임시값이다. 같은 사람이 같은 스윙을 여러 번 찍은 영상으로 다시 보정해야 한다.
- 임팩트 전후 모션 블러로 손목 랜드마크가 몇 프레임 튄다(프로 `LEAD_ARM_ANGLE` 스파이크). 스파이크 필터는 아직 없다.
- `*_TURN_EST`(LOW)는 2D 폭이 어드레스보다 넓어지면 0으로 포화된다.
- 프로 영상은 모니터를 비스듬히 찍은 것이라 원근(키스톤) 왜곡이 있고, 원본 쇼츠도 촬영 각도가 사용자와 다르다. 2D 각도에 체계적 오차가 들어간다(보정하지 않음).
- 연속 드릴처럼 정지 어드레스가 없으면 `ADDRESS_NOT_STABLE` 경고가 붙는다. 기준 시퀀스는 `--events`로 수동 확정할 수 있다.
- `render`는 디버그용이라 영상 전체를 한 번 디코딩한다(실영상 약 6초).
