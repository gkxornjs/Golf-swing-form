# 클라우드 → 다른 영역 요청 (1단계)

- 작성: 클라우드/배포 에이전트
- 날짜: 2026-12-01
- 근거 문서: [contracts/storage/s3-keys.md](../../../contracts/storage/s3-keys.md), [contracts/infra/architecture.md](../../../contracts/infra/architecture.md), [001](../../decisions/001-analysis-result-delivery.md), [002](../../decisions/002-infra-choices.md)
- 001·002가 `proposed` 상태이므로, PM이 다른 안을 고르면 해당 항목은 다시 정리한다.

각 항목에 우선순위를 붙였다. **필수**는 계약이 맞물리지 않으면 4단계 배포가 깨지는 것, **권장**은 비용·운영 품질에 영향을 주는 것이다.

---

## 백엔드에 요청

### 계약 관련

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| B1 | 필수 | SQS 분석 요청 메시지(`contracts/messages/analysis-request.schema.json`)에 `analysisId`, `video{bucket,key}`, `reference{bucket,key}`를 넣고, `schemaVersion` 필드를 추가해 달라. `bucket`은 항상 `S3_MEDIA_BUCKET` 값이다 | Lambda가 버킷 일치를 검사한다. 스키마 버전이 있어야 메시지 형식을 바꿀 때 Lambda가 구분한다 |
| B2 | 필수 | presigned PUT 발급 API는 요청 본문에 `contentType`, `contentLength`를 받고, `contentType ∈ {video/mp4, video/quicktime}`, `contentLength ≤ 209715200`을 검사한 뒤 **두 값을 서명에 포함**해 달라. 확장자는 `contentType`으로 정한다(`mp4`/`mov`). 만료 900초 | presigned PUT은 크기를 스스로 제한하지 못한다. 서명에 크기를 넣어야 S3가 다른 크기를 거부한다 (s3-keys.md 4절) |
| B3 | 필수 | 업로드 완료 API에서 `HeadObject`로 객체 존재와 크기를 확인한 뒤에만 분석 요청을 발행해 달라 | 업로드 실패·중단 상태에서 Lambda가 헛돌지 않게 |
| B4 | 필수 | S3 키는 s3-keys.md 2절 형식 그대로, UUID는 **소문자**로 만들어 달라 | IAM·이벤트 필터가 prefix 기준이다 |
| B5 | 필수 | DB는 **PostgreSQL** 기준으로 ERD·마이그레이션을 작성해 달라 (002 권장안). 마이그레이션 도구는 Flyway 권장 | RDS 엔진 결정 |

### 결과 반영 (001 권장안 A-1)

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| B6 | 필수 | `golf-analysis-result-events` 큐를 **롱 폴링(WaitTimeSeconds=20, MaxNumberOfMessages=1~10)** 으로 소비하는 컴포넌트를 만들어 달라. 메시지 본문은 AWS S3 이벤트 형식이며, `Records[].s3.object.key`(URL 디코딩 후)에서 `analysisId`와 파일 종류를 파싱한다 | 결과 반영 경로 |
| B7 | 필수 | `result.json`이면 S3에서 읽어 저장 후 COMPLETED, `error.json`이면 읽어 저장 후 FAILED. **DB 커밋 후에 메시지를 삭제**해 달라 | 커밋 전에 삭제하면 장애 시 결과 유실 |
| B8 | 필수 | 반영은 `analysisId` 기준 **멱등**이어야 한다(같은 이벤트 2번, 재시도로 같은 키 덮어쓰기). 이미 COMPLETED인 분석에 다시 `result.json` 이벤트가 오면 덮어쓰거나 무시 중 하나로 정해 달라 | S3 이벤트·SQS 모두 최소 1회 전달 |
| B9 | 필수 | `Records`가 없는 메시지(`s3:TestEvent`)는 무시하고 삭제해 달라 | 알림 설정 시 S3가 테스트 메시지를 1회 보낸다 |
| B10 | 필수 | **타임아웃 스위퍼**: PROCESSING 상태로 `ANALYSIS_TIMEOUT_MINUTES`(기본 120)를 넘은 분석을 FAILED(사유: timeout)로 바꾸는 스케줄 작업 | Lambda 크래시·타임아웃으로 DLQ로 간 요청은 결과 파일이 생기지 않는다 |
| B11 | 필수 | 상태 의미를 `PENDING`(레코드 생성, 업로드 전·중) / `PROCESSING`(분석 요청 발행 완료) / `COMPLETED` / `FAILED`로 정의해 달라. Lambda가 DB를 모르므로 "실제 처리 시작"은 알 수 없다 | 001 남는 위험 |

### 운영·배포 관련

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| B12 | 필수 | 모든 API 경로를 **`/api/` 아래**에 둬 달라 | CloudFront가 `/api/*`만 EC2로 보낸다 |
| B13 | 필수 | 요청 헤더 `X-Origin-Verify`가 `ORIGIN_VERIFY_SECRET`과 다르면 403을 주는 필터. `/actuator/health`는 localhost 요청이면 예외 | EC2가 CloudFront 외 경로로 호출되는 것을 막는다 |
| B14 | 필수 | 설정값은 architecture.md 7.1절의 **환경변수 이름**으로 받아 달라(`application-prod.yml`에서 `${DB_URL}` 등 참조). AWS 자격 증명은 코드·설정에 두지 말고 SDK 기본 체인(인스턴스 역할)을 써 달라 | 배포 스크립트가 이 이름으로 env 파일을 만든다 |
| B15 | 필수 | Spring Boot Actuator `/actuator/health`를 열어 달라(health만) | 배포 후 확인, 실패 시 자동 롤백 |
| B16 | 권장 | 실행 가능한 단일 jar(`bootJar`), Java 21 기준. t3.micro(1GB)에서 `-Xmx512m`으로 정상 동작하도록, 무거운 라이브러리 추가 시 알려 달라 | 메모리 한도 |
| B17 | 권장 | 운영 프로필에서는 CORS를 끄고(같은 출처), 로컬 프로필에서만 `APP_CORS_ALLOWED_ORIGINS`를 적용해 달라 | |
| B18 | 권장 | 원본 영상은 **30일 후 자동 삭제**된다. 결과 조회 시 영상 presigned GET을 발급하기 전에 `HeadObject`로 확인하고, 없으면 `videoAvailable: false` 같은 필드로 알려 달라 (OpenAPI에 반영) | S3 수명주기 |
| B19 | 권장 | 사용자 영상 삭제 기능이 있다면 `uploads/...`와 `results/{analysisId}/` 아래 객체를 함께 지워 달라(권한 부여됨) | 저장 용량 |
| B20 | 권장 | 로컬 개발: LocalStack으로 S3 → SQS 알림을 쓰거나, 테스트에서 결과 큐에 S3 이벤트 형식 JSON을 직접 넣어 검증해 달라. 샘플 메시지를 `backend/` 테스트 리소스로 두면 좋겠다 | 3단계 로컬 연동 |
| B21 | 확인 | 인증을 `Authorization` 헤더로 할 계획인지 알려 달라. CloudFront 전달 설정을 4단계에서 검증해야 한다 (002 3절) | |

---

## AI에 요청

### 계약 관련

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| A1 | 필수 | 분석 결과는 `results/{analysisId}/result.json`에 쓰고, 상세 파일이 있으면 **먼저 모두 쓴 뒤 `result.json`을 마지막에** 써 달라. 상세 파일 이름은 `result`, `error` 외의 이름으로 | `result.json` 생성이 완료 이벤트다 |
| A2 | 필수 | **처리된 실패**(포즈 검출 실패, 영상 길이·형식 오류, 기준 시퀀스 없음 등)는 `results/{analysisId}/error.json`을 쓰고 **예외 없이 정상 종료**해 달라. `error.json` 형식(`analysisId`, `errorCode`, `message`, `schemaVersion` 등)을 `contracts/messages/analysis-result.schema.json`에 함께 정의해 달라 | 재시도해도 같은 결과인 실패를 반복하지 않게. 백엔드가 FAILED 사유를 표시 |
| A3 | 필수 | **처리되지 않은 실패**(일시적 S3 오류 등)는 예외를 던져 달라. SQS가 최대 3회 재전달 후 DLQ로 보낸다 | |
| A4 | 필수 | 같은 `analysisId`로 다시 실행되면 같은 키를 덮어쓰는 **멱등** 동작이어야 한다 | 최소 1회 전달 |
| A5 | 필수 | S3에 쓸 때 `ContentType: application/json`을 지정해 달라 | |
| A6 | 필수 | 메시지의 `video.bucket`, `reference.bucket`이 환경변수 `S3_MEDIA_BUCKET`과 다르면 `error.json`(코드 예: `INVALID_BUCKET`)으로 처리해 달라. `video.key`는 `uploads/`, `reference.key`는 `references/`로 시작하는지도 확인 | IAM으로도 막히지만 원인을 명확히 |
| A7 | 필수 | 영상 다운로드 전 `HeadObject`로 크기를 확인하고 `MAX_VIDEO_BYTES` 초과 시 `error.json`. 디코딩 후 길이가 `MAX_VIDEO_SECONDS` 초과면 `error.json` | 이중 방어, 비용 보호 |
| A8 | 필수 | 프로 기준 시퀀스 배치는 `references/{proGolferId}/{referenceSwingId}/pose.json`에 써 달라. 원본 영상을 보관하려면 같은 폴더의 `source.{mp4|mov}`. 배치는 PM 로컬 자격 증명으로 실행되므로, 버킷 이름·프로필을 CLI 인자 또는 환경변수로 받게 해 달라 | s3-keys.md 2절 |

### Lambda 이미지·성능

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| A9 | 필수 | **처리 시간과 최대 메모리 측정값**을 보고해 달라: 15초 영상 기준 1080p 30fps / 1080p 60fps / 4K 60fps(가능하면), 메모리 2048MB·3008MB 각각. 현재 잠정값은 메모리 3008MB, 타임아웃 300초다 | 타임아웃·메모리·가시성 타임아웃(타임아웃 × 6) 확정 |
| A10 | 필수 | 이미지는 AWS Lambda Python 베이스 이미지(`public.ecr.aws/lambda/python:3.11` 이상), **x86_64** 기준. arm64로 바꾸고 싶으면 MediaPipe 동작을 검증한 뒤 알려 달라 | 아키텍처는 함수 설정과 같아야 한다 |
| A11 | 필수 | MediaPipe 모델 파일 등은 **이미지 안에 포함**하고 실행 중 인터넷에서 내려받지 않게 해 달라 | 콜드 스타트 단축, 외부 의존 제거 |
| A12 | 필수 | 임시 파일은 `/tmp`에만 쓰고, 처리 후 지워 달라(웜 컨테이너에서 누적 방지). `/tmp`는 1024MB로 설정한다 | Lambda 파일 시스템은 `/tmp` 외 읽기 전용 |
| A13 | 권장 | 이미지 크기를 가능한 한 줄여 달라(목표 1.5GB 이하): `opencv-python-headless` 사용, 빌드 도구 제외, 멀티 스테이지 빌드 | ECR 저장 요금, 콜드 스타트 |
| A14 | 권장 | 로그는 **단계별 1줄 JSON**(`analysisId`, 단계, 소요 시간)으로, 프레임별 로그·좌표 배열 로그는 남기지 말아 달라 | CloudWatch 무료 수집 5GB 보호 |
| A15 | 권장 | 핸들러는 이벤트의 `Records[0].body`(배치 크기 1)를 파싱한다. 배치 크기는 1로 고정한다 | 이벤트 소스 매핑 설정 |
| A16 | 권장 | 환경변수는 architecture.md 7.2절 이름(`S3_MEDIA_BUCKET`, `MAX_VIDEO_BYTES`, `MAX_VIDEO_SECONDS`, `LOG_LEVEL`)을 써 달라. 더 필요하면 이름·의미를 요청으로 남겨 달라 | |

---

## 프론트에 공유 (참고)

| # | 내용 |
|---|---|
| F1 | 운영에서 API 기본 경로는 같은 출처 `/api` (`VITE_API_BASE_URL`). 로컬은 `http://localhost:8080/api` |
| F2 | S3 업로드는 presigned URL에 `PUT`, 헤더 `Content-Type`을 presign 요청 때 보낸 값과 **똑같이** 보내야 한다. 파일 크기도 presign 요청 때 보낸 값과 같아야 한다 |
| F3 | S3 CORS 허용 출처는 CloudFront 도메인과 `http://localhost:5173`. 다른 포트를 쓰면 알려 달라 |
| F4 | SPA 라우팅은 CloudFront가 403/404를 `/index.html`로 돌려주는 방식이다. 빌드 결과물은 `dist/` 기준으로 가정한다 |
