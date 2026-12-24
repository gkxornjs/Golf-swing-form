# AI 영역 → 다른 영역 요청 (1단계, 결정 003 반영)

작성: AI 에이전트 / 갱신: 2026-12-21 / 기준 결정: [`docs/decisions/003-phase1-pm-decisions.md`](../../decisions/003-phase1-pm-decisions.md)
AI 계약: [`ai/docs/pipeline.md`](../../../ai/docs/pipeline.md) v0.2, [`analysis-result.schema.json`](../../../contracts/messages/analysis-result.schema.json) 0.2.0(성공), [`analysis-error.schema.json`](../../../contracts/messages/analysis-error.schema.json) 0.2.0(실패, 신규), [`pose-sequence.md`](../../../contracts/pose/pose-sequence.md) 0.2.0

> 처리 시간·메모리 수치는 **추정값**이다(실측 전). 2단계 로컬 CLI와 4단계 Lambda 측정 후 이 문서를 갱신한다.

## 0. 결정 003 반영 결과

| 결정 | AI 계약에 반영한 내용 | 0.1.0의 AI 입장에서 바뀐 점 |
|---|---|---|
| D1 결과 반영 A | Lambda는 S3에만 쓴다. `result.json`·`error.json` 생성이 이벤트 | 없음(AI 권장안과 같음) |
| D2 실패 파일 분리 | `result.json`은 **성공 전용**(`status` = `COMPLETED` 고정, `summary`·`detailRef` 필수). 실패는 새 `analysis-error.schema.json` 형식의 `error.json`(`schemaVersion`, `analysisId`, `status: FAILED`, `errorCode`, `message`, `retryable`, `occurredAt` + 선택 `videoId`, `referenceSwingId`, `attempt`, `processingMs`, `pipeline`, `detail`). 에러 코드 14개 유지(`VIDEO_TOO_LONG` 포함). 저장 순서: 성공 `detail.json` → `result.json`(마지막), 실패 `error.json`만. 모든 키는 메시지 `output.prefix` 기준 | 0.1.0에서 AI는 "실패도 `result.json`에 `status: FAILED`"를 주장했으나 PM 결정에 따라 철회. 클라우드에 했던 "`error.json` 키·이벤트 제거" 요청도 **철회** |
| D3 15초·200MiB | 15초 초과 `VIDEO_TOO_LONG`, 1.5초 미만 `VIDEO_TOO_SHORT`, `HeadObject` 크기 200MiB 초과 `VIDEO_UNSUPPORTED`, 형식 mp4/mov | AI 제안 100MB → 200MiB |
| D5 기타 | 처리 상태 알림 파일 쓰지 않음, `pose.json` `durationSec`(초) 유지, Lambda 시작값 3008MB/300초//tmp 1024MB 수용(실측 후 조정), ECR 1~2개 보관 전제, 기준 영상 키 `references/{proGolferId}/{referenceSwingId}/source.{ext}` | AI 추정 권장값(2048MB/120초/512MB)은 실측 전까지 철회. 처리 시작 알림 제안 철회 |

---

## 1. 클라우드 영역에 요청

### 1.1 아직 맞지 않는 값 (수정 요청)

| # | 우선 | 대상 | 요청 | 이유 |
|---|---|---|---|---|
| C1 | **해결됨** | `contracts/infra/architecture.md` 7.2 (현재 `15`) | `MAX_VIDEO_SECONDS` 값을 `20` → **`15`** 로 | 결정 003 D3 (15초 초과는 `VIDEO_TOO_LONG`) |
| C2 | **해결됨** | `architecture.md` 2절 ECR 행 (현재 최근 2개) | 수명주기 "최근 이미지 3개" → **1~2개** | 결정 003 D5. 예상 압축 크기 350~450MB라 2개면 500MB 근처 |
| C3 | **해결됨** | `architecture.md` 7.2 (`MAX_RECEIVE_COUNT` 추가됨) | 환경변수 **`MAX_RECEIVE_COUNT`**(= 요청 큐 redrive `maxReceiveCount`, 현재 3) 추가 | Lambda가 마지막 시도를 알아야 일시 오류 때 `error.json`(`INTERNAL_ERROR`, `retryable: true`)을 쓰고 DLQ로 보낼 수 있다(pipeline.md 9절). 없으면 이 동작을 끄고 스위퍼에 맡긴다 |
| C4 | **해결됨** | `architecture.md` 6.3 타임아웃 비고 (450프레임으로 정정됨) | "15초 영상(최대 900프레임)" → 추론은 30fps 샘플링이라 **최대 약 450프레임**(디코딩은 원본 프레임 전부) | 처리 시간 추정 근거 정정 |
| C5 | **해결됨** | `contracts/storage/s3-keys.md` 2절 (`detail.json` 행, 선택 `{name}.json` 예시 `pose.json`, 머리말 003 기준) | `results/` 상세 파일 행에 AI가 쓰는 이름을 명시해 주면 좋겠다: `detail.json`(성공 시 항상), `pose.json`(선택). 0.1.0 머리말의 "001 권장안 전제" 문구도 003 기준으로 | 문서 간 일치 |

### 1.2 클라우드 요청(A1~A16)에 대한 답

| # | 답 |
|---|---|
| A1 | 반영. `detail.json`(+ 선택 `pose.json`) 먼저, `result.json` 마지막. 상세 파일 이름은 `result`·`error`가 아니다 |
| A2 | 반영. 처리된 실패는 `error.json`을 쓰고 정상 종료. 형식은 별도 파일 `analysis-error.schema.json`으로 정의(결과 스키마에 함께 넣지 않고 분리 — 결정 003 D2 "두 파일의 스키마") |
| A3 | 반영. 일시 오류는 예외. 단 마지막 시도에서는 `error.json`을 쓴 **뒤** 예외를 다시 던진다(C3). DLQ 알람은 그대로 울린다 |
| A4 | 반영. 같은 `analysisId` → 같은 키 덮어쓰기 |
| A5 | 반영. 모든 PUT에 `ContentType: application/json` |
| A6 | 반영하되 **코드는 `INVALID_BUCKET` 대신 기존 `INVALID_REQUEST`** 를 쓴다(`detail`에 어떤 필드가 틀렸는지 기록). 에러 코드 14개를 유지하라는 PM 방침 때문이고, 사용자에게 보이는 의미("요청이 잘못됨, 재시도 불가")가 같다. 단 `output.bucket`/`output.prefix`가 틀리면 쓸 위치를 믿을 수 없어 `error.json`도 쓰지 않고 예외(→ DLQ)로 끝낸다 |
| A7 | 반영. `HeadObject`로 `MAX_VIDEO_BYTES` 초과 시 다운로드 없이 `VIDEO_UNSUPPORTED`. 길이는 메타데이터로 먼저 보고, 믿을 수 없으면 디코딩 중 15초를 넘는 순간 중단해 `VIDEO_TOO_LONG` |
| A8 | 반영. `pose.json` + 선택 `source.{mp4\|mov}`. 버킷·프로필은 CLI 인자/환경변수(`pose-sequence.md` 9절) |
| A9 | **미완료(2·4단계)**. 1단계에는 측정할 코드가 없다. 측정 계획: 15초 영상 1080p 30fps / 1080p 60fps / (가능하면) 4K 60fps × 메모리 2048·3008MB, 처리 시간과 `Max Memory Used`. 결과는 이 문서에 추가 |
| A10 | 반영. 베이스는 **`public.ecr.aws/lambda/python:3.12`**, x86_64. (python:3.11 Lambda 이미지는 Amazon Linux 2라 mediapipe `manylinux_2_28` 휠이 설치되지 않음 — "3.11 이상" 조건 안에서 3.12 선택) |
| A11 | 반영. 모델 파일은 빌드 시 버전 고정 URL로 받아 이미지에 포함 |
| A12 | 반영. `/tmp`만 사용, 처리 후 영상 삭제. 기준 `pose.json`만 웜 캐시 |
| A13 | 반영 목표. `opencv-python-headless`, `--no-deps mediapipe`, 멀티 스테이지. 예상 압축 해제 1.0~1.3GB |
| A14 | 반영. 단계별 1줄 JSON 로그, 프레임별·좌표 로그 없음 |
| A15 | 반영. `Records[0].body`, 배치 크기 1 |
| A16 | 반영. `S3_MEDIA_BUCKET`, `MAX_VIDEO_BYTES`, `MAX_VIDEO_SECONDS`, `LOG_LEVEL` + 추가 요청 `MAX_RECEIVE_COUNT`(C3) |

### 1.3 Lambda 설정 (결정 003 D5 — 시작값 수용)

| 항목 | 시작값 | AI 메모 |
|---|---|---|
| 메모리 | 3008MB | 실사용 메모리는 400~700MB 추정. 메모리 = CPU 몫이라 속도 목적. 실측 후 2048MB로 내릴 여지 |
| 타임아웃 | 300초 | 15초 영상 추정 20~40초(웜) + 콜드 3~8초. 실측 후 조정, 바뀌면 가시성 타임아웃 6배 |
| `/tmp` | 1024MB | 200MiB 영상 + 여유 |
| 이벤트 소스 매핑 | 배치 1, 최대 동시성 2 | 동의 |
| 아키텍처 | x86_64 | arm64는 검증 후 |

비용 감각: 3008MB × 30~50초 ≈ 90~150 GB-초/건으로, 1인 사용에서는 Lambda 상시 무료 한도에 닿지 않는다.

### 1.4 이미지 크기와 ECR
- 예상: 압축 해제 약 1.0~1.3GB, ECR 저장(압축) 약 350~450MB. 2개 보관이면 프리티어 500MB를 약간 넘을 수 있다(초과분 GB당 월 $0.10 수준). 실제 크기를 4단계 첫 푸시 때 보고하고, 넘으면 1개 보관으로 한다.

---

## 2. 백엔드 영역에 요청

### 2.1 백엔드 요청(1~11)에 대한 답

| # | 답 |
|---|---|
| 1 | 반영. 두 파일 모두 최상위에 `schemaVersion`(semver 문자열), `analysisId`, `status`. `result.json`은 `COMPLETED`, `error.json`은 `FAILED`로 고정 |
| 2 | **결정 003 D2로 변경**: 실패는 `output.key`가 아니라 `{output.prefix}error.json`. 필드 이름은 `error: {code, message}`가 아니라 최상위 `errorCode`, `message`, `retryable`. 코드 목록 14개는 `analysis-error.schema.json` `$defs/errorCode`에 기본 `retryable` 값과 함께 있다. 예시의 `REFERENCE_LOAD_FAILED`는 `REFERENCE_NOT_FOUND` / `REFERENCE_INVALID`로 나뉜다 |
| 3 | 반영(0.1.0부터). `summary.overallScore`(0~100). `result.json` 자체가 요약(약 10KB)이고 프레임 데이터는 `detail.json` |
| 4 | 파일 분리로 답함. 별도 `summary.json`은 만들지 않는다. `result.json`은 작아서 통째로 읽어도 된다 |
| 5 | 0.2.0 메시지의 `output{bucket, prefix}`에 맞췄다. 키는 `{prefix}result.json`, `{prefix}detail.json`, `{prefix}error.json`, 선택 `{prefix}pose.json`. 모르는 필드는 무시 |
| 6 | 반영. 문자열 semver. 0.x 동안은 major.minor까지 비교한다는 요청 스키마 규칙을 결과·실패 스키마에도 똑같이 적었다 |
| 7 | **필요하다, 유지**. AI는 `handedness.user`를 쓰고 기준 손잡이는 `pose.json` 값을 우선한다. 없으면 RIGHT 가정 + `HANDEDNESS_ASSUMED` 경고 |
| 8 | 반영. 같은 키 덮어쓰기 |
| 9 | **쓰지 않음**(결정 003 D5). `PROCESSING` = 백엔드가 요청을 발행함 |
| 10 | 크기 ≤ 200MiB, 길이 1.5~15초, `video/mp4`·`video/quicktime`(H.264/HEVC), 24fps 이상. 길이·fps는 Lambda가 검사해 `error.json` |
| 11 | `pose.json`에 `schemaVersion`, `video.fps`, `video.frameCount`, `video.durationSec`(초 — D5, 백엔드는 변환 없이 `duration_sec`로 저장) 있음. **ID는 배치가 UUID 생성**. 배치가 시드용 JSON(`proGolferId`, `referenceSwingId`, `cameraView`, `clubType`, `handedness`, `poseKey`, `sourceVideoKey`, `fps`, `frameCount`, `durationSec`, `poseSchemaVersion`)을 출력한다(`pose-sequence.md` 9절) |

### 2.2 새 요청

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| B-1 | **해결됨** | (erd.md 0.2.1: `errorCode`→`failure_code`, `message`→`failure_message` varchar(500), `retryable`→`failure_retryable`; API `failure.errorCode`·`message`·`retryable`) `error.json` 반영 시 `errorCode` → `failure_code`, `message` → `failure_message`(500자 이내로 맞춰 둠), `retryable`은 화면 안내용으로 저장하거나 API에 노출해 달라(`true` = "다시 분석", `false` = "다시 촬영") | 실패 스키마 분리 |
| B-2 | **해결됨** | (0.2.1 통일 규칙: **`result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시.** erd.md 설계 결정 2, s3-keys.md 2절, architecture.md 6.4) 같은 분석에 `result.json`과 `error.json`이 **둘 다** 생길 수 있다(일시 오류의 마지막 시도와 SQS 중복 전달이 겹칠 때, 드묾). **`result.json`(COMPLETED)이 `error.json`(FAILED)보다 우선**하도록, 즉 `FAILED` 상태에서 `result.json` 이벤트가 오면 COMPLETED로 바꿀 수 있게 해 달라. 이 예외 외에는 "종료 상태는 바뀌지 않음" 규칙 유지 | Lambda는 `results/*` 읽기·삭제 권한이 없어 이전 시도 파일을 확인·삭제할 수 없다. 성공 결과가 있는데 실패로 남는 것을 막기 위함 |
| B-3 | **해결됨** (erd.md `detail_s3_key`) | `result.json`의 `detailRef.key`는 `{prefix}detail.json` 전체 키다. 프론트용 presigned GET은 이 키로 발급하면 된다 | |
| B-4 | **해결됨** | 타임아웃 스위퍼 기준(`APP_ANALYSIS_TIMEOUT` 기본 `PT120M` = 120분, 0.2.1 통일)은 Lambda 300초 × 3회 + 가시성 대기(최대 30분 × 2)보다 길어 안전하다 | 결정 003 D1 |
| B-5 | **해결됨** (openapi 0.2.0) | `clubType`이 달라도 비교하며 `CLUB_TYPE_MISMATCH` 경고를 `result.json` `warnings`에 붙인다(요청 0.2.0의 "clubType 불일치 허용"과 일치). `cameraView`가 다르면 `CAMERA_VIEW_MISMATCH` 실패 | |
| B-6 | **해결됨** (openapi `referenceVideo`·`videoUrl` null) | 기준 영상(`source.{ext}`)은 선택이다. 배치 출력 `sourceVideoKey`가 `null`이면 나란히 보기 영상 URL도 `null`로 응답해 달라 | 결정 003 D5 |

---

## 3. 반영하지 못한 것과 이유

| 항목 | 이유 |
|---|---|
| 클라우드 A9 측정값 | 1단계에는 실행 코드가 없다. 2단계 로컬 CLI, 4단계 Lambda에서 측정 후 갱신 |
| 클라우드 A6의 `INVALID_BUCKET` 코드 | 에러 코드 14개 유지 방침. `INVALID_REQUEST` + `detail`로 대체 |
| `architecture.md`·`s3-keys.md`의 불일치(C1~C5) | **해결됨** — 클라우드 0.2.0에서 모두 반영(1.1 표) |
| 크기 초과 전용 코드(`VIDEO_TOO_LARGE`) | 같은 이유로 추가하지 않음. 백엔드가 서명으로 이미 막으므로 Lambda 단계에서는 거의 발생하지 않음 → `VIDEO_UNSUPPORTED` |

---

## 4. 결과 반영 방식에 대한 AI 의견 (기록용)

결정 003 D1에서 A안(S3 저장 + S3 이벤트 → SQS)으로 확정되어 이 절의 이전 논의(A/B/C 비교)는 닫는다. 콜백(B)·DB 직접 쓰기(C) 관련 환경변수·권한 요청(`CALLBACK_URL` 등)도 철회한다.

## 5. (참고) 프론트에 전달할 사항 — 오케스트레이터 경유

- 프로 영상 나란히 보기: `detail.alignment.path`의 기준 프레임을 `detail.reference.timeSec`로 시각 변환해 동기화한다. 기준 영상은 선택이므로 없을 수 있다.
- 그래프: 키프레임 막대그래프는 `summary.metrics[].keyframes`, 시간축 곡선은 `detail.timeSeries`(x축 `detail.user.timeSec`).
- 오버레이: `detail.user.landmarks`와 `detail.referenceOverlay.landmarks`를 `skeletonEdges`로 그린다. 좌표는 0~1 정규화이므로 **화면에 실제로 그려지는 영상 영역**(레터박스 제외) 크기를 곱한다.
- 업로드 전 안내: 15초 이하, 200MiB 이하, 스윙 1회 + 앞뒤 1~2초. 브라우저에서 길이를 미리 확인(결정 003 D3).
- 실패 화면: `error.json`의 `message`는 그대로 보여 줘도 되는 한국어 문장이다. `retryable`로 "다시 분석"/"다시 촬영"을 고른다(백엔드 API도 같은 이름 `failure.errorCode`·`failure.message`·`failure.retryable`을 쓴다, openapi 0.2.1). `FAILED`가 드물게 나중에 `COMPLETED`로 바뀔 수 있다(`result.json` 우선 규칙).
- `reliability: LOW` 지표는 흐리게 또는 "참고용" 표시, "2D 영상 기반 추정치" 안내, `overallScore`는 실력 점수가 아니라는 안내가 필요하다.

## 6. 2단계 발견 (로컬 CLI 구현·실영상 보정, 2026-12-24)

> 계약 파일은 고치지 않았다(규칙 1). 아래는 PM 결정이 필요한 제안이며, 구현은 현재 계약대로 동작한다.

| # | 대상 | 발견 | 제안 | 영향 |
|---|---|---|---|---|
| P2-1 | `contracts/pose/pose-sequence.md` | pose.json 계약이 markdown뿐이라 기계 검증이 안 된다 | AI가 만든 JSON Schema 사본(`ai/golfswing/schema_files/pose-sequence.schema.json`)을 `contracts/pose/pose-sequence.schema.json`으로 올리는 계약 PR 승인 요청 | AI만 (백엔드는 키만 사용) |
| P2-2 | `pose-sequence.md` 2.1 | 화면 녹화처럼 `--crop`으로 일부 영역만 추정할 때 좌표 기준이 문서에 없다 | "`image` 좌표와 `video.width/height`는 crop과 무관하게 **원본 프레임(회전 적용 후) 기준**"을 명시. 구현은 이미 이렇게 저장한다 | 프론트 오버레이(원본 영상 위) |
| P2-3 | `pose-sequence.md` 5절 (minor) | crop·구간 잘라내기·스윙 자동 선택 정보가 pose.json에 남지 않아 기준 시퀀스 재현이 어렵다(지금은 CLI `--report` 파일에만 있음) | 선택 필드 추가(0.3.0): `video.crop {x,y,w,h}`, `video.trimSec {start,end}`, `phases.selection {confidence, candidateCount}` | AI만 |
| P2-4 | `pose-sequence.md` 3·5절 `video.durationSec` | `--start/--end`로 자른 경우 원본 길이와 샘플 구간 길이가 다르다. 구현은 `frameCount / fps`(= 9절 예시 96/29.97 = 3.203)로 쓴다 | "샘플링된 구간의 길이"로 정의를 명시. 원본 길이가 필요하면 별도 필드 | 백엔드 `duration_sec` 의미 |
| P2-5 | `analysis-result.schema.json` `detail.reference` / 시드 JSON | 화면 녹화 기준 영상(`source.mp4`)은 UI·자막이 섞여 있어 나란히 보기에 그대로 쓰기 어렵다 | 선택 필드 `detail.reference.video.crop {x,y,w,h}`(또는 시드 `sourceVideoCrop`)로 프론트가 영상 영역만 확대해 보여 주게 하거나, 기준 영상은 crop한 사본을 올리는 것으로 정한다(후자는 계약 변경 없음, AI 배치 옵션 추가) | 프론트·백엔드 |
| P2-6 | `pipeline.md` 5절 (AI 문서, 반영함) | 실제 입력에 왜글·연습 스윙·연속 드릴이 있어 "최대 속도 ±3초 창" 휴리스틱으로는 스윙 1개를 안정적으로 못 고른다 | 후보 전체 평가 + 신뢰도 점수 방식으로 바꿨다(pipeline.md 13절). FINISH는 "속도 정착 또는 팔로스루 정점 중 먼저"로 확장 | 없음 |
| P2-7 | `analysis-result.schema.json` `warnings` enum (minor) | 사용자 영상에 스윙 후보가 여러 개였는지, 선택 신뢰도가 낮은지 알릴 코드가 없다 | `MULTIPLE_SWINGS_DETECTED`(후보 2개 이상), `SWING_SELECTION_UNCERTAIN`(신뢰도 0.5 미만) 추가 검토 | 프론트 경고 문구 |
| P2-8 | 클라우드 A9 / pipeline.md 10절 | **실측 완료(로컬, CPU 2코어)**: `pose_landmarker_full` 추론 22.4~23.5ms/프레임(설계 추정 30~80ms보다 빠름). 사용자 720p HEVC 229프레임 pose 단계 7.1초·compare 전체 9.0초, 프로 1080p HEVC 242프레임(crop) pose 단계 9.9~10.3초. 15초 30fps 영상은 웜 약 18~20초로 추정(pipeline.md 13.3) | Lambda 시작값(3008MB/300초) 유지 가능. 4단계에서 Lambda 메모리별 실측으로 확정 | 클라우드 Lambda 설정 |
| P2-9 | `pipeline.md` 11절 | `mediapipe==1.2.3` 휠(manylinux_2_28, py3-none)에서 API 확인: `from mediapipe.tasks.python import vision`, `BaseOptions`는 `mediapipe.tasks.python.core.base_options`, `mp.Image(image_format=mp.ImageFormat.SRGB, data=...)`, `mp.solutions` 없음. `vision` import 시 `cv2`·`matplotlib`이 실제로 import됨(설계 메모와 일치). OpenCV 5.0(FFmpeg 백엔드)은 HEVC 세로 영상을 회전 적용해 정상 디코딩 | 없음(기록) | 클라우드 Dockerfile |
| P2-10 | 기준 영상 사용 권리 (PM) | 예시 프로 영상은 제3자 채널의 쇼츠를 촬영한 것이다 | `source.mp4` 업로드(`--copy-source`) 전에 사용 권리 확인 필요(pose-sequence.md 5절 `sourceVideo` 설명대로). 확인 전에는 pose.json만 등록 | PM |
| P2-11 | `pipeline.md` 4절 품질 게이트 (AI 문서, 반영함) | 영상 전체 기준 핵심 관절 결측 20% 규칙이 정상적인 피니시 손목 가림(프로 왼손목 25.6%)과 탑의 트레일 손목 가림(오른손목 24%)을 실패로 판정했다 | 선택된 스윙 구간만 판정, ADDRESS~IMPACT+0.2초는 엄격·피니시는 어깨·골반만(13.1). `LOW_POSE_QUALITY`의 `detail.scope`로 어느 구간인지 남긴다 | 없음(에러 코드 동일) |
| P2-12 | 프로 쇼츠 영상 형식 (AI, 반영함) | 쇼츠가 루프되어 3.6초에 장면이 끊기고 어드레스로 점프한다. 스무딩이 이 점프를 빠른 다운스윙처럼 만들었다 | 썸네일 차이로 컷을 찾아 컷 단위로 처리(13.1). 기준 영상 소스로 쇼츠 화면 녹화를 쓸 때는 루프·자막·UI가 흔하므로, 가능하면 원본 영상 1스윙 구간을 받는 것을 권장 | PM(기준 영상 확보 방식) |
| P2-13 | `analysis-result` `summary.overallScore` (AI, 반영함) | 같은 프로의 두 스윙끼리도 기존 공식으로 약 30점 → 점수가 측정 잡음에 지배됨 | `100·exp(−max(0, d−0.4)/0.5)`로 변경(같은 프로 약 74, 사용자 56). 스키마 설명("휴리스틱 점수, 상대 비교용")은 그대로라 계약 변경 없음. **같은 사람이 같은 스윙을 2~3회 찍은 영상**이 있으면 보정 가능 — PM에게 촬영 요청 | 프론트 점수 안내 문구(실력 점수 아님) 유지 |

## 변경 이력

| 날짜 | 내용 |
|---|---|
| 2026-12-01 | 1단계 초안 |
| 2026-12-21 | 결정 003 반영: 실패 `result.json` 주장과 `error.json` 제거 요청 철회, 처리 시작 알림 제안 철회, Lambda 시작값 수용, 클라우드·백엔드 요청 답변 표 정리, 남은 불일치(C1~C5)·새 요청(B-1~B-6) 추가 |
| 2026-12-21 | **0.2.1 정합성 조정**(오케스트레이터): C1~C5·B-1~B-6 해결됨 표시, B-2를 통일 규칙 문장으로, 스위퍼 이름·값 `APP_ANALYSIS_TIMEOUT`=`PT120M`, `durationSec` 변환 서술 정정, 프론트 전달 사항에 API 필드 이름(`failure.errorCode`) 반영 |
| 2026-12-24 | 2단계 로컬 CLI 구현 중 발견 사항(6절 P2-1~P2-10) 추가 |
| 2026-12-24 | 실영상·실모델 보정: P2-8 실측값으로 갱신, P2-11~P2-13 추가 |
