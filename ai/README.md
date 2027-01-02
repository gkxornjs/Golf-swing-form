# ai — 스윙 포즈 추출·규칙 기반 진단 파이프라인

> ✅ **현재 상태**: 계약 **0.4.0**(결정 004·005: 규칙 기반 진단 + 구간별 점수)으로 업그레이드 완료. 입력 = 분석 요청 0.3.1(`baseline` 선택), 출력 = 결과 0.4.0 · 실패 0.3.0(에러 코드 11개) · `pose.json` 0.3.1, 규칙 = 카탈로그 0.2.0(`contracts/rules/swing-metrics.catalog.json`, 런타임에 읽음). 프로 스윙 비교 명령(`build-reference`, `compare`)은 제거했고 DTW 비교는 "이전 내 스윙(baseline)" 비교로 남았다. Dockerfile·Lambda 배포는 4단계.

담당: AI 에이전트 ([docs/agents/ai.md](../docs/agents/ai.md)) · 설계: [docs/pipeline.md](docs/pipeline.md)(6.1 규칙 평가, 6.2 점수, 13절 구현 메모) · 계약: [`swing-metrics.catalog.json`](../contracts/rules/swing-metrics.catalog.json)(설명 [`swing-metrics.md`](../contracts/rules/swing-metrics.md)), [`analysis-request.schema.json`](../contracts/messages/analysis-request.schema.json), [`analysis-result.schema.json`](../contracts/messages/analysis-result.schema.json), [`analysis-error.schema.json`](../contracts/messages/analysis-error.schema.json), [`pose-sequence.md`](../contracts/pose/pose-sequence.md)

```
영상 → 포즈(MediaPipe) → 보간·스무딩·정규화 → 스윙 이벤트 → 시계열 지표
     → 규칙 평가(카탈로그) → 규칙 점수·감점 → 구간 점수 7개 → 종합 점수·상위 개선 포인트
     → [baseline pose.json 있으면 DTW로 이전 스윙과 비교]
     → pose.json → detail.json → result.json   (실패: error.json 하나만)
```

## 구조

```
ai/
├── golfswing/
│   ├── cli.py            # python -m golfswing {analyze,extract,handle,render,synth}
│   ├── handler.py        # 메시지 1건 = Lambda 1회: 요청 검증 → HeadObject·다운로드 → analyze → S3 쓰기, lambda_handler
│   ├── request.py        # 분석 요청 0.3.x 파싱·검증(출력 위치 불신 시 아무것도 안 씀, 그 외 INVALID_REQUEST)
│   ├── storage.py        # Storage(LocalStorage = {root}/{bucket}/{key}, S3Storage = boto3), 결과 sink
│   ├── pipeline.py       # extract_sequence, analyze(영상|pose.json [+ baseline] → 결과 파일)
│   ├── catalog.py        # 규칙 카탈로그 로더(경로 설정, 스키마·불변식 검사)
│   ├── rules.py          # 카탈로그 시점 정의로 값 읽기 → 신뢰도 조정 → 판정 → 규칙/구간/종합 점수, checkOverlays
│   ├── report.py         # result.json(0.4.0)·detail.json 조립, 경고
│   ├── baseline.py       # baseline pose.json 로드(BASELINE_* 경고), 구간별 DTW → baselineComparison·detail.baseline
│   ├── features.py       # 시계열 13종(seriesId, 촬영 각도별), 손잡이·타깃 방향, DTW 특징
│   ├── segment.py        # 이벤트 검출 + 여러 스윙 중 선택, FINISH = 손이 높고 느려진 피니시 자세
│   ├── video_io.py / pose_extract.py / normalize.py / sequence.py / dtw.py
│   ├── result_writer.py  # pose → detail → result / error, 쓰기 전 계약 스키마 검증
│   ├── schemas.py        # contracts/ JSON Schema 검증 (+ pose.json 내부 사본 schema_files/)
│   ├── render.py         # 결과 요약 PNG(구간 점수·감점) + 스켈레톤 오버레이 mp4
│   ├── synthetic.py      # 합성 스윙(테스트·모델 없는 시연)
│   └── errors.py         # 에러 코드 11종 → 한국어 메시지·retryable
├── tests/                # pytest (모델 없이 전부 실행, 실영상 테스트는 모델 있을 때만)
├── requirements.txt / requirements-dev.txt / pyproject.toml
└── docs/pipeline.md
```

## 설치

Python 3.11+ (CI 3.12). `mediapipe`는 opencv-contrib·sounddevice를 끌어오지 않도록 `--no-deps`로 따로 설치한다(pipeline.md 11절). 그래서 mediapipe가 실제로 import하는 `certifi`·`flatbuffers~=25.9`를 requirements.txt에 직접 적어 두었다.

```bash
cd ai
pip install --no-deps mediapipe==1.2.3
pip install -r requirements-dev.txt          # 또는 pip install -e ".[dev]"
# ffmpeg은 선택: OpenCV가 영상을 못 읽을 때의 폴백 디코더, render의 H.264 인코딩에 사용
```

### 포즈 모델 (.task)과 규칙 카탈로그
- 모델 파일은 레포에 넣지 않는다. 버전 고정 URL에서 받아 `GOLFSWING_POSE_MODEL`(또는 `--model`)로 넘긴다.
  예: `https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task`
- 규칙 카탈로그는 **코드에 값이 없다.** 순서대로 `--rules` → `GOLFSWING_RULES_CATALOG` → `GOLFSWING_CONTRACTS_DIR/rules/…` → 레포의 `contracts/rules/swing-metrics.catalog.json`을 읽는다. Lambda 이미지는 빌드 때 `contracts/rules/`·`contracts/messages/`를 복사하고 `GOLFSWING_CONTRACTS_DIR`을 지정한다. 로드할 때 카탈로그 스키마와 "caution ⊋ good" 불변식을 검사한다.

## 실행

모든 명령은 `ai/`에서 실행한다. `-v`를 붙이면 단계별 1줄 JSON 로그가 stderr로 나온다. 종료 코드: 0 성공, 1 처리된 실패(error.json), 2 인자·내부 오류.

### 1) 분석 (Lambda 1회 실행과 같은 출력)
```bash
export GOLFSWING_POSE_MODEL=/path/pose_landmarker_full.task
python -m golfswing -v analyze --video /home/claude/work/videos/user_swing.mp4 \
  --camera-view FACE_ON --club-type IRON --handedness RIGHT -o out/result
# 이전 내 스윙과 비교: --baseline out/prev/pose.json   (없거나 형식이 틀려도 실패가 아니라 BASELINE_* 경고)
# 모델 없이: --video 대신 --pose out/result/pose.json
```
- `-o` 폴더가 `output.prefix`(`results/{analysisId}/`) 역할을 한다. 성공: `pose.json → detail.json → result.json`(항상 마지막), 처리된 실패: `error.json`만. 시작 시 이전 실행의 결과 파일을 지운다(로컬 전용 동작).
- `--handedness`를 빼면 RIGHT 가정 + `HANDEDNESS_ASSUMED`. `--club-type WEDGE`는 IRON 범위를 쓴다(카탈로그 `clubRangeFallback`).
- 표준 출력: 종합 점수, 구간 점수 7개(점수 또는 측정 불가 사유), 상위 개선 포인트, 이벤트 시각, 경고.
- 자동 스윙 선택이 틀리면 `--start/--end`(초) 또는 `--events ADDRESS=..,TAKEAWAY_END=..,TOP=..,IMPACT=..,FINISH=..`(프레임).

### 2) 메시지로 실행 (Lambda 흐름 그대로, 로컬 저장소)
```bash
# {root}/{bucket}/{key}가 S3 객체 역할. 영상은 {root}/{bucket}/uploads/{userId}/{videoId}.mp4에 둔다
python -m golfswing handle message.json --storage-root /tmp/s3 --media-bucket golf-media
```
요청 검증(`schemaVersion` 0.3.x, 버킷·키·`output.prefix`), HeadObject(없음 `VIDEO_NOT_FOUND`, 200MiB 초과 `VIDEO_UNSUPPORTED`), baseline 읽기(실패 → 경고), 마지막 시도의 `INTERNAL_ERROR`, 남은 시간 10초 미만 `PROCESSING_TIMEOUT`까지 `handler.handle_message`가 처리한다. `lambda_handler`는 같은 함수를 `S3Storage`로 감싼 것이다(환경변수: `S3_MEDIA_BUCKET`, `MAX_VIDEO_BYTES`, `MAX_VIDEO_SECONDS`, `MAX_RECEIVE_COUNT`, `GOLFSWING_POSE_MODEL`, `GOLFSWING_CONTRACTS_DIR`).

### 3) 시연·디버그 렌더
```bash
python -m golfswing render --result-dir out/result --video /home/claude/work/videos/user_swing.mp4 \
  -o out/render --height 960 --slow 2
```
- `summary.png`: 종합 점수 → 구간별 점수 막대(가중치·실효 비중, 측정 불가 사유) → 구간별 규칙 점수(감점)·판정·구간 감점 몫 → 상위 개선 포인트와 피드백.
- `skeleton.mp4`: 원본 영상 + 스켈레톤(파랑), baseline 비교가 있으면 DTW로 맞춘 이전 스윙(주황), 판정 시점마다 `checkOverlays`(기준선 + 측정점, 판정 색)와 값·판정.

### 4) 디버그용 포즈 추출 / 모델 없이 돌려 보기
```bash
python -m golfswing extract video.mp4 -o out/pose.json --camera-view FACE_ON --club-type IRON --report out/seg.json
python -m golfswing synth -o out/synth --videos
python -m golfswing analyze --pose out/synth/user_pose.json --baseline out/synth/baseline_pose.json -o out/synth/result
python -m golfswing render --result-dir out/synth/result --video out/synth/user_synth.mp4 -o out/synth/render
```

## 규칙 평가·점수 (pipeline.md 6.1·6.2)
- 카탈로그 `metrics[]`(촬영 각도별) 순서로 `checks[]`를 만든다. 값 = 카탈로그 `timing`대로 시계열(`seriesId`)을 읽음: `AT_EVENT` 이벤트 ±1프레임 평균, `CHANGE` (event − baseEvent), `INTERVAL` 템포(`frames.timeSec`). 부호를 뒤집는 정의는 `SHOULDER_TILT_ADDRESS`·`TRAIL_KNEE_EXTENSION_TOP` 두 개(`rules.SIGN_FLIP`).
- 값을 단위별 정밀도로 먼저 반올림(0.5 올림) → 신뢰도 조정(관절 visibility, `IMPACT_UNCERTAIN`·`ADDRESS_NOT_STABLE` 한 단계 낮춤, `FINISH_NOT_CAPTURED` → 측정 불가, `FPS_METADATA_SUSPECT` → 템포 INFO) → 판정·이탈도 → 규칙 점수·감점·가중치 → 구간 점수 7개(사유 코드 `NOT_MEASURED`/`NO_METRIC_FOR_VIEW`/`INFO_ONLY`/`UNAVAILABLE`) → 종합 점수(재정규화, `TOO_FEW_SCORED_RULES`·`LOW_PHASE_COVERAGE`이면 null) → 상위 개선 포인트 3개. 라벨·피드백·판정 문구는 모두 카탈로그 값이다.
- 결과는 저장되는 `pose.json`(좌표 소수 4자리)으로 계산한다 → 같은 `pose.json`을 다시 넣으면 같은 결과가 나오고, 이후 baseline 비교의 "이전 값"도 그 분석의 결과와 같다.

## 실영상 결과 (사용자 FACE_ON·아이언·오른손, `out/v04`)
종합 **89** · 어드레스 100 · 백스윙 탑 95 · 임팩트 70 · 피니시 100 · 스윙 전체 100 · 테이크어웨이·다운스윙 측정 불가. 감점 상위: 임팩트 상체 기울기 2.6°(39점, −61) → 탑 골반 스웨이 −0.073(82점, −18). FINISH 이벤트는 6.80초(팔로스루 중 손이 머리 위를 지나는 순간) → **7.13초(손이 높이 멈춘 피니시 자세)** 로 바뀌어 피니시 골반 위치가 0.87 → 1.04가 됐다(둘 다 양호라 점수 변화 없음). 상세는 pipeline.md 13.7.

## 테스트
```bash
cd ai && python -m pytest -q                                     # 모델 없이: 실영상 3개 skip
GOLFSWING_POSE_MODEL=/path/pose_landmarker_full.task python -m pytest -q   # 실영상 포함
```
- `test_rules.py`: 카탈로그 로드·불변식·경로, 규칙 점수 경계값·자르기·근거 C 바닥, WEDGE→IRON, INFO·측정 불가 점수 제외, 계약 예시 재현(89, summary 전체 일치), 측정 불가 구간·재정규화, 종합 null 두 조건, DOWN_THE_LINE 구간 사유, 카탈로그 값 변경이 결과에 반영됨(하드코딩 없음), 신뢰도 조정 규칙, 왼손 대칭.
- `test_report.py`: result/detail/pose/error 스키마, 쓰기 순서·`detailRef`·`poseRef`, 에러 코드 11개 = 계약 enum, baseline 비교(동일 스윙 100점·DTW 앵커·미러링)와 `BASELINE_*` 경고, pose.json 재현성.
- `test_handler.py`: 요청 0.3.x 검증·`INVALID_REQUEST`, 출력 위치 불신 시 무기록, 영상 없음·크기 초과, 일시 오류 재시도·마지막 시도 `INTERNAL_ERROR`, `PROCESSING_TIMEOUT`, 결과 pose.json을 다음 분석의 baseline으로 사용, S3 어댑터.
- `test_segment.py`(FINISH = 유지된 피니시 자세, 드릴은 팔로스루 대체), `test_real_videos.py`(사용자 영상 이벤트·종합 89·구간 점수, 자기 자신 baseline, 프로 화면 녹화 컷·스윙 선택) 외 기존 추출·정규화·DTW·렌더 테스트.

## 알려진 한계
- 실영상은 정면 2개(사용자 1, 화면 녹화 1)뿐이다. 휴리스틱 상수(컷 임계, IMPACT·FINISH 비율, 스윙 선택 가중치)가 이 영상들에 맞춰졌을 수 있고 다운더라인 실영상 검증은 아직 없다(DTL 지표는 합성 데이터로만 확인).
- 규칙 범위·점수 계수는 문헌·AI 설계값이며 측정 노이즈 바닥(같은 스윙 반복 촬영)을 아직 재지 않았다(pipeline.md 12-4·12-8).
- `similarityScore`의 d_floor 0.4 / d₀ 0.5는 표본 1쌍으로 정한 임시값이다.
- 임팩트 전후 손목 모션 블러 스파이크 필터 없음. `*_TURN_EST`는 0~90°에서 포화.
- 피니시에서 골퍼 등이 카메라를 향하면 MediaPipe 좌우 라벨이 바뀔 수 있다(골반 중점·발목 위치 지표는 영향이 작음).
- Dockerfile·실제 S3/Lambda 실행은 4단계(`S3Storage`는 가짜 클라이언트로만 테스트).
