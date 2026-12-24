```
status: draft
owner: cloud
version: 0.3.0
```

# S3 버킷·키 규칙

원본 영상, 분석 결과(포즈 시퀀스 포함)를 어디에 어떤 이름으로 두는지 정한다. 백엔드(presigned URL 발급, baseline 존재 확인), AI(Lambda 읽기·쓰기), 클라우드(버킷 정책·이벤트·수명주기)가 모두 이 문서를 기준으로 한다.

- 분석 방식: [004](../../docs/decisions/004-rule-based-diagnosis.md) **accepted** — 규칙 기반 진단 + 선택적 "이전 내 스윙과 비교"(baseline = 이전 분석의 `results/{analysisId}/pose.json`). **프로 기준 시퀀스·영상(`references/`)은 보류(004)** 이며 1차 IAM·presign에서 뺐다(재도입 대비로 키 형식만 남김).

- 리전: Terraform 변수 `aws_region` (기본 `ap-northeast-2` 서울). 계정 종류에 따라 바뀔 수 있다 → [architecture.md 0절](../infra/architecture.md#0-계정-유형과-리전)
- 결과 반영 방식: [001](../../docs/decisions/001-analysis-result-delivery.md) **accepted** — S3 저장 + S3 이벤트 → SQS 결과 큐 ([003 D1](../../docs/decisions/003-phase1-pm-decisions.md))
- presigned URL 만료, 업로드 상한 등 S3 관련 수치는 **이 문서가 기준**이고 백엔드 OpenAPI가 따른다 ([003 D5](../../docs/decisions/003-phase1-pm-decisions.md))

---

## 1. 버킷 구성

### 결정: 데이터용 버킷 1개(prefix 분리) + 용도가 다른 버킷 2개

| 버킷 (Terraform 변수) | 이름 규칙 | 용도 | 공개 여부 |
|---|---|---|---|
| `media` | `golf-media-{accountId}` | 원본 영상, 분석 결과(포즈 시퀀스 포함). `references/`는 보류(004) | 비공개 (presigned URL로만 접근) |
| `web` | `golf-web-{accountId}` | React 빌드 산출물 | 비공개 (CloudFront OAC로만 읽힘) |
| `artifacts` | `golf-artifacts-{accountId}` | 배포용 백엔드 jar | 비공개 (CI 쓰기, EC2 읽기) |

`{accountId}`는 12자리 AWS 계정 ID다. S3 버킷 이름은 전 세계에서 유일해야 하므로 계정 ID를 붙인다. 애플리케이션은 버킷 이름을 하드코딩하지 않고 환경변수로 받는다(백엔드 `APP_S3_BUCKET`, Lambda `S3_MEDIA_BUCKET`, 값은 같다). DB에는 키만 저장한다.

### 이유
- **분석 데이터(영상·결과·포즈 시퀀스)는 한 버킷에 prefix로 나눈다.** 접근 주체가 같고(백엔드·Lambda), IAM 정책의 `Resource`를 `arn:aws:s3:::golf-media-.../uploads/*`처럼 prefix 단위로 제한하면 버킷을 나눈 것과 같은 권한 분리가 된다. CORS·암호화·퍼블릭 차단·이벤트 설정도 한 곳에서 관리한다.
- **웹 정적 파일과 배포 산출물은 따로 둔다.** 접근 주체와 수명주기가 완전히 다르다. 한 버킷에 섞으면 실수로 영상 prefix까지 CloudFront에 노출될 위험이 생긴다.
- 버킷 자체에는 요금이 없으므로 3개로 나눠도 비용 차이가 없다.

---

## 2. `media` 버킷 키 규칙

### 공통 규칙
- 모든 ID는 UUID v4 **소문자 하이픈 포함** 형식(`3f2b1c9e-...`)으로 쓴다. 대문자 금지(S3 키는 대소문자를 구분한다).
- 키는 `/`로 시작하지 않는다. 확장자는 소문자만 쓴다.
- 사용자 입력(파일명 등)을 키에 넣지 않는다. 원래 파일명이 필요하면 DB에 저장한다.

### 키 목록

| prefix | 키 형식 | 쓰는 쪽 | 내용 | Content-Type |
|---|---|---|---|---|
| `uploads/` | `uploads/{userId}/{videoId}.{ext}` | 브라우저(presigned PUT) | 사용자 원본 스윙 영상. `{ext}` ∈ `mp4`, `mov`. **30일 후 자동 삭제** | `video/mp4`, `video/quicktime` |
| `results/` | `results/{analysisId}/pose.json` | Lambda | **성공 시 항상** 쓰는 사용자 포즈 시퀀스(포맷: AI 소유 `contracts/pose/pose-sequence.md`). 성공 쓰기 순서의 **첫 번째**. 이후 다른 분석의 **baseline**(이전 내 스윙 비교, 004 D4)으로 Lambda가 읽고, 백엔드는 분석 요청 시 `HeadObject`로 존재만 확인한다. **이벤트 대상 아님**. 보관(수명주기 삭제 없음) | `application/json` |
| `results/` | `results/{analysisId}/detail.json` | Lambda | 프레임별 상세 결과 (포맷: AI 소유 `analysis-result.schema.json`의 `analysisDetail`). 성공 쓰기 순서의 두 번째. **이벤트 대상 아님** | `application/json` |
| `results/` | `results/{analysisId}/result.json` | Lambda | 성공 결과 요약. **반드시 마지막에 쓴다(pose → detail → result). 이 파일 생성이 완료 이벤트다** | `application/json` |
| `results/` | `results/{analysisId}/error.json` | Lambda | 처리된 실패 (포맷: AI 소유 `analysis-error.schema.json`). **이 파일 생성이 실패 이벤트다** | `application/json` |
| `results/` | `results/{analysisId}/{name}.json` | Lambda | (선택) 그 밖의 결과 부속 파일. `{name}`은 `result`, `error`, `status`, `pose`, `detail`이 아닌 이름. 이벤트 없음. 현재 없음 | `application/json` |
| ~~`references/`~~ | `references/{proGolferId}/{referenceSwingId}/pose.json`, `.../source.{ext}` | (보류) | **보류(004 D3)**: 프로 기준 포즈 시퀀스·원본 영상. 1차에서는 아무도 쓰거나 읽지 않고, IAM 권한·presign·업로드 배치도 두지 않는다. 재도입 시 이 행과 3·4절, architecture.md 5절을 함께 되살린다 | — |

- 위 표에 없는 prefix·파일을 새로 쓰려면 이 문서를 먼저 바꾼다.
- **`status.json`은 쓰지 않는다** ([003 D5](../../docs/decisions/003-phase1-pm-decisions.md)). `PROCESSING`은 "백엔드가 분석 요청을 발행함"을 뜻하며, Lambda의 처리 시작 알림 파일은 없다.

### 분석 요청 메시지와의 관계 (`output.prefix`)
- 분석 요청 메시지(백엔드 소유 `analysis-request.schema.json`)는 결과 위치를 `output: { bucket, prefix }`로 준다 ([003 D2](../../docs/decisions/003-phase1-pm-decisions.md)).
  - `bucket` = `S3_MEDIA_BUCKET`과 같은 값
  - `prefix` = `results/{analysisId}/` (끝에 `/` 포함)
- Lambda는 `{prefix}pose.json`, `{prefix}detail.json`, `{prefix}result.json`, `{prefix}error.json`에 쓴다. 파일 이름(`pose.json`, `detail.json`, `result.json`, `error.json`)은 이 문서가 고정한다.
- 요청에 `baseline{analysisId, bucket, key}`가 있으면 Lambda는 `key` = `results/{baseline.analysisId}/pose.json`을 **읽기만** 한다(`bucket` = `S3_MEDIA_BUCKET`).
- Lambda는 `prefix`가 정확히 `results/{메시지의 analysisId}/`인지 확인하고, 아니면 처리하지 않는다(IAM으로도 `results/*` 밖에는 못 쓰지만, 다른 분석 폴더를 덮어쓰는 실수를 막는다).

### 쓰기 순서와 멱등 (중요)
1. **성공**: **`pose.json` → `detail.json` → `result.json`** 순서로 쓴다(`result.json`은 항상 마지막). 이벤트를 받은 백엔드가 상세 파일을 읽을 때 아직 없는 상황을 막고, `COMPLETED`로 반영된 분석에는 `pose.json`이 반드시 있다(백엔드 baseline 검증의 전제).
2. **처리된 실패**(포즈 검출 실패, `VIDEO_TOO_LONG` 등): `error.json`만 쓴다. `result.json`·`detail.json`·`pose.json`은 쓰지 않는다. (baseline 문제는 실패가 아니다: 비교만 건너뛰고 `result.json` 경고 `BASELINE_*`)
3. **처리 못 한 실패**(크래시, 메모리 초과): 아무것도 쓰지 않는다. SQS 재시도 후 DLQ로 가고, 백엔드 타임아웃 스위퍼(`APP_ANALYSIS_TIMEOUT` = `PT120M`)가 `FAILED`로 바꾼다 ([architecture.md 6.4절](../infra/architecture.md#64-타임아웃-정합성-스위퍼-시간-근거)).
4. 같은 `analysisId`로 다시 실행되면 같은 키를 덮어쓴다. 덮어쓰기도 `ObjectCreated` 이벤트를 다시 만들므로 백엔드 반영은 멱등이어야 한다.
5. (우선순위 규칙) 일시 오류의 마지막 시도와 SQS 중복 전달이 겹치면 드물게 같은 폴더에 `result.json`과 `error.json`이 함께 생기고, 이벤트 도착 순서도 보장되지 않는다. 규칙: **`result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시.** (백엔드 구현: [erd.md 설계 결정 2](../db/erd.md))

---

## 3. 접근 주체별 읽기/쓰기 표

| prefix | 쓰기 | 읽기 | 삭제 |
|---|---|---|---|
| `uploads/` | 브라우저 (백엔드가 발급한 presigned PUT) | Lambda, 백엔드(`HeadObject`), 브라우저(presigned GET, 영상 재생) | 수명주기 규칙(30일), 백엔드(사용자 삭제 기능) |
| `results/` | Lambda | 백엔드(`result.json`, `error.json` 읽기, `detail.json` presigned GET 발급, baseline `pose.json` `HeadObject`), Lambda(**`results/*/pose.json`만**, baseline 읽기), 브라우저(presigned GET `detail.json`) | 백엔드(사용자 삭제 기능) |
| ~~`references/`~~ | — (보류 004) | — (1차 IAM에 권한 없음) | — |

- 브라우저는 AWS 자격 증명을 갖지 않는다. 오직 백엔드가 발급한 presigned URL로만 S3에 접근한다.
- presigned URL은 **발급한 주체(EC2 역할)의 권한으로 실행**된다. 그래서 EC2 역할에 대상 키의 `s3:PutObject`/`s3:GetObject`가 있어야 한다.
- 실제 IAM 정책은 [architecture.md 5절](../infra/architecture.md#5-iam-권한-최소-권한).

---

## 4. 업로드 제한과 presigned URL 규칙

### 업로드 영상 제한 ([003 D3](../../docs/decisions/003-phase1-pm-decisions.md))

| 항목 | 값 | 누가 검사 |
|---|---|---|
| 최대 크기 | **209,715,200 bytes (200 MiB)** | 백엔드(presign 발급 시 요청 크기 검사 + `Content-Length` 서명), Lambda(`HeadObject` 재확인) |
| 허용 형식 | `video/mp4`, `video/quicktime` | 백엔드(presign 발급 시), S3(서명된 `Content-Type`과 다르면 거부) |
| 최대 길이 | **15초** | 업로드 시점에는 검사하지 않음. 프론트가 업로드 전 브라우저에서 미리 안내, **Lambda가 메타데이터로 검사**해 초과 시 `error.json`(`VIDEO_TOO_LONG`) |

### presigned URL

| 용도 | 메서드 | 대상 키 | 만료 | 이유 |
|---|---|---|---|---|
| 영상 업로드 | PUT | `uploads/{userId}/{videoId}.{ext}` | **900초 (15분)** | 200 MiB를 5 Mbps로 올리면 약 5분 40초. 만료는 요청 시작 시점에 검사하므로 진행 중 업로드는 끊기지 않는다 |
| 내 영상 재생 | GET | `uploads/{userId}/{videoId}.{ext}` | **3600초 (1시간)** | `<video>`는 탐색할 때마다 새 Range 요청을 보낸다. 만료가 짧으면 결과 화면을 보는 도중 재생·탐색이 403으로 끊긴다 |
| ~~프로 영상 재생~~ | — | **보류(004)**: `references/.../source.{ext}`. 1차에서 발급하지 않는다 | — | |
| 상세 결과 JSON | GET | `results/{analysisId}/detail.json` | **600초 (10분)** | 한 번 `fetch`하고 끝난다. 만료되면 결과 API를 다시 호출 |

- PUT 서명에는 `Content-Type`과 `Content-Length`를 포함한다.
- GET URL을 발급하기 전에 백엔드는 `HeadObject`로 객체가 있는지 확인한다. `uploads/`는 30일 후 지워지므로 없으면 URL 대신 `videoAvailable: false`로 알린다 ([003 D5](../../docs/decisions/003-phase1-pm-decisions.md)).
- baseline 존재 확인: 백엔드는 분석 요청 시 `results/{baselineAnalysisId}/pose.json`에 `HeadObject`를 보낸다. `HeadObject`는 `s3:GetObject` 권한으로 실행되므로 별도 Action이 필요 없고, 없는 객체가 403이 아니라 404로 오려면 `s3:ListBucket`이 필요하다(architecture.md 5.1 `ResultsRead`·`MediaList`).

### 크기 제한을 강제하는 방법
presigned **PUT**은 그 자체로 최대 크기를 강제하지 못한다(presigned POST의 `content-length-range` 같은 조건이 없다). 또 AWS SDK for Java v2에는 presigned POST 생성 기능이 없다. 그래서 다음처럼 한다.

1. 프론트는 presign 요청 시 `contentType`과 파일 바이트 수(OpenAPI 필드 `contentLength`)를 보낸다.
2. 백엔드는 `contentType`이 허용 목록에 있고 크기가 `≤ 209,715,200`인지 검사한 뒤, `PutObjectRequest`에 `contentType`과 `contentLength`를 지정해 서명한다. 서명된 크기와 다른 크기로 PUT하면 S3가 `403 SignatureDoesNotMatch`로 거부한다.
3. 확장자는 `contentType`에서 정한다: `video/mp4` → `mp4`, `video/quicktime` → `mov`.
4. 분석 요청을 받으면 백엔드가 `HeadObject`로 객체 존재와 `ContentLength`를 다시 확인한 뒤 분석 요청을 발행한다.
5. Lambda도 처리 전에 `HeadObject`로 크기를 확인하고 `MAX_VIDEO_BYTES`(200 MiB)를 넘으면 `error.json`을 쓴다(이중 방어).

### 이 상한과 인프라 설정이 맞는지 (확인 결과)

| 설정 | 값 | 200 MiB·15초 기준 판단 |
|---|---|---|
| Lambda `/tmp` | 1024 MB | 영상 200 MiB 1개 + 중간 파일 여유. 처리 후 삭제(AI 요청). 충분 |
| Lambda 메모리 | 3008 MB | 15초 × 30fps 샘플링 = 최대 약 450프레임. 영상은 `/tmp`에서 스트리밍 디코딩하므로 메모리에 전체를 올리지 않는다(AI 추정 사용량 400~700MB) |
| 업로드 방식 | 단일 PUT | 단일 PUT 한도 5GB보다 훨씬 작다. 멀티파트 불필요 |
| 미완료 멀티파트 정리 | 1일 | 단일 PUT이라 거의 해당 없음. 안전장치로 유지 |
| `uploads/` 보관 | 30일 | 최악(하루 3건 × 200 MiB × 30일) ≈ 17.6 GiB → 월 약 $0.45. 평균 60MB 가정 시 약 5.3 GiB |

---

## 5. CORS 규칙 (`media` 버킷)

브라우저가 presigned URL로 S3에 직접 PUT/GET 하므로 CORS가 필요하다.

```json
[
  {
    "AllowedOrigins": [
      "https://{cloudfrontDomain}",
      "http://localhost:5173"
    ],
    "AllowedMethods": ["PUT", "GET", "HEAD"],
    "AllowedHeaders": ["Content-Type", "Content-Length", "Range"],
    "ExposeHeaders": ["ETag", "Content-Length", "Content-Range", "Accept-Ranges"],
    "MaxAgeSeconds": 3000
  }
]
```

- `{cloudfrontDomain}`: 웹 CloudFront 배포 도메인(`dxxxxxxxx.cloudfront.net`). 커스텀 도메인을 쓰면 추가한다.
- `http://localhost:5173`: 로컬 프론트 개발 서버(Vite 기본 포트).
- `Range`/`Content-Range`: 프론트가 `<video crossorigin>`이나 `fetch`로 영상 일부를 읽는 경우 대비. `crossorigin` 없는 일반 `<video>` 재생은 CORS를 쓰지 않는다.
- `AllowedOrigins`에 `*`를 쓰지 않는다. `web`, `artifacts` 버킷에는 CORS를 설정하지 않는다.

---

## 6. 수명주기 정책

| 규칙 | 대상 | 동작 | 이유 |
|---|---|---|---|
| `expire-uploads` | `media` / `uploads/` | 생성 후 **30일**에 삭제 | 원본 영상이 저장 용량 대부분을 차지한다. 결과 화면은 `summary`·`detail.json`만으로 그릴 수 있다 |
| `abort-mpu` | `media`, `web`, `artifacts` 전체 | 완료되지 않은 멀티파트 업로드 **1일** 후 정리 | 보이지 않는 조각이 용량을 차지하는 것을 막는다 |
| `expire-artifacts` | `artifacts` / `backend/` | 생성 후 **14일**에 삭제 | 배포 jar는 최근 것만 있으면 된다 |
| (없음) | `media` / `references/` | 보관 | 보류(004). 1차에는 객체가 없다 |
| (없음) | `media` / `results/` | 보관 | JSON이라 작다(분석당 `detail.json`·`result.json` 100~300KB + `pose.json` 50~250KB, AI 추정). `pose.json`은 이후 분석의 baseline이라 지우지 않는다 |

- 버전 관리(Versioning)는 **끈다**. 켜면 덮어쓴 이전 버전과 삭제 마커가 쌓여 용량이 늘어난다.
- 30일이 지난 영상의 결과를 볼 때 내 영상 재생은 불가능하다. 백엔드는 `HeadObject` 404를 `videoAvailable: false`로 처리한다.
- 보관 기간은 Terraform 변수 `upload_retention_days`(기본 30)로 바꿀 수 있다. 바꾸면 이 문서도 갱신한다.
- 수명주기 삭제는 날짜 단위로 비동기 처리되므로 30일을 조금 넘겨 지워질 수 있다. 백엔드는 날짜로 추정하지 말고 `HeadObject` 결과를 기준으로 판단한다.

---

## 7. 이벤트 알림 (결과 반영)

| 이벤트 이름 | 이벤트 | prefix | suffix | 대상 |
|---|---|---|---|---|
| `analysis-result-created` | `s3:ObjectCreated:*` | `results/` | `/result.json` | SQS `golf-analysis-result-events` |
| `analysis-error-created` | `s3:ObjectCreated:*` | `results/` | `/error.json` | SQS `golf-analysis-result-events` |

- 두 규칙은 suffix가 겹치지 않으므로 같은 prefix로 공존할 수 있다. **`pose.json`·`detail.json`은 이벤트 대상이 아니다**(suffix `result.json`·`error.json`만, 0.3.0에서도 유지). `pose.json`·`detail.json`은 `result.json`보다 먼저 쓰이므로 이벤트를 받은 시점에 이미 있다.
- 메시지 형식은 AWS가 정한 S3 이벤트 형식이다. 백엔드는 `Records[].s3.object.key`(URL 디코딩 후)에서 `analysisId`와 파일 종류(`result.json` / `error.json`)를 파싱한다.
- 알림 설정 직후 S3가 `"Event": "s3:TestEvent"` 메시지를 한 번 보낸다. 백엔드는 `Records`가 없는 메시지를 무시하고 삭제한다.
- S3 이벤트는 최소 1회 전달이라 드물게 중복되고, 덮어쓰기도 이벤트를 다시 만든다. 반영은 멱등이어야 한다(2절 쓰기 순서 5번 포함).
- `uploads/`, `references/`(보류)에는 이벤트를 걸지 않는다(분석 요청은 백엔드가 발행한다). Lambda는 S3 이벤트로 트리거되지 않으므로 결과 쓰기 → 재실행 순환이 생기지 않는다.
- 백엔드의 S3 주기 폴링은 쓰지 않는다 ([001](../../docs/decisions/001-analysis-result-delivery.md) "채택 안 함").

---

## 8. 암호화와 접근 차단

| 항목 | 설정 |
|---|---|
| 기본 암호화 | **SSE-S3 (AES256)** — 3개 버킷 모두. 추가 비용 없음 |
| SSE-KMS | 쓰지 않는다. 고객 관리형 키는 월 $1/키 + 요청 요금, S3 → SQS 이벤트 경로에 키 정책 추가 필요 |
| 퍼블릭 액세스 차단 | 3개 버킷 모두 4개 항목 전부 **켬** |
| 객체 소유권 | `BucketOwnerEnforced` (ACL 비활성화) |
| TLS 강제 | 버킷 정책에 `aws:SecureTransport = false`이면 거부 |
| `web` 버킷 읽기 | CloudFront OAC만 허용하는 버킷 정책 |

클라이언트는 업로드할 때 암호화 헤더를 보낼 필요가 없다. 버킷 기본 암호화가 자동으로 적용된다.

---

## 9. 로컬 개발 대응

- 로컬(LocalStack 등)에서도 **같은 키 규칙**을 쓴다. 버킷 이름만 환경변수로 바꾼다.
- 키를 만드는 코드는 각 영역에서 이 문서의 형식을 그대로 문자열로 구현하고, 테스트로 고정한다(예: `uploads/{userId}/{videoId}.mp4`, `results/{analysisId}/` 생성 테스트).
- 결과 큐 소비는 LocalStack S3 → SQS 알림을 쓰거나, 테스트에서 S3 이벤트 형식 JSON을 결과 큐에 직접 넣어 검증한다.

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1.0 | 2026-12-01 | 초안 |
| 0.2.0 | 2026-12-21 | 003 PM 결정 반영. 001 accepted 전제로 정리(D1). `detail.json` 키 명시, `error.json` 유지, `status.json` 미사용 명시, 요청 메시지 `output{bucket,prefix}`와의 관계·prefix 검증 추가(D2). 업로드 제한 표(200 MiB·mp4/quicktime·15초는 Lambda 검사) 및 `/tmp`·수명주기 정합성 확인(D3). 기준 영상 키 `source.{ext}`를 나란히 보기 용도로 확정(D5). presigned GET 만료를 용도별로 분리(영상 3600초, `detail.json` 600초). `result.json`/`error.json` 공존 시 우선순위 규칙 추가. CORS에 `Range` 관련 헤더 추가. 리전을 Terraform 변수로 |
| 0.2.1 | 2026-12-21 | **0.2.1 정합성 조정**(오케스트레이터). `result.json`/`error.json` 공존 규칙을 erd.md·architecture.md와 같은 문장으로 통일("`result.json` 항상 우선, FAILED여도 덮어씀, COMPLETED에 온 `error.json` 무시"). 스위퍼 값 `PT120M` 표기. presign 요청 필드명 `fileSizeBytes` → `contentLength`(OpenAPI 0.2.0과 일치) |
| 0.3.0 | 2026-12-24 | **결정 004 반영**(오케스트레이터 대리, 백엔드 004-C2·C4, AI CL-004-2·3). `results/{analysisId}/pose.json`을 성공 시 항상 쓰는 **정식 키**로 등록(baseline 용도, 이벤트 없음, 보관), 성공 쓰기 순서 `pose.json` → `detail.json` → `result.json`, 실패 시 `error.json`만. 접근 표에 Lambda의 `results/*/pose.json` 읽기와 백엔드 baseline `HeadObject` 추가(4절에 `s3:GetObject`로 충분·`ListBucket`으로 404 구분 명시). `references/`(프로 기준 시퀀스·영상)와 "프로 영상 재생" presign은 **보류(004)** 로 표시하고 1차 범위에서 제외. 결과 큐 이벤트 suffix(`result.json`·`error.json`) 유지, `pose.json`·`detail.json`은 이벤트 대상 아님 명시. 부속 파일 예약 이름에 `pose`·`detail` 추가 |
