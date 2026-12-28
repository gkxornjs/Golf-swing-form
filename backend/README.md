# backend

Spring Boot API 서버. 담당: 백엔드 에이전트 ([docs/agents/backend.md](../docs/agents/backend.md))

계약 기준: OpenAPI 0.4.0, ERD 0.4.0, 분석 요청 메시지 0.3.1, AI 결과 0.4.x(+전환기 0.3.x)·에러 0.3.0, 지표 카탈로그 0.2.0, S3 키 0.3.0, 인프라 0.3.0.

## 기술 스택

| 항목 | 선택 |
|---|---|
| 런타임 | Java 21, Spring Boot 3.5.x (web, validation, data-jpa, actuator만) |
| DB | PostgreSQL 16+, Flyway(`V1__init.sql`), JPA `ddl-auto=validate` |
| AWS | SDK v2: S3(presign·HeadObject·GetObject), SQS. HTTP 클라이언트는 `url-connection-client` 하나만(Apache·Netty 제외 — 1GB EC2) |
| 테스트 | JUnit 5, MockMvc, zonky embedded PostgreSQL 16(Docker 불필요), networknt json-schema-validator(openapi.yaml 스키마를 JSON Schema 2020-12로 변환해 응답 검증 + 메시지 스키마 검증) |

## 구조

```
backend/
├── build.gradle                # processResources가 ../contracts의 카탈로그·AI 예시를 jar에 복사(레포에 사본 없음)
├── .env.example                # 환경변수 이름만
└── src/main/java/com/golfswing/
    ├── common/
    │   ├── config/             # AppProperties(app.*), 프로필 가드(prod), 로컬 CORS, 스케줄링, Clock
    │   ├── error/              # ErrorCode, ApiException, ProblemFactory, GlobalExceptionHandler (problem+json + code)
    │   ├── security/           # ApiKeyFilter: X-Origin-Verify → X-API-Key, /actuator는 loopback만
    │   └── web/                # 쿼리 파라미터 검사(page·size·limit·rulesLine)
    ├── user/                   # app_user(시드 1명), CurrentUser
    ├── video/                  # swing_video, POST /videos/upload-url, 24h 미업로드 정리
    ├── analysis/
    │   ├── AnalysisRequestService      # POST /videos/{id}/analyses (baseline 422, HeadObject 409, 중복 200, 발행 503)
    │   ├── AnalysisRequestMessageFactory  # SQS 메시지 0.3.1
    │   ├── AnalysisResultIngestionService # 상태 변경의 유일한 진입점(markPublished/applyResult/markFailed, 우선순위 규칙)
    │   ├── AnalysisQueryService, ListSummaryMapper  # 상태·결과·목록(scoreScheme, rulesLine)
    │   ├── TimeoutSweeper      # PROCESSING 120분 / PENDING 10분
    │   ├── ResultVersions      # 결과 버전 지원 범위, rulesLine
    │   ├── ingest/             # ResultEventConsumer(롱 폴링 스레드), ResultEventProcessor(S3 이벤트 1건 처리)
    │   └── web/                # 컨트롤러·DTO
    ├── metrics/                # GET /metrics(카탈로그 그대로 + ETag), GET /metrics/{id}/history(JSONB 쿼리)
    └── infra/
        ├── storage/            # ObjectStorage 인터페이스, S3Keys(키 규칙), PresignedUrl
        ├── queue/              # AnalysisRequestPublisher, ResultEventSource 인터페이스
        ├── aws/                # S3·SQS 구현 (app.infra-mode=aws)
        └── local/              # 파일시스템·인메모리 구현, 가짜 Lambda, 개발용 엔드포인트 (app.infra-mode=local)
```

## 로컬 실행 (AWS 없이)

### 1. DB 준비 (PostgreSQL 16 이상)

```bash
# Docker가 있으면
docker run -d --name golf-pg -p 5432:5432 -e POSTGRES_USER=golf -e POSTGRES_PASSWORD=golf -e POSTGRES_DB=golf postgres:16

# 또는 로컬 설치본
sudo -u postgres psql -c "CREATE USER golf WITH PASSWORD 'golf';" -c "CREATE DATABASE golf OWNER golf;"
```

테이블은 서버 기동 시 Flyway가 만든다(`src/main/resources/db/migration/V1__init.sql`).

### 2. 서버 실행

```bash
cd backend
SPRING_PROFILES_ACTIVE=local ./gradlew bootRun
```

`local` 프로필 기본값: DB `jdbc:postgresql://localhost:5432/golf`(golf/golf), API 키 `local-dev-key`, `X-Origin-Verify` 검사 끔, CORS `http://localhost:5173` 허용, 저장소 `backend/build/local-s3/`. `bootRun`은 EC2와 같은 힙 옵션(`-Xmx384m` 등)으로 뜬다.

### 3. 로컬 모드가 AWS를 대신하는 방법 (`app.infra-mode=local`)

| AWS | 로컬 대체 | 비고 |
|---|---|---|
| S3 presigned PUT/GET | `http://localhost:8080/local-s3/{key}?X-Local-Expires=...` | 브라우저가 실제로 PUT·GET할 수 있다(Range 지원). `/api` 밖이라 API 키 불필요(실제 presigned URL과 같음). 만료 검사함 |
| S3 HeadObject/GetObject | `build/local-s3/` 아래 파일 | 키 규칙은 운영과 동일 |
| SQS 분석 요청 발행 | 로그 + 메모리 보관 | `GET /api/v1/dev/sent-messages`로 최근 메시지 확인 |
| Lambda | **가짜 Lambda**(`LocalResultSimulator`) | 발행 후 `APP_LOCAL_AUTO_RESULT_DELAY`(기본 5초) 뒤 AI 계약 예시(`analysis-result.example.json`)를 이 분석의 ID·설정으로 바꿔 `pose.json → detail.json → result.json` 순서로 쓴다. `APP_LOCAL_AUTO_RESULT=FAILED`면 `error.json`(예시), `NONE`이면 아무것도 안 함 |
| S3 이벤트 → 결과 큐 | 인메모리 큐 | 메시지는 AWS와 같은 S3 이벤트 JSON. **소비·반영 코드는 운영과 같은 `ResultEventConsumer`/`ResultEventProcessor`** |

그래서 프론트는 업로드 → `PROCESSING` → 약 5초 뒤 `COMPLETED` → 결과 화면까지 로컬에서 붙어 볼 수 있다. `detail.json`은 자리표시자(`{"$comment": ...}`)라 스켈레톤 오버레이는 AI의 detail 예시가 생기면 맞춘다.

개발용 엔드포인트(`local` 프로필에서만, 계약 밖, `X-API-Key` 필요):

| 메서드·경로 | 동작 |
|---|---|
| `POST /api/v1/dev/analyses/{analysisId}/simulate?outcome=COMPLETED\|FAILED` | 예시 기반 result.json 또는 error.json을 즉시 생성 |
| `POST /api/v1/dev/analyses/{analysisId}/result` (본문 = result.json) | 임의 result.json 주입(버전·형식 오류 시나리오 확인용) |
| `POST /api/v1/dev/analyses/{analysisId}/error` (본문 = error.json) | 임의 error.json 주입 |
| `GET /api/v1/dev/sent-messages` | 최근 SQS 발행 메시지(최대 50개) |

### 4. curl로 흐름 확인

```bash
H='-H X-API-Key:local-dev-key -H Content-Type:application/json'
curl -s $H -d '{"fileName":"a.mp4","contentType":"video/mp4","contentLength":3}' localhost:8080/api/v1/videos/upload-url
# → uploadUrl로 PUT (크기는 contentLength와 같아야 409가 안 난다)
curl -s -X PUT -H 'Content-Type: video/mp4' --data-binary 'abc' '<uploadUrl>'
curl -s $H -d '{"cameraView":"FACE_ON","clubType":"IRON"}' localhost:8080/api/v1/videos/<videoId>/analyses
sleep 6; curl -s $H localhost:8080/api/v1/analyses/<analysisId>/result
```

## 운영 실행 (`prod`)

- jar: `./gradlew bootJar` → `build/libs/golf-api-0.4.0.jar`. systemd가 `/etc/golf/backend.env`를 읽어 `java -jar`로 실행(배포는 클라우드 영역).
- `prod`는 `APP_API_KEY`, `APP_ORIGIN_VERIFY_SECRET`, `APP_S3_BUCKET`, 두 큐 URL이 비어 있으면 **기동하지 않는다**.
- JVM: `JAVA_TOOL_OPTIONS=-Xms256m -Xmx384m -XX:+UseSerialGC -XX:MaxMetaspaceSize=128m`(architecture.md 7.1). Tomcat 최대 스레드 20, Hikari 풀 5.
- 헬스체크: `GET /actuator/health`(localhost에서만 허용, 상세 숨김).

## 환경변수

| 이름 | 기본값 | 설명 |
|---|---|---|
| `SPRING_PROFILES_ACTIVE` | — | `local` 또는 `prod` |
| `AWS_REGION` | — | SDK 기본 체인이 읽는다(prod). 자격 증명은 EC2 역할 |
| `SERVER_PORT` | `8080` | |
| `DB_URL` / `DB_USERNAME` / `DB_PASSWORD` | local: `jdbc:postgresql://localhost:5432/golf` / `golf` / `golf` | prod 필수 |
| `APP_API_KEY` | local: `local-dev-key` | `X-API-Key` 값. 항상 필수 |
| `APP_ORIGIN_VERIFY_SECRET` | 빈 값 | 비면 `X-Origin-Verify` 검사 끔. prod 필수 |
| `APP_S3_BUCKET` | local: `golf-media-local` | prod 필수 |
| `APP_S3_PRESIGN_PUT_TTL` | `PT15M` | 업로드 URL |
| `APP_S3_PRESIGN_VIDEO_GET_TTL` | `PT1H` | 내 영상 URL |
| `APP_S3_PRESIGN_RESULT_GET_TTL` | `PT10M` | `detail.json` URL |
| `APP_UPLOAD_MAX_BYTES` | `209715200` | |
| `APP_SQS_ANALYSIS_REQUEST_QUEUE_URL` | — | prod 필수 |
| `APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL` | — | prod 필수 |
| `APP_ANALYSIS_TIMEOUT` | `PT120M` | 스위퍼 기준(PROCESSING) |
| `APP_CORS_ALLOWED_ORIGINS` | local: `http://localhost:5173` | 쉼표 구분. `local` 프로필에서만 적용 |
| `JAVA_TOOL_OPTIONS` | — | 위 JVM 옵션 |
| `APP_LOCAL_STORAGE_DIR` | `./build/local-s3` | local 전용 |
| `APP_LOCAL_PUBLIC_BASE_URL` | `http://localhost:8080` | local 전용, 가짜 presigned URL 앞부분 |
| `APP_LOCAL_AUTO_RESULT` | `COMPLETED` | local 전용, `COMPLETED`/`FAILED`/`NONE` |
| `APP_LOCAL_AUTO_RESULT_DELAY` | `PT5S` | local 전용 |

`APP_LOCAL_*`는 architecture.md에 없는 로컬 전용 이름이다(운영에는 영향 없음).

## 테스트

```bash
cd backend
./gradlew build        # 컴파일 + 테스트 + bootJar
./gradlew test         # 테스트만
```

- DB 통합 테스트는 zonky embedded PostgreSQL 16을 내려받아 쓴다(Docker 불필요, 첫 실행 시 Maven Central에서 바이너리 다운로드).
- 테스트는 `../contracts`를 직접 읽는다(Gradle이 `contracts.dir` 시스템 프로퍼티로 넘김). 계약이 바뀌면 테스트가 바로 깨진다.

| 테스트 | 내용 |
|---|---|
| `AnalysisApiTest` | 모든 분석·업로드 엔드포인트. **응답을 `openapi.yaml`로 검증**(계약에 없는 304 제외), 발행된 SQS 메시지를 `analysis-request.schema.json`으로 검증, AI 예시 결과 반영 후 결과·목록 응답 확인, 400/404/409/422 코드 |
| `ResultIngestionTest` | S3 이벤트 샘플(`src/test/resources/sqs/`), TestEvent 무시, 우선순위 규칙(FAILED→COMPLETED, COMPLETED에 error 무시), 멱등, 0.3.x 수용, 버전·ID·detailRef 오류 → `RESULT_INVALID`, 삭제된 객체·다른 버킷·모르는 분석 건너뜀 |
| `MetricsApiTest` | 카탈로그 바이트 동일·ETag·304, 추이(오름차순, rulesLine·limit 필터, check 원문), 404/400 |
| `AuthFilterTest` | 403 `ORIGIN_NOT_VERIFIED` → 401 `UNAUTHORIZED` 순서, health loopback 제한 |
| `TimeoutSweeperTest` | 120분/10분 경계, 타임아웃 뒤 늦은 result.json → COMPLETED |
| `QueuePublishFailureTest` | 발행 실패 → `FAILED(QUEUE_PUBLISH_FAILED)` + 503, 재요청 시 새 분석 |
| `SchemaMigrationTest` | Flyway 적용, 부분 유니크 인덱스(NULLS NOT DISTINCT), CHECK 제약 |
| `AnalysisRequestMessageContractTest` | 메시지(baseline 유무) 스키마 검증, 스키마 예시·AI 예시 자기 검증 |
| 단위 | `ResultVersionsTest`, `S3KeysTest`, `ListSummaryMapperTest`, `ResultEventConsumerTest`(커밋 후 삭제), `MetricCatalogTest` |

## 계약 대응표

| 계약 | 구현 위치 |
|---|---|
| openapi `POST /videos/upload-url` | `video/VideoController`, `UploadUrlService` |
| openapi `POST /videos/{videoId}/analyses` | `analysis/web/AnalysisController`, `AnalysisRequestService` |
| openapi `GET /analyses`, `/analyses/{id}`, `/analyses/{id}/result` | `AnalysisController`, `AnalysisQueryService`, `ListSummaryMapper` |
| openapi `GET /metrics`, `/metrics/{metricId}/history` | `metrics/MetricsController`, `MetricCatalog`, `MetricHistoryService` |
| openapi 요청 검사(`X-Origin-Verify`→`X-API-Key`) | `common/security/ApiKeyFilter` |
| openapi Problem(`code`·`timestamp`·`errors`) | `common/error/*` |
| erd.md 테이블·인덱스·제약 | `db/migration/V1__init.sql`, 엔티티 `AnalysisJob`·`AnalysisResultEntity`·`SwingVideo`·`AppUser` |
| erd.md 결과 반영(메시지 처리 순서 1~7) | `analysis/ingest/ResultEventProcessor`, `ResultEventConsumer` |
| erd.md 우선순위·멱등·낙관적 락 | `AnalysisResultIngestionService`, `AnalysisJob.@Version`, `markPublished` 조건부 갱신 |
| erd.md 스위퍼 | `analysis/TimeoutSweeper`, `video/StaleUploadCleaner` |
| erd.md 설계 결정 4·8 쿼리 | `MetricHistoryService`, `AnalysisQueryService.list` |
| analysis-request.schema.json 0.3.1 | `AnalysisRequestMessageFactory` |
| s3-keys.md 키·presign 만료·이벤트 | `infra/storage/S3Keys`, `infra/aws/S3ObjectStorage` |
| architecture.md 7.1 환경변수 | `application*.yml`, `AppProperties`, `.env.example` |
| architecture.md 5.1 IAM | S3: PutObject 서명·HeadObject·GetObject(`uploads/*`, `results/*`), SQS: SendMessage·ReceiveMessage·DeleteMessage만 사용 |
