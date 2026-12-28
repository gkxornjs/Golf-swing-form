# 클라우드 → 다른 영역 요청 (1단계, 2차)

- 작성: 클라우드/배포 에이전트
- 날짜: 2026-12-21 (1차: 2026-12-01)
- 근거: [003 PM 결정](../../decisions/003-phase1-pm-decisions.md), [s3-keys.md 0.2.0](../../../contracts/storage/s3-keys.md), [architecture.md 0.2.0](../../../contracts/infra/architecture.md), [001 accepted](../../decisions/001-analysis-result-delivery.md), [free-tier-budget.md](../../../infra/docs/free-tier-budget.md)

**필수**는 계약이 맞물리지 않으면 4단계 배포가 깨지는 것, **권장**은 비용·운영 품질, **확인**은 답만 주면 되는 것이다.

---

## 1. PM에게 확인 요청

| # | 우선 | 내용 | 이유 |
|---|---|---|---|
| P1 | 필수 | **가입 방식 확인**: 콘솔에 리전 선택기가 없고 [AWS Settings](https://settings.aws.com)에 Project가 있으면 "새 가입 방식"이다. 이 경우 리전이 `ap-southeast-2`(시드니)로 고정된다. 서울을 쓰려면 유료 전환 + advanced features 활성화(되돌릴 수 없음, spend limit 사라짐)가 필요하다. 어느 쪽인지 알려 달라 | `aws_region` 값, 지연·문서 표기 ([architecture.md 0절](../../../contracts/infra/architecture.md#0-계정-유형과-리전)) |
| P2 | 필수 | 계정 생성일 `T`, 현재 플랜(무료/유료), 크레딧 잔액·만료일 | 크레딧 소진·계정 정지 일정 계산 ([free-tier-budget.md 0·4절](../../../infra/docs/free-tier-budget.md)) |
| P3 | 확인 | 운영 모드 계획: 개발 기간 B(야간 정지), 공개 기간 A(상시)로 가정했다. 포트폴리오를 `T+6개월` 이후에도 띄울지(→ 유료 전환 필요) | 무료 플랜은 6개월 후 정지 |
| P4 | 권장 | 크레딧 활동(EC2 시작, RDS 생성, Lambda 웹앱, Budgets 예산, DynamoDB 테이블)을 콘솔 안내대로 먼저 끝내기 | 최대 +$100. 가장 싼 운영 기간 연장 |

---

## 2. 백엔드에 요청

### 2.1 003 반영으로 생긴 계약 불일치 (OpenAPI·요청 메시지는 백엔드 소유)

| # | 우선 | 요청 | 근거 |
|---|---|---|---|
| B22 | **해결됨** | (analysis-request 0.2.0: `output{bucket, prefix}`, 실패는 `error.json`) 분석 요청 메시지 `output`을 `{ bucket, prefix }`로 바꿔 달라. `prefix` = `results/{analysisId}/` (끝 `/` 포함). 설명의 "같은 위치에 status=FAILED" 문구도 `error.json` 방식으로 | 003 D2, [s3-keys.md 2절](../../../contracts/storage/s3-keys.md#분석-요청-메시지와의-관계-outputprefix) |
| B23 | **해결됨** | (openapi 0.2.0: `contentLength` ≤ 209715200) OpenAPI의 업로드 최대 크기 100MB(잠정) → **209,715,200 bytes(200 MiB)** | 003 D3 |
| B24 | **해결됨** | (openapi 0.2.0: `source.{mp4|mov}`) OpenAPI의 기준 영상 키 예시 `references/.../video.mp4` → `references/{proGolferId}/{referenceSwingId}/source.{ext}` | 003 D5 |
| B25 | **해결됨** | (openapi 0.2.1: 영상 `APP_S3_PRESIGN_VIDEO_GET_TTL` 3600초, `detail.json` `APP_S3_PRESIGN_RESULT_GET_TTL` 600초. 0.2.0은 셋 다 3600초였음) presigned GET 만료를 용도별로: 영상(내 영상·기준 영상) **1시간**, `detail.json` **10분**. 현재 OpenAPI는 셋 다 10분이다. 영상은 `<video>`가 탐색할 때마다 새 Range 요청을 보내므로 10분이면 보는 도중 403이 난다 | 003 D5(S3 수치는 s3-keys.md 기준), [s3-keys.md 4절](../../../contracts/storage/s3-keys.md#presigned-url) |
| B26 | **해결됨** | (0.2.1에서 값은 **120분 `PT120M`**으로 통일 — 백엔드 근거(가시성 × maxReceiveCount = 90분 + 여유)가 더 보수적이고, `result.json` 우선 규칙으로 늦은 성공 결과도 살아남는다. 이름은 `APP_ANALYSIS_TIMEOUT`, architecture.md 6.4) 스위퍼 기본값 20분 → `PT90M`. 20분은 요청 큐 가시성 타임아웃(30분)보다 짧아, 재시도로 나중에 성공한 결과가 이미 `FAILED`인 분석에 도착해 버려진다. OpenAPI 설명의 "기본 20분"도 함께 | [architecture.md 6.4절](../../../contracts/infra/architecture.md#64-타임아웃-정합성-스위퍼-시간-근거), 001 |
| B27 | **해결됨** | (openapi 0.2.0·erd.md 0.2.0) OpenAPI 상태 설명의 `PROCESSING`(Lambda 처리 중) → "분석 요청 발행됨". `PENDING`에서 바로 끝날 수 있다는 문구는 발행 직후 `PROCESSING`이므로 정리 | 003 D5 |
| B28 | **해결됨** | (openapi 0.2.0 `AnalysisResult.videoAvailable`) 결과 조회 응답에 `videoAvailable` 추가. `HeadObject` 404면 `false`, 영상 URL은 null | 003 D5 |
| B29 | **해결됨** | (openapi 0.2.0 `servers`) OpenAPI `servers`의 AWS 호스트는 `https://{cloudfrontDomain}/api/v1`(예 `dxxxx.cloudfront.net`)이다. 커스텀 도메인 없음 | [architecture.md 2.1절](../../../contracts/infra/architecture.md#21-cloudfront-설정) |

### 2.2 결과 반영·운영

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| B6 | 필수 | 결과 큐 `golf-analysis-result-events`를 롱 폴링(WaitTimeSeconds=20)으로 소비. 본문은 AWS S3 이벤트 형식, `Records[].s3.object.key`(URL 디코딩 후)에서 `analysisId`와 파일 종류 파싱 | 001 accepted |
| B7 | 필수 | `result.json` → 읽어 저장 후 `COMPLETED`, `error.json` → 읽어 저장 후 `FAILED`. **DB 커밋 후에 메시지 삭제** | 결과 유실 방지 |
| B8 | **해결됨** | (0.2.1 통일 규칙, erd.md 설계 결정 2) `analysisId` 기준 멱등. **`result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시.** | [s3-keys.md 2절 5번](../../../contracts/storage/s3-keys.md#쓰기-순서와-멱등-중요) |
| B9 | 필수 | `Records`가 없는 메시지(`s3:TestEvent`)는 무시하고 삭제 | |
| B13 | **해결됨** | (openapi 0.2.1 `APP_ORIGIN_VERIFY_SECRET`) `X-Origin-Verify` ≠ `APP_ORIGIN_VERIFY_SECRET`이면 403. `/actuator/health`는 localhost만 예외. 비교는 `X-API-Key`처럼 상수 시간 | [architecture.md 2.1절](../../../contracts/infra/architecture.md#21-cloudfront-설정) |
| B14 | **해결됨** | (0.2.1: erd.md·openapi.yaml이 7.1의 `APP_` 이름 사용) 환경변수는 [architecture.md 7.1절](../../../contracts/infra/architecture.md#71-백엔드-ec2-spring-boot) 이름으로 받아 달라. 백엔드 요청대로 `APP_` 접두사를 채택했고, 추가분: `APP_ORIGIN_VERIFY_SECRET`, `APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL`, `APP_S3_PRESIGN_PUT_TTL`, `APP_S3_PRESIGN_VIDEO_GET_TTL`, `APP_S3_PRESIGN_RESULT_GET_TTL`, `APP_UPLOAD_MAX_BYTES` (기간은 ISO-8601) | 배포 스크립트가 이 이름으로 env 파일을 만든다 |
| B15 | 필수 | `/actuator/health`(health만) | 배포 후 확인·롤백 |
| B30 | 권장 | 개발 모드에서는 EC2·RDS가 밤마다 꺼진다. 앱이 켜질 때 RDS가 아직 시작 중이면 Hikari 연결 실패로 죽지 않고 재시도하도록(`initializationFailTimeout` 등) 해 달라. 결과 큐 이벤트는 4일 보관되므로 켜진 뒤 반영된다 | [free-tier-budget.md 5절](../../../infra/docs/free-tier-budget.md#5-비용을-줄이는-운영-방법) |
| B16 | **해결됨** | 단일 jar(`bootJar`), Java 21. t3.micro에서 `-Xmx384m`(백엔드 제안값 채택)으로 동작 | backend-requests.md B16 0.2.1 |
| B19 | 권장 | 사용자 영상 삭제 기능이 있으면 `uploads/...`와 `results/{analysisId}/` 아래 객체를 함께 삭제(권한 있음) | |
| B20 | 권장 | 로컬: LocalStack S3 → SQS 알림, 또는 테스트에서 결과 큐에 S3 이벤트 JSON 직접 투입. 샘플을 `backend/` 테스트 리소스로 | |

### 2.3 백엔드 요청에 대한 답

| 백엔드 요청 | 답 |
|---|---|
| S3 1 (키 규칙 확인) | 그대로 맞다. 결과는 `detail.json` + `result.json`(마지막) 또는 `error.json` |
| S3 2 (기준 영상 키, `status.json`) | `references/{proGolferId}/{referenceSwingId}/source.{ext}`. `status.json`은 두지 않는다(003 D5) |
| S3 3 (버킷 1개) | 맞다. 미디어 버킷 1개, 이름은 `APP_S3_BUCKET` |
| S3 4 (CORS) | 반영. `PUT`/`GET`/`HEAD`, 헤더 `Content-Type`·`Content-Length`·`Range`, `ETag` 등 노출 ([s3-keys.md 5절](../../../contracts/storage/s3-keys.md#5-cors-규칙-media-버킷)) |
| S3 5 (보관 기간) | 30일(003 D5). 만료 후 `videoAvailable: false`. 24시간 넘은 `AWAITING_UPLOAD` 행 삭제는 백엔드 판단대로, S3 객체는 수명주기에 맡긴다 |
| IAM 6 | 반영. `references/*` 읽기 추가, `s3:ListBucket`은 prefix 조건 **없이** 버킷 단위(조건을 붙이면 `HeadObject` 404 판정이 다시 403이 될 수 있음). 결과 큐 소비 권한 포함 |
| SQS 7 | 표준 큐. Lambda 타임아웃 300초, 가시성 1800초, `maxReceiveCount` 3 → 스위퍼 `PT120M`(0.2.1 통일, architecture.md 6.4) |
| 네트워크 8 (HTTPS) | CloudFront 한 배포에서 `/*` = 프론트, `/api/*` = EC2. 브라우저는 HTTPS 같은 출처 `/api/v1` |
| 9 (스왑·JVM) | 스왑 1GB, 제안 JVM 옵션 채택 |
| 10 (PostgreSQL 16) | 채택. RDS 표준 지원 2029-02-28까지 |
| 환경변수 표 | `APP_` 이름 채택. `APP_INTERNAL_CALLBACK_TOKEN`은 B안 미채택이라 등록하지 않는다 |

---

## 3. AI에 요청

| # | 우선 | 요청 | 근거 |
|---|---|---|---|
| A1 | 필수 | 성공: `{prefix}detail.json`(및 선택 부속 파일)을 먼저, `{prefix}result.json`을 **마지막에**. 부속 파일 이름은 `result`, `error`, `status`가 아닌 것 | 003 D2 |
| A2 | 필수 | 처리된 실패: `{prefix}error.json`만 쓰고 예외 없이 종료. 스키마는 `analysis-error.schema.json`(AI 소유) | 003 D2. 1차 AI 의견(실패도 `result.json`)은 PM 결정으로 `error.json` 방식이 됨 |
| A17 | 필수 | 결과 위치는 메시지 `output.prefix`에서 읽는다. `output.bucket` = `S3_MEDIA_BUCKET`, `prefix` = `results/{analysisId}/`(메시지 `analysisId`와 일치)인지 검사하고 아니면 처리하지 않음(AI 답: 코드는 `INVALID_REQUEST`, `output`이 틀리면 `error.json` 없이 예외 → DLQ) | [s3-keys.md 2절](../../../contracts/storage/s3-keys.md#분석-요청-메시지와의-관계-outputprefix) |
| A3 | 필수 | 일시 오류는 예외를 던져 SQS 재시도. 마지막 시도 판정은 `ApproximateReceiveCount ≥ MAX_RECEIVE_COUNT`(환경변수 **추가함**, 값 3) | AI 요청 1.4 반영 |
| A7 | 필수 | `HeadObject` 크기 > `MAX_VIDEO_BYTES`(209715200) → `error.json`. 길이 > `MAX_VIDEO_SECONDS`(**15**로 변경) → `VIDEO_TOO_LONG` | 003 D3 |
| A8 | 필수 | 기준 시퀀스 배치: `references/{proGolferId}/{referenceSwingId}/pose.json`, 프로 원본 영상은 같은 폴더 `source.{mp4|mov}`(나란히 보기에 쓰므로 가능하면 함께 올림) | 003 D5 |
| A9 | 필수 | 2단계 처리 시간·최대 메모리 실측 보고(3008MB 시작값, 2048MB 비교). 타임아웃을 바꾸면 가시성 타임아웃·스위퍼를 같이 바꿔야 하므로 값이 정해지면 알려 달라 | [architecture.md 6.4절](../../../contracts/infra/architecture.md#64-타임아웃-정합성-스위퍼-시간-근거) |
| A12 | 필수 | 임시 파일은 `/tmp`에만, 처리 후 삭제. `/tmp` 1024MB | |
| A13 | 권장 | ECR에 최근 2개를 보관하므로 이미지 압축 크기를 450MB 안팎으로 유지(현재 추정 350~450MB). 크게 늘면 알려 달라 | 003 D5 |
| A14 | 권장 | 로그는 단계별 1줄 JSON, 프레임별 로그 금지 | |

### 3.1 AI 요청에 대한 답

| AI 요청 | 답 |
|---|---|
| 1.1 Lambda 2048MB / 120초 / `/tmp` 512MB | 003 D5로 **시작값 3008MB / 300초 / 1024MB**. 2단계 실측 후 조정 |
| 1.1 베이스 이미지 python:3.12, x86_64 | 수용. 1차 요청의 "3.11 이상"과 충돌 없음 |
| 1.1 `MaximumConcurrency` = 2, VPC 밖 | 이미 반영 |
| 1.2 batch 1, 가시성 ≥ 720초, maxReceiveCount 3, DLQ 14일 | 반영(가시성 1800초) |
| 1.3 ECR 최근 1~2개 | 최근 2개 + 태그 없는 이미지 1일 후 삭제 |
| 1.4 환경변수 | `MAX_RECEIVE_COUNT` 추가, `MAX_VIDEO_SECONDS` 15. `CALLBACK_*`은 B안 미채택이라 등록하지 않음 |
| 1.5 권한 | 반영. 로그 보존 14일 |
| 1.6 사용량 | 3008MB 기준 분석당 약 264 GB-초, 월 90건이면 상시 무료의 6% |
| 0절 "15초 = 900프레임" 정정 | 반영(30fps 샘플링 최대 약 450프레임) |

---

## 4. 프론트에 공유 (오케스트레이터 경유)

| # | 내용 |
|---|---|
| F1 | 운영 API 기본 경로는 같은 출처 `/api/v1` (`VITE_API_BASE_URL`). 로컬 `http://localhost:8080/api/v1` |
| F2 | 업로드는 presigned `PUT`, `uploadHeaders`를 그대로. 파일 크기는 presign 요청 값과 같아야 한다. 최대 200 MiB, `video/mp4`·`video/quicktime` |
| F3 | 영상 길이 15초 초과는 서버가 업로드 후 `VIDEO_TOO_LONG`으로 실패시킨다. 업로드 전에 브라우저에서 길이를 확인해 안내해 달라(003 D3) |
| F4 | 영상 presigned URL은 1시간, `detail.json`은 10분. S3가 403을 주면 결과 API를 다시 호출 |
| F5 | S3 CORS 허용 출처: CloudFront 도메인, `http://localhost:5173` |
| F6 | SPA 라우팅은 기본 동작(`/*`)의 CloudFront Function이 확장자 없는 경로를 `/index.html`로 재작성한다(architecture.md 2.1). `/api/*` 에러는 상태 코드·`problem+json` 그대로 온다. 빌드 결과물은 `dist/` |
| F7 | 개발 모드에서는 API 서버가 꺼져 있을 수 있다(CloudFront가 502/504). "서버 꺼짐" 안내가 있으면 좋다 |

---

## 5. 반영하지 못한 요청과 이유

| 요청 | 출처 | 이유 |
|---|---|---|
| Lambda 2048MB / 120초 / `/tmp` 512MB | AI 1.1 | 003 D5가 시작값을 3008/300/1024로 정함. 실측 후 조정 |
| 업로드 ≤ 100MB, 길이 1.5~15초 | AI 2.3, 백엔드 10 | 003 D3가 200 MiB·15초로 정함. 최소 길이(1.5초)는 003에 없어 인프라 값으로 두지 않음(필요하면 AI가 `error.json`으로 처리) |
| 실패도 `result.json`에 `status: FAILED`, `error.json` 이벤트 제거 | AI 0절, 백엔드 AI-2 | 003 D2가 `error.json` 별도 파일로 정함 |
| `results/{analysisId}/status.json` 키 | 백엔드 S3-2, AI 2.6 | 003 D5 |
| 기준 영상 키 `video.mp4` | 백엔드 S3-2 | 003 D5가 `source.{ext}`로 통일 |
| 결과 큐 소비 권한을 "A-2 채택 시"로 한정 | 백엔드 IAM-6 | 이벤트 방식이 채택돼 처음부터 부여 |
| `APP_INTERNAL_CALLBACK_TOKEN`, `CALLBACK_URL`, `CALLBACK_TOKEN_PARAM` | 백엔드 환경변수, AI 1.4 | 001에서 B안 미채택 |
| `uploads/` 90일 보관 예시 | 백엔드 S3-5 | 003 D5가 30일 전제. 변수 `upload_retention_days`로 바꿀 수 있음 |
| `APP_ANALYSIS_TIMEOUT` 기본 20분 | 백엔드 SQS-7, 의견서 | **해결됨**: 백엔드가 0.2.0에서 120분으로 고쳤고, 0.2.1에서 `PT120M`으로 통일(B26) |
| 예약 동시성 2 | (1차 클라우드 안) | 신규 계정 동시성 한도(10)에서는 설정 불가할 수 있어 ESM 최대 동시성으로 대체(AI 1.1과 같음) |
| arm64 | AI 1.1 | AI 검증 후 재검토 |
| Terraform 코드, 배포 가이드(`infra/README.md`), 시작/정지 스크립트 | (클라우드 자체 작업) | 1단계 범위 밖. 계약 approved 후 4단계에서 작성 |

---

## 6. 1차 요청 중 해결·변경된 항목

| 1차 # | 상태 |
|---|---|
| B1 (요청 메시지 필드) | 백엔드 반영됨. `output` 형식만 B22로 변경 |
| B2 (presign 크기·형식 서명) | 백엔드 반영됨(필드명 0.2.0에서 `contentLength`로 변경). 상한 B23도 해결 |
| B3, B4, B5 | 백엔드 반영됨 |
| B10 (스위퍼 120분) | **해결됨** — 최종 120분(`PT120M`, 0.2.1) → B26 |
| B11 (상태 의미) | 003 D5로 확정 → B27 해결됨 |
| B12 (`/api/` 아래) | 반영됨(`/api/v1`) |
| B17 (운영 CORS 끔) | `APP_CORS_ALLOWED_ORIGINS`를 운영에서 비움 |
| B18 (`videoAvailable`) | 003 D5로 확정 → B28 해결됨 |
| B21 (인증 헤더) | `X-API-Key`로 결정. CloudFront 전달 확인됨(정책상), 4단계 실측 |
| A4, A5, A6, A10, A11, A15, A16 | 유지(AI 문서에 반영됨) |

---

## 7. 0.2.1 정합성 조정 (오케스트레이터, 2026-12-21)

| 항목 | 결과 |
|---|---|
| "백엔드 미반영" 항목 | 실제 파일 확인 결과 B22(`output{bucket,prefix}`)·B23(200MiB)·B24(`source.{ext}`)·B27(`PROCESSING` 의미)·B28(`videoAvailable`)·B29는 백엔드 0.2.0에 이미 반영됨. B25(GET 만료 분리)는 0.2.0에서 셋 다 3600초였어서 openapi 0.2.1에서 `detail.json` 600초로 고침 |
| 스위퍼(B26) | 값 **120분**, 이름 `APP_ANALYSIS_TIMEOUT`, 형식 ISO-8601(`PT120M`)로 architecture.md·erd.md·openapi.yaml 통일 |
| 결과 우선순위(B8) | `result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시 |
| SPA 라우팅(F6, 백엔드 C3) | 배포 단위 사용자 지정 오류 응답 제거 → 기본 동작 전용 CloudFront Function `golf-spa-rewrite` |

---

## 8. 결정 004 전환 처리 내역 (오케스트레이터 대리, 2026-12-24)

클라우드 계약을 **0.3.0**으로 올렸다: [`s3-keys.md`](../../../contracts/storage/s3-keys.md) 0.3.0, [`architecture.md`](../../../contracts/infra/architecture.md) 0.3.0. 근거 [004](../../decisions/004-rule-based-diagnosis.md).

| 요청 | 출처 | 처리 | 반영 위치 |
|---|---|---|---|
| Lambda `s3:GetObject` on `{media}/results/*/pose.json` | 백엔드 004-C1, AI CL-004-1 | **반영**. 새 Sid `ReadBaselinePose`(그 밖의 `results/*` 읽기는 주지 않음). "Lambda는 `results/*`를 쓸 수만 있다" 문구를 "`results/` 아래 읽기는 `pose.json`만"으로 갱신 | architecture.md 4·5.2 |
| `results/{analysisId}/pose.json` 정식 키(성공 시 항상, 이벤트 없음, 보관) | 백엔드 004-C2, AI CL-004-2 | **반영**. 성공 쓰기 순서 `pose.json` → `detail.json` → `result.json`, 실패는 `error.json`만. 부속 파일 예약 이름에 `pose`·`detail` 추가 | s3-keys.md 2절 |
| EC2 `GetObject on results/*` + `ListBucket` 유지(baseline `HeadObject`) | 백엔드 004-C3 | **유지 확인**. `HeadObject`는 별도 Action 없이 `s3:GetObject`로 허용되므로 `ResultsRead`로 충분, 없는 키는 조건 없는 `MediaList` 덕분에 404 → `422 BASELINE_POSE_UNAVAILABLE` | architecture.md 5.1, s3-keys.md 4절 |
| `references/` 권한·presign 제거 또는 보류 표시 | 백엔드 004-C4, AI CL-004-3 | **반영(보류 표시 + 1차 IAM에서 제거)**: EC2 `ReferencesRead`, Lambda `ReadInputs`의 `references/*`, 브라우저 `references/*/source.*` presigned GET("프로 영상 재생" 행), PM 업로드. 재도입용 목록은 architecture.md 5.7 | architecture.md 4·5.1·5.2·5.5·5.7, s3-keys.md 2·3·4·6절 |
| 메시지 검사 `reference.bucket` → `baseline.bucket` | AI CL-004-4 | **반영** | architecture.md 5.2 |
| 처리 시간·저장량 영향 | AI CL-004-5 | 확인. 분석당 `pose.json` 50~250KB 추가, 비용 영향 없음 | s3-keys.md 6절 |
| 결과 큐 이벤트 suffix | (점검) | **유지**: `result.json`·`error.json`만. `pose.json`·`detail.json`은 이벤트 대상 아님을 명시 | s3-keys.md 7절 |

- 남은 것: `infra/docs/free-tier-budget.md` 6절 백업 목록의 `references/`는 보류 상태라 1차에는 빈 prefix다(문서는 그대로 둠, 클라우드 에이전트가 다음 작업 때 정리).
- 클라우드 에이전트 확인 요청: 4단계 실측 항목에 "Lambda가 없는 `results/{id}/pose.json`을 GET하면 403이 아니라 404(`NoSuchKey`)를 받는지"를 추가해 달라(`MediaList` 조건 없음 전제).
