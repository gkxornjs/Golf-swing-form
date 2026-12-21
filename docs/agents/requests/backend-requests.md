# 백엔드 → 다른 영역 요청 (1단계, 0.2.0 갱신)

- 작성: 백엔드 에이전트 / 갱신일: 2026-12-21
- 기준 결정: [`docs/decisions/003-phase1-pm-decisions.md`](../../decisions/003-phase1-pm-decisions.md)
- 근거 계약(모두 draft **0.2.0**): `contracts/api/openapi.yaml`, `contracts/db/erd.md`, `contracts/messages/analysis-request.schema.json`
- 표시: **[필수]**(답이 없으면 백엔드 구현이 막힘) / **[확인]**(가정했으니 맞는지 확인) / **[제안]**

0.1.0의 요청 중 결정 003과 다른 영역 초안으로 해결된 것은 맨 아래 "0.1.0 요청 처리 결과"에 정리했다.

---

## 1. 받은 요청 처리 결과

### 1.1 클라우드 요청 (`cloud-requests.md` B1~B21)

| # | 결과 | 반영 위치 / 이유 |
|---|---|---|
| B1 | 반영 (변형) | 메시지에 `schemaVersion`, `analysisId`, `video{bucket,key}`, `reference{bucket,key}` 있음. `bucket`은 항상 `S3_MEDIA_BUCKET`. `output`은 D2에 따라 `{bucket, prefix}` |
| B2 | 반영 | `POST /videos/upload-url` 요청 필드를 `contentType`, `contentLength`로 맞춤(0.1.0의 `fileSizeBytes` 이름 변경). 허용 형식·200MiB 검사, 두 값을 서명, 확장자 `mp4`/`mov`, 만료 900초 |
| B3 | 반영 | 분석 요청 API에서 `HeadObject`로 존재·`ContentLength` 확인 후에만 발행 |
| B4 | 반영 | 키 형식 그대로, UUID 소문자. OpenAPI `Uuid`·메시지 스키마에 소문자 패턴 추가 |
| B5 | 반영 | PostgreSQL(RDS 최신 메이저) + Flyway |
| B6 | 반영 | `WaitTimeSeconds=20`, `MaxNumberOfMessages=10`, 키 URL 디코딩 후 파싱 (erd.md "결과 반영") |
| B7 | 반영 | DB 커밋 후 `DeleteMessage` |
| B8 | 반영 (0.2.1 수정) | `analysisId` 기준 멱등. 규칙: **`result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시.** 그 밖의 중복은 무시(erd.md 설계 결정 2). 0.2.0의 "첫 종료 결과 우선, `ANALYSIS_TIMEOUT`만 예외"는 철회 |
| B9 | 반영 | `Records` 없는 메시지는 무시·삭제 |
| B10 | 반영 | `APP_ANALYSIS_TIMEOUT`(기본 `PT120M`), 기준은 `published_at`, 코드 `ANALYSIS_TIMEOUT`. 추가로 `PENDING` 10분 초과 → `QUEUE_PUBLISH_FAILED` |
| B11 | **일부 반영** | `PROCESSING` = 분석 요청 발행 완료(D5)는 그대로. 다만 `PENDING`은 "업로드 전·중"이 아니라 **"분석 레코드 생성 후 발행 전"**으로 정의했다. 분석 레코드는 업로드 확인 후에 만들어지고, 업로드 진행 상태는 `swing_video.upload_status`(`AWAITING_UPLOAD`/`UPLOADED`)가 따로 가진다. 한 컬럼에 두 수명주기를 섞지 않기 위함 |
| B12 | 반영 | 모든 경로가 `/api/v1/...` |
| B13 | 반영 | `X-Origin-Verify` 불일치 → `403 ORIGIN_NOT_VERIFIED`. `/actuator/health`는 localhost만 예외. 로컬 프로필은 비밀값이 비어 있으면 검사 끔 |
| B14 | 반영 (0.2.1 수정) | architecture.md 7.1 이름(`APP_` 접두, 기간은 ISO-8601 Duration)으로 통일: `APP_API_KEY`, `APP_ORIGIN_VERIFY_SECRET`, `APP_S3_BUCKET`, `APP_S3_PRESIGN_PUT_TTL`(`PT15M`), `APP_S3_PRESIGN_VIDEO_GET_TTL`(`PT1H`), `APP_S3_PRESIGN_RESULT_GET_TTL`(`PT10M`), `APP_UPLOAD_MAX_BYTES`, `APP_SQS_ANALYSIS_REQUEST_QUEUE_URL`, `APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL`, `APP_ANALYSIS_TIMEOUT`(`PT120M`), `APP_CORS_ALLOWED_ORIGINS`. 0.2.0 중간본의 접두 없는 이름(`S3_MEDIA_BUCKET` 등)은 철회(`S3_MEDIA_BUCKET`은 Lambda 변수). `APP_INTERNAL_CALLBACK_TOKEN`은 B안 미채택으로 없음 |
| B15 | 반영 (구현 단계) | Actuator health만 노출 |
| B16 | 반영 | Java 21 `bootJar`, architecture.md 7.1의 `JAVA_TOOL_OPTIONS`(`-Xms256m -Xmx384m -XX:+UseSerialGC -XX:MaxMetaspaceSize=128m`) 기준. 무거운 의존성 추가 시 알림 |
| B17 | 반영 | 운영 CORS 끔, 로컬만 `APP_CORS_ALLOWED_ORIGINS` |
| B18 | 반영 | 결과 조회에 `videoAvailable` 추가, `HeadObject` 404면 `userVideo: null` |
| B19 | **미반영** | 현재 API에 영상·분석 **삭제 기능이 없다**(프론트 요구 미접수). 삭제 API를 추가할 때 `uploads/...`와 `results/{analysisId}/` 객체를 함께 지우도록 계약에 넣겠다 |
| B20 | 반영 (구현 단계) | S3 이벤트 샘플 JSON을 `backend/src/test/resources/sqs/`에 둔다 |
| B21 | 답변 | `Authorization`이 아니라 **사용자 지정 헤더 `X-API-Key`**. `AllViewerExceptHostHeader` 정책이면 전달될 것으로 보며, 4단계에서 GET·POST 모두 확인 요청(C5) |

### 1.2 AI 요청 (`ai-requests.md` 2절)

| 항목 | 결과 | 반영 위치 / 이유 |
|---|---|---|
| 2.1-1 `handedness` 유지 | 반영 | 메시지 `handedness{user, reference}` 유지, 백엔드가 항상 채움. `user` 출처: 업로드 요청의 선택 필드 `handedness`(→ `swing_video.handedness`), 없으면 사용자 기본값 |
| 2.1-1-1 `output{bucket,key}` | 대체됨 | D2에 따라 `output{bucket, prefix}`. Lambda는 `{prefix}detail.json` → `{prefix}result.json`(마지막), 실패 시 `{prefix}error.json`만 |
| 2.1-2 `cameraView` = 사용자 촬영 각도 | 확인 | 메시지 설명에 명시 |
| 2.1-3 `proGolferId`는 백엔드 DB 기준 | 확인 | |
| 2.2 같은 `cameraView` 기준 선택 | 반영 | 다르면 API가 `422 VIDEO_REFERENCE_MISMATCH`로 발행 전에 거부 |
| 2.2 `clubType` 다르면 경고만 | 반영 | 0.1.0은 clubType 불일치도 422였으나 **허용으로 완화**. 메시지 `clubType`은 사용자 영상 값 |
| 2.2 `ReferenceSwing`에 `cameraView`, `clubType`, `handedness` | 반영 | `reference_swing.handedness` 추가 |
| 2.3 업로드 제약 100MB·1.5~15초 | 대체됨 | D3: 200MiB·15초. 최소 길이·fps는 백엔드가 검사하지 않음(Lambda `VIDEO_TOO_SHORT`, `VIDEO_UNSUPPORTED`). `content-length-range`는 presigned PUT에 없어 `Content-Length` 서명으로 대신함 |
| 2.4 result.json 전체를 DB, detail.json은 키만 | 반영 | `analysis_result.result_json`(JSONB), `detail_s3_key`. 결과 API는 `detail.json` presigned URL을 줌 |
| 2.4 모르는 major는 저장하되 표시 차단 | **변형 반영** | DB에는 저장하지 않고 `FAILED(RESULT_INVALID)` 처리. 원본은 S3 `results/`에 영구 보관되므로 백엔드 수정 후 재반영 가능. 프론트가 버전별 표시 차단 로직을 갖지 않아도 되게 하기 위함 |
| 2.4 실패 `retryable`, `message` | 반영 (0.2.1 수정) | `error.json` 최상위 `errorCode` → `failure_code`, `message` → `failure_message`(varchar 500), `retryable` → `failure_retryable`. API는 같은 이름 `failure.errorCode`·`failure.message`·`failure.retryable`. 메시지는 그대로 표시 |
| 2.5 멱등 upsert | 반영 | erd.md "결과 반영" |
| 2.5 스위퍼 20분이면 충분 | **미반영** | 120분 사용. 크래시가 나면 메시지는 가시성 타임아웃(1800초) 뒤에야 재수신되므로 최악 1800초 × 3회 ≈ 90분 뒤 DLQ로 간다. 20분이면 정상 재시도 중인 분석을 FAILED로 만든다 |
| 2.6 `status.json` | 해당 없음 | D5로 두지 않음 |
| 2.7 `durationSec` | 반영 | 변환하지 않고 `reference_swing.duration_sec`(초)로 저장, API도 `durationSec` |
| 2.7 ID는 AI 배치가 생성 | 반영 | 시드 JSON → PM이 시드 SQL로 등록 |
| 2.7 `REFERENCE_NOT_FOUND`/`REFERENCE_INVALID`, 백엔드 전용 코드 | 확인 | 백엔드 전용: `ANALYSIS_TIMEOUT`, `QUEUE_PUBLISH_FAILED`, `RESULT_INVALID`(결과 파일에는 나오지 않음) |

---

## 2. 새 요청

### 2.1 AI 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| A-1 | **해결됨** | `analysis-error.schema.json` 0.2.0이 정의됨. 백엔드는 AI 스키마의 **최상위 필드** `schemaVersion`, `analysisId`, `status`(`FAILED`), `errorCode`, `message`(한국어, 500자 이내), `retryable`, `occurredAt`을 읽는다(선택 `videoId`, `referenceSwingId`, `attempt`, `processingMs`, `pipeline`, `detail`은 로그용). 0.2.0 초안의 중첩 `error{code, message, retryable}`·`completedAt` 가정은 철회(erd.md 0.2.1) | `error.json` 파싱 |
| A-2 | **해결됨** | (AI 0.2.0 반영: `status` const `COMPLETED`, `error` 제거) `analysis-result.schema.json`을 D2에 맞춰 달라: `result.json`의 `status`는 `COMPLETED`만, `error` 필드·`FAILED` 분기 제거(또는 deprecated 표시). (0.2.1: 백엔드의 0.1.0 `status: FAILED` result.json 호환 처리도 제거 — `RESULT_INVALID`) | 실패 경로 단일화 |
| A-3 | **해결됨** | (AI 0.2.0 반영) 결과 파일 위치는 메시지 `output.prefix` + 파일 이름으로 정해 달라. `detailRef.key`는 반드시 같은 prefix(`results/{analysisId}/`) 아래여야 한다(아니면 백엔드가 `RESULT_INVALID` 처리) | presigned GET 권한이 `results/*`에만 있음 |
| A-4 | **해결됨** | (AI 0.2.0에서 소문자 패턴) 결과 스키마의 `uuid` 패턴이 대문자를 허용한다(`[0-9a-fA-F]`). 키 규칙은 소문자뿐이므로 소문자 패턴으로 좁혀 주면 좋겠다. 백엔드는 항상 소문자로 보낸다 | s3-keys.md 2절 |
| A-5 | **해결됨** | (pipeline.md: 0.x 동안 major.minor, 현재 `0.2.x`) 메시지 `schemaVersion` 0.1.0 → 0.2.0은 `output` 형식이 바뀐 **호환 안 되는 변경**이다. Lambda가 "major 일치"만 보면 0.x에서는 구분이 안 되므로, 0.x 동안은 지원 버전을 `0.2.x`로 검사해 달라 | 0.x semver |
| A-6 | **해결됨** | (ai-requests.md B-4가 120분) `ai-requests.md` 2.5의 "타임아웃 스위퍼 20분" 서술을 120분으로 고쳐 달라(1.2 표 참고) | 문서 일관성 |

### 2.2 클라우드 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| C1 | **해결됨** | (architecture.md 7.1에 `APP_API_KEY` 있음) architecture.md 7.1에 **`APP_API_KEY`**(SSM SecureString `/golf/prod/backend/api-key` 제안)를 추가해 달라 | 모든 API의 `X-API-Key` 검사(D5) |
| C2 | **해결됨** | (architecture.md 5.1 `ReferencesRead`, `MediaList` 조건 없음) EC2 역할 `golf-api-role`에 **`s3:GetObject` on `{media}/references/*/source.*`**(또는 `references/*`)를 추가해 달라. 현재는 `references/*` 권한이 없어 기준 원본 영상(`source.{ext}`) presigned GET이 403이 된다. `ListBucket` prefix 조건에도 `references/*` 추가 필요(없는 기준 영상 확인 시 404 구분) | 나란히 보기(D5 기준 영상 키) |
| C3 | **해결됨** | (architecture.md 0.2.1 2.1절: 사용자 지정 오류 응답 제거, 기본 동작 전용 CloudFront Function `golf-spa-rewrite`) **CloudFront 사용자 지정 오류 응답(403/404 → `/index.html` 200)은 배포 전체에 적용되어 `/api/*` 응답도 바꾼다.** 그러면 API의 `403 ORIGIN_NOT_VERIFIED`, `404 ANALYSIS_NOT_FOUND` 등이 HTML 200으로 바뀌어 프론트가 에러를 구분할 수 없다. SPA 라우팅은 기본 동작(`/*`)에만 CloudFront Function(뷰어 요청에서 확장자 없는 경로를 `/index.html`로 재작성)으로 처리하는 방식을 검토해 달라 | API 에러 계약 보존 |
| C4 | **해결됨** | (architecture.md 7.2 = 15) Lambda `MAX_VIDEO_SECONDS`가 architecture.md 7.2에 `20`으로 되어 있다. D3는 15초이므로 `15`로 맞춰 달라 | D3 |
| C5 | **해결됨** | (architecture.md 2.1: GET·POST 확인) 4단계 검증 항목에 "`X-API-Key` 헤더가 CloudFront `/api/*`에서 GET·POST 모두 오리진으로 전달되는지"를 넣어 달라 | B21 답 |
| C6 | **해결됨** | (architecture.md 6.1·6.4) 분석 요청 큐의 가시성 타임아웃·`maxReceiveCount`를 바꾸면 백엔드 `APP_ANALYSIS_TIMEOUT`(≥ 가시성 × maxReceiveCount + 여유)도 같이 바꿔야 한다. architecture.md 6.1에 이 연결을 한 줄 적어 달라 | 스위퍼 오판 방지 |
| C7 | **해결됨** | (s3-keys.md 0.2.0 머리말이 003·001 accepted 기준) s3-keys.md 2절 키 표와 7절 이벤트 표는 0.2.0 계약과 일치한다(`result.json`·`error.json`, `detail.json`은 `{name}.{ext}` 규칙). 백엔드 쪽 추가 요청 없음. 1절 "결정이 바뀌면…" 문구와 001 `proposed` 전제는 003으로 갱신 필요 | 문서 일관성 |

### 2.3 프론트 영역

| # | 우선 | 요청 |
|---|---|---|
| F-1 | 필수 | 모든 API 호출에 `X-API-Key` 헤더(읽기 포함). 키는 빌드에 넣지 말고 최초 1회 입력받아 localStorage에 보관. `401 UNAUTHORIZED`면 키 입력 화면으로. `X-Origin-Verify`는 보내지 않는다(CloudFront가 붙임) |
| F-2 | 필수 | 업로드: 브라우저에서 **영상 길이를 먼저 확인**(15초 초과면 안내, 서버는 검사하지 않음) → `POST /videos/upload-url`에 `contentType`, `contentLength`(= `File.size`) → `uploadUrl`에 PUT, `uploadHeaders`를 그대로 붙이고 파일 자체를 본문으로(크기가 다르면 S3 403) → `POST /videos/{videoId}/analyses`. URL은 15분 후 만료 |
| F-3 | 필수 | 기준 스윙은 영상과 **같은 `cameraView`**여야 한다(아니면 422). 클럽은 달라도 되지만 같은 클럽을 우선 보여 주길 권장 |
| F-4 | 필수 | 상태 폴링 3초. 보통 첫 응답부터 `PROCESSING`. 5분 넘게 `PROCESSING`이면 간격을 늘리고 지연 안내. `FAILED`면 `failure.message`를 표시하고 `failure.retryable`로 "다시 분석"/"다시 촬영" 분기. 모르는 `failure.errorCode`도 `message`로 표시. `FAILED`는 드물게 나중에 `COMPLETED`로 바뀔 수 있다(`result.json` 우선 규칙) — 목록·상세 재진입 시 서버 상태를 따른다 |
| F-5 | 필수 | 결과: `summary`·`warnings`로 1차 화면, 프레임 데이터는 `detail.url`(detail.json, **10분**)을 직접 `fetch`. 영상 URL은 1시간. `videoAvailable: false`면 "원본 영상이 보관 기간(30일)이 지나 삭제됨" 안내. `referenceVideo`는 null 가능. URL 만료(S3 403) 시 결과 API 재호출 |
| F-6 | 필수 | 에러는 `application/problem+json`, `code`로 분기(목록: openapi `ErrorCode`, `ORIGIN_NOT_VERIFIED` 추가) |
| F-7 | 확인 | 0.1.0 → 0.2.0 필드 변경: 요청 `fileSizeBytes` → `contentLength`, 상태 `startedAt` → `publishedAt`, 기준 스윙 `durationMs` → `durationSec`, 결과 `detail`이 `detail.json`을 가리킴, `failure.retryable`·`warnings`·`videoAvailable` 추가. 0.2.1: `failure.code` → `failure.errorCode`(AI `error.json`과 같은 이름, enum `AnalysisFailureCode`) |
| F-8 | 확인 | `docs/agents/requests/frontend-api-needs.md`가 아직 없다. 빠진 API(삭제, 영상 목록, 사용자 손잡이 설정 등)가 있으면 그 문서에 적어 달라 |

---

## 3. 0.1.0 요청 처리 결과

| 0.1.0 요청 | 상태 |
|---|---|
| AI 1 (`schemaVersion`·`analysisId`·`status`) | 해결 — 결과 스키마에 있음 |
| AI 2 (실패도 같은 키에) | **대체** — D2: `error.json` 별도 파일 |
| AI 3·4 (요약 분리 / 직렬화 순서) | 해결 — `result.json`(요약) / `detail.json`(상세) 파일 분리 |
| AI 5·6·8 (`output`, semver, 멱등) | 해결 — `output`은 D2로 `prefix` |
| AI 7 (`handedness` 필요?) | 해결 — 필요, 유지 |
| AI 9 (`status.json`) | 해결 — D5로 두지 않음 |
| AI 10 (영상 제약) | 해결 — D3 |
| AI 11 (pose 메타·ID 생성 주체) | 해결 — `durationSec`, AI 배치가 ID 생성 |
| 클라우드 1·3 (키 규칙, 버킷 1개) | 해결 — s3-keys.md |
| 클라우드 2 (기준 영상 키) | 해결 — `source.{ext}`(D5). EC2 읽기 권한은 C2 |
| 클라우드 4 (CORS) | 해결 — s3-keys.md 5절 |
| 클라우드 5 (수명주기) | 해결 — 30일, `videoAvailable` |
| 클라우드 6 (IAM) | 해결 — architecture.md 5.1. 단 `references/*` 없음 → C2 |
| 클라우드 7 (큐 설정) | 해결 — 표준 큐, 1800초, maxReceiveCount 3 |
| 클라우드 8 (HTTPS) | 해결 — CloudFront 같은 출처 `/api/*` |
| 클라우드 9 (JVM) | 해결 — architecture.md 값(`-Xmx384m`) 수용 |
| 클라우드 10 (PostgreSQL) | 해결 — 최신 메이저 |
| 환경변수 표 | 해결 — architecture.md 7.1 이름으로 통일, `APP_API_KEY`만 C1 |
| 프론트 1~7 | 2.3으로 갱신 |

---

## 0.2.1 정합성 조정 (오케스트레이터, 2026-12-21)

| 항목 | 내용 |
|---|---|
| `error.json` 형식 | AI `analysis-error.schema.json`의 최상위 `errorCode`·`message`·`retryable`·`occurredAt`이 기준. 중첩 `error{code,message,retryable}` 가정 제거(erd.md, openapi.yaml, 이 문서 A-1·1.2) |
| 결과 우선순위 | `result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시(B8) |
| 스위퍼·환경변수 | `APP_ANALYSIS_TIMEOUT` = `PT120M`. 백엔드 환경변수는 architecture.md 7.1의 `APP_` 이름(B14) |
| API | `failure.code` → `failure.errorCode`, `AnalysisFailureCode` enum(AI 14 + 백엔드 전용 3), presigned GET 만료 영상 3600초 / `detail.json` 600초 |
| 클라우드 요청 C1~C7, AI 요청 A-1~A-6 | 모두 해결됨 |
