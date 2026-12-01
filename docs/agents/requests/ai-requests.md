# AI 영역 → 다른 영역 요청 (1단계)

작성: AI 에이전트 / 기준 문서: [`ai/docs/pipeline.md`](../../../ai/docs/pipeline.md), [`contracts/messages/analysis-result.schema.json`](../../../contracts/messages/analysis-result.schema.json), [`contracts/pose/pose-sequence.md`](../../../contracts/pose/pose-sequence.md)

> 아래 수치는 **추정값**이다(실측 전). 2단계 로컬 CLI에서 프레임당 처리 시간을 재고, 4단계에서 Lambda 메모리별로 다시 측정해 이 문서를 갱신한다.

## 0. 병렬 초안과 맞춰 본 결과 (요약)

작성 중 올라온 `contracts/infra/architecture.md`, `contracts/storage/s3-keys.md`, `contracts/messages/analysis-request.schema.json`, `docs/agents/requests/backend-requests.md`를 읽고 맞춘 내용:

| 주제 | 다른 영역 초안 | AI 입장 |
|---|---|---|
| 실패 결과 위치 | 클라우드: `results/{id}/error.json` 별도 파일 + 이벤트 / 백엔드: 같은 `output.key`에 `status: FAILED` | **백엔드 안에 동의.** 실패도 `result.json`(= `output.key`)에 `status: FAILED`로 쓴다. 결과 스키마가 이미 이 형식이다. S3 이벤트는 `result.json` 하나에만 걸면 된다 → 클라우드에 `error.json` 키·이벤트 제거 요청 |
| 결과 키 | 백엔드: 메시지의 `output{bucket,key}`를 쓰라 | 동의. `result.json`은 `output.key`, 상세는 같은 폴더의 `detail.json` |
| 요약/상세 분리 | 백엔드: summary 분리 또는 앞쪽 직렬화 | **파일 분리로 답함.** `result.json` = 상태·에러·요약만(약 10KB), 프레임 데이터는 `detail.json`(`detailRef`로 참조). 별도 `summary.json`은 만들지 않음 |
| 전체 점수 이름 | 백엔드: `summary.overallScore` | 반영함(0~100, 휴리스틱) |
| `handedness` | 백엔드: 메시지에 `{user, reference}` 객체(선택) | **필요함, 유지 요청.** AI는 `handedness.user`만 사용하고, 기준 손잡이는 `pose.json` 값을 우선(다르면 경고). 없으면 RIGHT 가정 |
| Lambda 메모리·타임아웃 | 클라우드: 3008MB / 300초 / `/tmp` 1024MB / 가시성 1800초 | 보수적 시작값으로 **수용 가능**. 아래 1.1의 AI 추정(2048MB / 120초 / 512MB)으로 4단계 측정 후 내리는 것을 제안. 클라우드 초안의 "15초 = 900프레임" 가정은 AI가 30fps로 샘플링하므로 최대 약 450프레임 |
| 영상 크기·길이 | 백엔드 100MB / 클라우드 200MB·20초 | AI는 **≤ 100MB, 1.5~15초**를 제안(2.3). 숫자는 PM이 하나로 정해 주면 따름 |

---

## 1. 클라우드 영역에 요청

### 1.1 Lambda 함수 설정

| 항목 | 권장값 | 이유 |
|---|---|---|
| 패키지 형식 | 컨테이너 이미지 (ECR) | mediapipe 네이티브 라이브러리만 약 130MB라 zip 한도(250MB, 압축 해제 기준) 안에 넣기 어려움 |
| 아키텍처 | **x86_64** | mediapipe aarch64 휠도 있으나 2단계 검증은 x86_64로 함. arm64(Graviton, 단가 약 20% 저렴)는 검증 후 재검토 |
| 베이스 이미지 | `public.ecr.aws/lambda/python:3.12` | python:3.11 Lambda 이미지는 Amazon Linux 2(glibc 2.26)라 mediapipe 휠(`manylinux_2_28`) 설치 불가 |
| 메모리 | **2048MB** (측정 후 1769 / 3008과 비교) | 실제 메모리 사용은 400~700MB 추정. 메모리 = CPU 몫이라 추론 속도 확보 목적 |
| 타임아웃 | **120초** | 5초 영상 웜 7~15초, 최대 15초 영상 20~40초 + 콜드 스타트 3~8초 추정. 여유 2~3배 |
| Ephemeral storage(/tmp) | **512MB (기본값)** | 영상 1개(≤100MB, 백엔드에 업로드 상한 요청) + 기준 pose.json 캐시(수백 KB). 모델은 이미지에 포함 |
| 동시 실행 상한 | **SQS 이벤트 소스 매핑의 `MaximumConcurrency` = 2** | 비용 폭주 방지. 신규 계정은 계정 동시성 한도가 낮아 reserved concurrency 설정이 막힐 수 있어 ESM 쪽 상한을 권장 |
| VPC | **넣지 않음** (방식 A 또는 B일 때) | NAT Gateway 불필요 |

### 1.2 SQS 트리거

| 항목 | 권장값 | 이유 |
|---|---|---|
| batch size | **1** | 메시지 1개 = 분석 1건 = 수십 초. 묶으면 타임아웃·부분 실패 처리만 복잡해짐 |
| visibility timeout | **≥ 720초** | AWS 권장(함수 타임아웃의 6배 이상) |
| maxReceiveCount (redrive) | **3** → DLQ | 일시 오류 재시도 2회 |
| DLQ 보존 기간 | 14일 | 실패 원인 조사용 |

- Lambda는 `maxReceiveCount` 값을 알아야 "마지막 시도"에 FAILED 결과를 쓸 수 있다. 환경변수 `MAX_RECEIVE_COUNT`로 같은 값을 넣어 달라(1.4 참고).

### 1.3 이미지 크기와 ECR

- 예상 이미지 크기: **압축 해제 약 1.0~1.3GB, ECR 저장(압축) 약 350~450MB.**
  - 구성: 베이스 이미지 + mediapipe(네이티브 .so 약 130MB) + opencv-python-headless + numpy + matplotlib(mediapipe vision 모듈이 import함) + 모델 파일(수 MB). SciPy는 쓰지 않는다.
- ECR 프라이빗 저장소 프리티어(월 500MB, 가입 후 12개월 조건은 현재 문서로 확인 필요) 기준으로 **이미지 1개만 겨우 들어간다.** 수명주기 정책으로 **최신 1~2개만 유지**해 달라. 2개 유지 시 초과분은 월 수십 원 수준(GB당 월 $0.10 기준).
- 콜드 스타트는 이미지 크기 영향이 있지만 1인 사용이라 provisioned concurrency(유료)는 필요 없다.

### 1.4 환경변수 (이름만, 값은 IaC에서)

| 이름 | 의미 |
|---|---|
| `S3_MEDIA_BUCKET` | 클라우드 초안과 같음. 메시지의 bucket 일치 검사용(결과 위치 자체는 메시지 `output`을 따름) |
| `MAX_RECEIVE_COUNT` | SQS redrive의 maxReceiveCount와 같은 값 (**클라우드 초안 7.2에 추가 요청**) |
| `MAX_VIDEO_BYTES` | 클라우드 초안과 같음 |
| `MAX_VIDEO_SECONDS` | 허용 영상 길이 상한(기본 15) |
| `LOG_LEVEL` | `INFO` 기본 |
| `CALLBACK_URL`, `CALLBACK_TOKEN_PARAM` | 방식 B를 쓸 때만. 토큰은 SSM Parameter Store(SecureString) 이름 |

모델 경로는 이미지 안에 고정이라 환경변수로 받지 않는다.

### 1.5 Lambda 실행 역할 권한 (최소)

- `s3:GetObject`: `uploads/*`, `references/*`
- `s3:PutObject`: `results/*` (`result.json`, `detail.json`, 선택 `pose.json`)
- SQS 소비: `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:GetQueueAttributes` (분석 요청 큐)
- CloudWatch Logs 쓰기. **로그 보존 기간 7~14일** 권장
- (방식 B일 때) `ssm:GetParameter` + 해당 KMS 키 decrypt (콜백 토큰 1개)

### 1.6 프리티어 사용량 추정

- 1건당 약 2GB × 15~25초 ≈ **30~50 GB-초**(콜드 포함). Lambda 무료 한도(월 400,000 GB-초 — 현재 기준 확인 필요)면 월 약 8,000건 이상이라 1인 사용으로는 한도에 닿지 않는다.
- 결과 저장: 분석 1건당 S3 약 100~300KB(result.json 약 10KB + detail.json 90~270KB + 선택 pose.json 60~250KB). 1,000건이어도 0.5GB 미만.

---

## 2. 백엔드 영역에 요청

### 2.1 분석 요청 메시지 (`contracts/messages/analysis-request.schema.json`)
1. **`handedness`는 필요하다 — 초안의 `{user, reference}` 선택 필드를 유지해 달라** (백엔드 요청 7번 답). 리드 팔·다리 판정과 좌우 반전 비교에 쓴다. AI는 `handedness.user`를 사용하고, 기준 손잡이는 `pose.json`의 값을 신뢰한다(메시지 값과 다르면 pose.json 우선 + 로그). 생략 시 `RIGHT` 가정 + `HANDEDNESS_ASSUMED` 경고. 사용자 프로필(또는 업로드 시 입력)에서 가져오면 된다.
1-1. `output{bucket,key}` 필수 필드에 동의한다(요청 5번). 상세 파일은 `output.key`와 같은 폴더에 `detail.json`으로 쓴다. 모르는 필드는 무시한다. `schemaVersion`은 문자열 semver로 맞췄다(요청 6번).
2. 나머지 필드(`schemaVersion`, `analysisId`, `videoId`, `video{bucket,key}`, `referenceSwingId`, `reference{bucket,key}`, `cameraView`, `clubType`, `requestedAt`)는 그대로 입력으로 가정했다. `cameraView`는 **사용자가 촬영한 각도**를 뜻한다고 가정한다.
3. 결과 JSON에 `proGolferId`는 선택 필드로만 넣는다(요청 메시지에 없고, 기준 pose.json에서 읽어 확인용으로만 씀). 백엔드는 자기 DB 값을 기준으로 삼아 달라.

### 2.2 기준 스윙 선택
- 분석 요청 시 **사용자 `cameraView`와 같은 각도의 `ReferenceSwing`을 골라 달라.** 다르면 Lambda가 `CAMERA_VIEW_MISMATCH`로 실패한다(정면 영상과 후방 영상은 비교할 수 없음).
- `clubType`은 다르면 비교는 하되 `CLUB_TYPE_MISMATCH` 경고를 붙인다. 가능하면 같은 클럽의 기준을 우선 선택.
- 즉 `ReferenceSwing` 테이블에 `cameraView`, `clubType`, `handedness` 컬럼이 필요하다. 값은 `pose.json`과 같아야 한다(기준 시퀀스 등록 시 AI 배치 스크립트 출력값을 그대로 넣음).

### 2.3 업로드 제약 (프론트 안내와 함께)
- 영상 길이 1.5~15초, 파일 크기 **≤ 100MB**, 형식 mp4/mov(H.264 또는 HEVC), 24fps 이상.
- 서버에서 길이를 검사하기 어렵다면 크기만 presigned 조건(`content-length-range`)으로 막고, 길이는 Lambda가 `VIDEO_TOO_LONG`으로 거절한다.

### 2.4 결과 저장·제공
- **요약(result.json 전체, 압축 없이 약 10KB)만 DB에 저장**(JSON/TEXT 컬럼)하고, 상세(detail.json, 90~270KB)는 S3에 둔 채 키만 저장하는 것을 권장한다. 프론트에는 presigned GET URL을 주거나 백엔드가 그대로 전달.
- 결과의 `status`는 `COMPLETED` / `FAILED`만 온다. `PENDING`, `PROCESSING`은 백엔드가 관리한다.
- `schemaVersion`의 major가 모르는 값이면 저장은 하되 화면 표시는 막는 식으로 방어해 달라. 모르는 필드는 무시(minor 추가 대비).
- FAILED일 때 `error.retryable`이 true면 "다시 분석" 버튼, false면 "다시 촬영" 안내로 쓰면 된다. `error.message`는 사용자에게 그대로 보여줘도 되는 한국어 문장이다.

### 2.5 실패·중복 처리 (Lambda 동작 약속)
- 재시도해도 소용없는 오류(영상·포즈·기준 문제)는 **즉시 FAILED 결과를 쓰고 메시지를 정상 처리(삭제)** 한다.
- 일시 오류(S3 일시 장애 등)는 예외를 던져 SQS 재시도에 맡기고, **마지막 시도**(`ApproximateReceiveCount ≥ MAX_RECEIVE_COUNT`)에서는 `retryable: true`인 FAILED 결과를 쓴다.
- 남은 실행 시간이 10초 미만이면 처리를 멈추고 `PROCESSING_TIMEOUT` FAILED를 쓴다.
- 그래도 Lambda가 비정상 종료(메모리 초과 등)하면 결과가 안 써진 채 DLQ로 간다. 백엔드 초안의 **타임아웃 스위퍼**(진행 중 20분 경과 → FAILED)로 충분하다. Lambda 타임아웃(최대 300초) × 재시도 3회를 고려하면 20분 이상이면 안전하다.
- SQS는 같은 메시지를 두 번 줄 수 있다. 같은 `analysisId`면 같은 S3 키에 덮어쓰므로 결과는 같다. 백엔드 반영부도 `analysisId` 기준 upsert(멱등)로 만들어 달라.

### 2.6 `PROCESSING` 상태 전환
- 결과 JSON은 종료 상태만 담는다(요청 9번 답).
  - A: 백엔드 제안대로 처리 시작 시 `results/{analysisId}/status.json` = `{ "schemaVersion", "analysisId", "status": "PROCESSING", "startedAt" }`을 **쓸 수 있다**(PUT 1회). 이 파일에는 S3 이벤트를 걸지 않고 백엔드가 필요할 때 확인하는 용도. 클라우드 S3 키 규칙에 이 키 추가 필요. 처리 시간이 수십 초라 생략(`PENDING`→`COMPLETED`)해도 UX 차이는 작다 — PM 결정에 따른다.
  - B: 콜백 API에 시작 통지 1회 + 종료 통지 1회.

### 2.7 기준 시퀀스 등록 (요청 11번 답)
- `pose.json`에 `schemaVersion`, `video.fps`, `video.frameCount`, `video.durationSec`(**초 단위**, ms 아님 — 백엔드에서 `durationMs = round(durationSec·1000)`로 변환 요청)이 있다.
- **ID는 AI 배치 스크립트가 UUID를 생성**하는 것을 제안한다(프로 추가는 PM 로컬 실행이라 백엔드 API를 거치지 않음). `proGolferId`는 기존 프로에 스윙을 추가할 때 인자로 받는다. 배치는 S3 업로드 후 시드용 JSON(`proGolferId`, `referenceSwingId`, `cameraView`, `clubType`, `handedness`, `key`, `fps`, `frameCount`, `durationSec`)을 출력한다.
- 백엔드 예시의 `REFERENCE_LOAD_FAILED`는 결과 스키마에서 `REFERENCE_NOT_FOUND`(키 없음)와 `REFERENCE_INVALID`(형식·버전 불일치)로 나눴다. 백엔드 내부 코드 `RESULT_INVALID`, `ANALYSIS_TIMEOUT`은 결과 JSON에 나타나지 않는 백엔드 전용 코드로 이해한다.

---

## 3. 결과 반영 방식(A/B/C)에 대한 AI 쪽 의견

**AI 쪽 권장: A (S3 저장)**, 필요하면 A 위에 B를 "알림"으로만 얹는 형태.

| 방식 | AI 코드 관점 | 의견 |
|---|---|---|
| **A. S3 저장 → S3 이벤트(또는 폴링)로 백엔드 반영** | `detail.json` → `result.json` 순서로 put만 하면 끝. 비밀값·DB 드라이버 불필요. 재시도에도 멱등 | **권장.** 상세 데이터는 크기 때문에 어느 방식이든 S3에 써야 하므로 가장 자연스럽다. S3 이벤트는 `results/*/result.json` 접미사에만 걸면 "완료 표시"로 정확히 동작한다(result.json을 항상 마지막에 씀). 백엔드 수신 경로(S3 이벤트→SQS 결과 큐를 EC2가 폴링, 또는 EC2가 S3를 주기적으로 확인)는 백엔드·클라우드가 정하면 된다 |
| B. 백엔드 콜백 API 호출 | 결과 전송 HTTP 클라이언트 + 토큰 관리 + 콜백 실패 시 재시도 정책 추가 | 가능하지만 EC2 API를 Lambda(인터넷)에서 호출 가능하게 열어야 하고 토큰 관리가 생긴다. 콜백 실패 시 결과가 유실되지 않으려면 결국 S3에도 써야 함 → **A+B(알림만) 조합**이면 수용 가능 |
| C. Lambda → RDS 직접 쓰기 | DB 드라이버·접속 정보·백엔드 DB 스키마에 AI 코드가 결합됨. VPC 진입으로 S3 접근에 엔드포인트 필요 | **비권장.** 계약 경계(결과 JSON)가 무너지고, DB 스키마 변경이 AI 배포를 요구하게 된다. detail.json은 여전히 S3에 써야 함 |

어느 방식이든 **결과 JSON 형식(result.json / detail.json)은 동일**하다. B·C를 택하면 Lambda는 같은 result.json 내용을 콜백 본문 또는 DB 컬럼에 넣는다.

---

## 4. (참고) 프론트에 전달할 사항 — 오케스트레이터 경유

- 프로 영상 나란히 보기: `detail.alignment.path`의 기준 프레임을 `detail.reference.timeSec`로 시각 변환해 동기화한다.
- 그래프: 키프레임 막대그래프는 `summary.metrics[].keyframes`, 시간축 곡선은 `detail.timeSeries`(x축 `detail.user.timeSec`).
- 오버레이: `detail.user.landmarks`(사용자)와 `detail.referenceOverlay.landmarks`(프로 자세를 사용자 위치·체격에 맞춘 것)를 `skeletonEdges`로 그린다. 좌표는 0~1 정규화이므로 **화면에 실제로 그려지는 영상 영역**(레터박스 제외) 크기를 곱해야 한다. 프레임 동기화는 `video.currentTime`에 가장 가까운 `timeSec` 인덱스.
- `reliability: LOW` 지표는 흐리게 표시하거나 "참고용" 표시, 그리고 결과 화면 어딘가에 "2D 영상 기반 추정치" 안내 문구가 필요하다.
- `overallScore`는 실력 점수가 아니라는 안내가 필요하다.
