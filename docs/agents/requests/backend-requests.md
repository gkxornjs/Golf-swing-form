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
| B8 | 반영 | `analysisId` 기준 멱등. **이미 종료된 분석에 다시 이벤트가 오면 무시**(첫 종료 결과가 이김). 단 백엔드가 추정한 `FAILED(ANALYSIS_TIMEOUT)`만 늦게 온 실제 결과로 덮어쓴다 |
| B9 | 반영 | `Records` 없는 메시지는 무시·삭제 |
| B10 | 반영 | `ANALYSIS_TIMEOUT_MINUTES`(기본 120), 기준은 `published_at`, 코드 `ANALYSIS_TIMEOUT`. 추가로 `PENDING` 10분 초과 → `QUEUE_PUBLISH_FAILED` |
| B11 | **일부 반영** | `PROCESSING` = 분석 요청 발행 완료(D5)는 그대로. 다만 `PENDING`은 "업로드 전·중"이 아니라 **"분석 레코드 생성 후 발행 전"**으로 정의했다. 분석 레코드는 업로드 확인 후에 만들어지고, 업로드 진행 상태는 `swing_video.upload_status`(`AWAITING_UPLOAD`/`UPLOADED`)가 따로 가진다. 한 컬럼에 두 수명주기를 섞지 않기 위함 |
| B12 | 반영 | 모든 경로가 `/api/v1/...` |
| B13 | 반영 | `X-Origin-Verify` 불일치 → `403 ORIGIN_NOT_VERIFIED`. `/actuator/health`는 localhost만 예외. 로컬 프로필은 비밀값이 비어 있으면 검사 끔 |
| B14 | 반영 | architecture.md 7.1 이름으로 통일(`S3_MEDIA_BUCKET`, `SQS_ANALYSIS_REQUEST_QUEUE_URL`, `SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL`, `ANALYSIS_TIMEOUT_MINUTES`, `S3_PRESIGN_*`, `UPLOAD_MAX_BYTES`, `ORIGIN_VERIFY_SECRET`). 0.1.0의 `APP_S3_BUCKET`, `APP_SQS_ANALYSIS_REQUEST_QUEUE_URL`, `APP_ANALYSIS_TIMEOUT`, `APP_INTERNAL_CALLBACK_TOKEN`은 철회. **`APP_API_KEY`는 목록에 없어 아래 C1로 추가 요청** |
| B15 | 반영 (구현 단계) | Actuator health만 노출 |
| B16 | 반영 | Java 21 `bootJar`, `-Xmx512m` 기준(0.1.0의 `-Xmx384m` 제안 철회). 무거운 의존성 추가 시 알림 |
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
| 2.4 `error.retryable`, `error.message` | 반영 | `analysis_job.failure_retryable` 추가, API `failure.retryable`. 메시지는 그대로 표시 |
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
| A-1 | 필수 | **`contracts/messages/analysis-error.schema.json`**(D2)을 정의해 달라. 백엔드가 읽는 필드: `schemaVersion`, `analysisId`, 에러 코드, `message`(한국어), `retryable`, (선택) `completedAt`. 현재 결과 스키마의 `error{code, message, retryable}` 객체를 그대로 감싸는 형태를 가정하고 구현한다 — 필드 경로가 다르면 알려 달라 | `error.json` 파싱 |
| A-2 | 필수 | `analysis-result.schema.json`을 D2에 맞춰 달라: `result.json`의 `status`는 `COMPLETED`만, `error` 필드·`FAILED` 분기 제거(또는 deprecated 표시). 백엔드는 0.1.0 호환으로 `status: FAILED`인 result.json도 처리하지만 계약에서는 빠지는 게 맞다 | 실패 경로 단일화 |
| A-3 | 필수 | 결과 파일 위치는 메시지 `output.prefix` + 파일 이름으로 정해 달라. `detailRef.key`는 반드시 같은 prefix(`results/{analysisId}/`) 아래여야 한다(아니면 백엔드가 `RESULT_INVALID` 처리) | presigned GET 권한이 `results/*`에만 있음 |
| A-4 | 확인 | 결과 스키마의 `uuid` 패턴이 대문자를 허용한다(`[0-9a-fA-F]`). 키 규칙은 소문자뿐이므로 소문자 패턴으로 좁혀 주면 좋겠다. 백엔드는 항상 소문자로 보낸다 | s3-keys.md 2절 |
| A-5 | 확인 | 메시지 `schemaVersion` 0.1.0 → 0.2.0은 `output` 형식이 바뀐 **호환 안 되는 변경**이다. Lambda가 "major 일치"만 보면 0.x에서는 구분이 안 되므로, 0.x 동안은 지원 버전을 `0.2.x`로 검사해 달라 | 0.x semver |
| A-6 | 확인 | `ai-requests.md` 2.5의 "타임아웃 스위퍼 20분" 서술을 120분으로 고쳐 달라(1.2 표 참고) | 문서 일관성 |

### 2.2 클라우드 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| C1 | 필수 | architecture.md 7.1에 **`APP_API_KEY`**(SSM SecureString `/golf/prod/backend/api-key` 제안)를 추가해 달라 | 모든 API의 `X-API-Key` 검사(D5) |
| C2 | 필수 | EC2 역할 `golf-api-role`에 **`s3:GetObject` on `{media}/references/*/source.*`**(또는 `references/*`)를 추가해 달라. 현재는 `references/*` 권한이 없어 기준 원본 영상(`source.{ext}`) presigned GET이 403이 된다. `ListBucket` prefix 조건에도 `references/*` 추가 필요(없는 기준 영상 확인 시 404 구분) | 나란히 보기(D5 기준 영상 키) |
| C3 | 필수 | **CloudFront 사용자 지정 오류 응답(403/404 → `/index.html` 200)은 배포 전체에 적용되어 `/api/*` 응답도 바꾼다.** 그러면 API의 `403 ORIGIN_NOT_VERIFIED`, `404 ANALYSIS_NOT_FOUND` 등이 HTML 200으로 바뀌어 프론트가 에러를 구분할 수 없다. SPA 라우팅은 기본 동작(`/*`)에만 CloudFront Function(뷰어 요청에서 확장자 없는 경로를 `/index.html`로 재작성)으로 처리하는 방식을 검토해 달라 | API 에러 계약 보존 |
| C4 | 확인 | Lambda `MAX_VIDEO_SECONDS`가 architecture.md 7.2에 `20`으로 되어 있다. D3는 15초이므로 `15`로 맞춰 달라 | D3 |
| C5 | 확인 | 4단계 검증 항목에 "`X-API-Key` 헤더가 CloudFront `/api/*`에서 GET·POST 모두 오리진으로 전달되는지"를 넣어 달라 | B21 답 |
| C6 | 확인 | 분석 요청 큐의 가시성 타임아웃·`maxReceiveCount`를 바꾸면 백엔드 `ANALYSIS_TIMEOUT_MINUTES`(≥ 가시성 × maxReceiveCount + 여유)도 같이 바꿔야 한다. architecture.md 6.1에 이 연결을 한 줄 적어 달라 | 스위퍼 오판 방지 |
| C7 | 확인 | s3-keys.md 2절 키 표와 7절 이벤트 표는 0.2.0 계약과 일치한다(`result.json`·`error.json`, `detail.json`은 `{name}.{ext}` 규칙). 백엔드 쪽 추가 요청 없음. 1절 "결정이 바뀌면…" 문구와 001 `proposed` 전제는 003으로 갱신 필요 | 문서 일관성 |

### 2.3 프론트 영역

| # | 우선 | 요청 |
|---|---|---|
| F-1 | 필수 | 모든 API 호출에 `X-API-Key` 헤더(읽기 포함). 키는 빌드에 넣지 말고 최초 1회 입력받아 localStorage에 보관. `401 UNAUTHORIZED`면 키 입력 화면으로. `X-Origin-Verify`는 보내지 않는다(CloudFront가 붙임) |
| F-2 | 필수 | 업로드: 브라우저에서 **영상 길이를 먼저 확인**(15초 초과면 안내, 서버는 검사하지 않음) → `POST /videos/upload-url`에 `contentType`, `contentLength`(= `File.size`) → `uploadUrl`에 PUT, `uploadHeaders`를 그대로 붙이고 파일 자체를 본문으로(크기가 다르면 S3 403) → `POST /videos/{videoId}/analyses`. URL은 15분 후 만료 |
| F-3 | 필수 | 기준 스윙은 영상과 **같은 `cameraView`**여야 한다(아니면 422). 클럽은 달라도 되지만 같은 클럽을 우선 보여 주길 권장 |
| F-4 | 필수 | 상태 폴링 3초. 보통 첫 응답부터 `PROCESSING`. 5분 넘게 `PROCESSING`이면 간격을 늘리고 지연 안내. `FAILED`면 `failure.message`를 표시하고 `failure.retryable`로 "다시 분석"/"다시 촬영" 분기. 모르는 `failure.code`도 `message`로 표시 |
| F-5 | 필수 | 결과: `summary`·`warnings`로 1차 화면, 프레임 데이터는 `detail.url`(detail.json, 1시간)을 직접 `fetch`. `videoAvailable: false`면 "원본 영상이 보관 기간(30일)이 지나 삭제됨" 안내. `referenceVideo`는 null 가능. URL 만료(S3 403) 시 결과 API 재호출 |
| F-6 | 필수 | 에러는 `application/problem+json`, `code`로 분기(목록: openapi `ErrorCode`, `ORIGIN_NOT_VERIFIED` 추가) |
| F-7 | 확인 | 0.1.0 → 0.2.0 필드 변경: 요청 `fileSizeBytes` → `contentLength`, 상태 `startedAt` → `publishedAt`, 기준 스윙 `durationMs` → `durationSec`, 결과 `detail`이 `detail.json`을 가리킴, `failure.retryable`·`warnings`·`videoAvailable` 추가 |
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
| 클라우드 9 (JVM) | 해결 — architecture.md 값(`-Xmx512m`) 수용 |
| 클라우드 10 (PostgreSQL) | 해결 — 최신 메이저 |
| 환경변수 표 | 해결 — architecture.md 7.1 이름으로 통일, `APP_API_KEY`만 C1 |
| 프론트 1~7 | 2.3으로 갱신 |
