```
status: draft
owner: cloud
version: 0.1.0
```

# S3 버킷·키 규칙

원본 영상, 프로 기준 시퀀스, 분석 결과를 어디에 어떤 이름으로 두는지 정한다. 백엔드(presigned URL 발급), AI(Lambda 읽기·쓰기, 기준 시퀀스 배치), 클라우드(버킷 정책·이벤트·수명주기)가 모두 이 문서를 기준으로 한다.

- 리전: `ap-northeast-2` (서울)
- 결과 반영 방식은 [docs/decisions/001-analysis-result-delivery.md](../../docs/decisions/001-analysis-result-delivery.md)의 권장안(A: S3 이벤트 → SQS)을 전제로 한다. 결정이 바뀌면 7절(이벤트 알림)만 영향을 받는다.

---

## 1. 버킷 구성

### 결정: 데이터용 버킷 1개(prefix 분리) + 용도가 다른 버킷 2개

| 버킷 (Terraform 변수) | 이름 규칙 | 용도 | 공개 여부 |
|---|---|---|---|
| `media` | `golf-media-{accountId}` | 원본 영상, 프로 기준 시퀀스, 분석 결과 | 비공개 (presigned URL로만 접근) |
| `web` | `golf-web-{accountId}` | React 빌드 산출물 | 비공개 (CloudFront OAC로만 읽힘) |
| `artifacts` | `golf-artifacts-{accountId}` | 배포용 백엔드 jar | 비공개 (CI 쓰기, EC2 읽기) |

`{accountId}`는 12자리 AWS 계정 ID다. S3 버킷 이름은 전 세계에서 유일해야 하므로 계정 ID를 붙인다.

### 이유
- **분석 데이터(영상·기준 시퀀스·결과)는 한 버킷에 prefix로 나눈다.** 접근 주체가 같고(백엔드·Lambda), IAM 정책의 `Resource`를 `arn:aws:s3:::golf-media-.../uploads/*`처럼 prefix 단위로 제한하면 버킷을 나눈 것과 같은 권한 분리가 된다. 버킷이 하나면 CORS·암호화·퍼블릭 차단·이벤트 설정도 한 곳에서 관리한다.
- **웹 정적 파일과 배포 산출물은 따로 둔다.** 웹 버킷은 CloudFront가 읽고, 배포 버킷은 CI가 쓴다. 접근 주체와 수명주기가 완전히 다르다. 한 버킷에 섞으면 버킷 정책이 복잡해지고, 실수로 영상 prefix까지 CloudFront에 노출될 위험이 생긴다.
- 버킷 자체에는 요금이 없으므로 3개로 나눠도 비용 차이가 없다.

---

## 2. `media` 버킷 키 규칙

### 공통 규칙
- 모든 ID는 UUID v4 **소문자 하이픈 포함** 형식(`3f2b1c9e-...`)으로 쓴다. 대문자 금지(S3 키는 대소문자를 구분하므로 섞이면 다른 객체가 된다).
- 키는 `/`로 시작하지 않는다.
- 확장자는 소문자만 쓴다.
- 사용자 입력(파일명 등)을 키에 넣지 않는다. 원래 파일명이 필요하면 DB에 저장한다.

### 키 목록

| prefix | 키 형식 | 내용 | Content-Type |
|---|---|---|---|
| `uploads/` | `uploads/{userId}/{videoId}.{ext}` | 사용자 원본 스윙 영상. `{ext}` ∈ `mp4`, `mov` | `video/mp4`, `video/quicktime` |
| `references/` | `references/{proGolferId}/{referenceSwingId}/pose.json` | 프로 기준 포즈 시퀀스 (포맷: `contracts/pose/`) | `application/json` |
| `references/` | `references/{proGolferId}/{referenceSwingId}/source.{ext}` | (선택) 기준 시퀀스를 뽑은 프로 원본 영상. 재추출용 보관 | `video/mp4`, `video/quicktime` |
| `results/` | `results/{analysisId}/result.json` | 분석 결과 (포맷: `contracts/messages/analysis-result.schema.json`). **이 파일이 생성되면 완료 이벤트가 발생한다** | `application/json` |
| `results/` | `results/{analysisId}/error.json` | 처리된 실패(포즈 검출 실패, 잘못된 영상 등). **이 파일이 생성되면 실패 이벤트가 발생한다** | `application/json` |
| `results/` | `results/{analysisId}/{name}.{ext}` | (선택) 결과 상세 파일(프레임별 좌표, 썸네일 등). `{name}`은 `result`, `error`가 아닌 이름 | 파일별 |

### 잠정안에서 바꾼 점과 이유
- **`results/{analysisId}/error.json` 추가**: 결과 반영 방식 A에서는 백엔드가 S3 이벤트로 완료를 안다. 성공만 파일로 남기면 실패를 알 길이 없어 "분석중"에 영원히 머문다. 처리 가능한 실패는 Lambda가 `error.json`을 쓰고, 이 파일도 이벤트를 발생시킨다. `error.json`의 형식은 AI 소유 결과 스키마에서 정의한다(요청: `docs/agents/requests/cloud-requests.md`).
- **`references/.../source.{ext}` (선택) 추가**: 프로 기준 시퀀스를 나중에 다른 정규화 방식으로 다시 뽑을 수 있도록 원본을 같은 위치에 둔다. 안 쓰면 생략해도 된다.
- **나머지 3개 키(`uploads/`, `references/.../pose.json`, `results/.../result.json`)는 잠정안 그대로 확정한다.**

### 쓰기 순서 규칙 (중요)
- Lambda는 상세 파일을 먼저 모두 쓴 뒤 **`result.json`을 마지막에 쓴다.** 이벤트를 받은 백엔드가 상세 파일을 읽을 때 아직 없는 상황을 막기 위해서다.
- 같은 `analysisId`로 재시도되면 같은 키를 덮어쓴다(멱등). 백엔드는 같은 이벤트를 두 번 받아도 문제없게 처리한다.

---

## 3. 접근 주체별 읽기/쓰기 표

| prefix | 쓰기 | 읽기 | 삭제 |
|---|---|---|---|
| `uploads/` | 브라우저 (백엔드가 발급한 presigned PUT) | Lambda, 백엔드(업로드 확인 `HeadObject`), 브라우저(백엔드가 발급한 presigned GET, 영상 재생용) | 백엔드(사용자 삭제 기능), 수명주기 규칙 |
| `references/` | AI 기준 시퀀스 배치 (PM 로컬 실행, PM 자격 증명) | Lambda | PM 수동 |
| `results/` | Lambda | 백엔드 | 백엔드(사용자 삭제 기능) |

- 프론트(브라우저)는 AWS 자격 증명을 갖지 않는다. 오직 백엔드가 발급한 presigned URL로만 S3에 접근한다.
- presigned URL은 **발급한 주체(EC2 역할)의 권한으로 실행**된다. 그래서 EC2 역할에 `uploads/*`에 대한 `s3:PutObject`, `s3:GetObject`가 있어야 한다.
- 실제 IAM 정책은 [contracts/infra/architecture.md](../infra/architecture.md) 5절에 있다.

---

## 4. Presigned URL 규칙

| 항목 | 업로드 (PUT) | 영상 재생 (GET) |
|---|---|---|
| 발급 주체 | 백엔드 (EC2 역할) | 백엔드 (EC2 역할) |
| 대상 키 | `uploads/{userId}/{videoId}.{ext}` | `uploads/{userId}/{videoId}.{ext}` |
| 만료 | **900초 (15분)** | **3600초 (1시간)** |
| 허용 Content-Type | `video/mp4`, `video/quicktime` 만 | — |
| 최대 크기 | **209,715,200 바이트 (200 MiB)** | — |
| 서명에 포함할 헤더 | `Content-Type`, `Content-Length` | — |

### 크기 제한을 강제하는 방법
presigned **PUT**은 그 자체로 최대 크기를 강제하지 못한다(presigned POST의 `content-length-range` 같은 조건이 없다). 또 AWS SDK for Java v2에는 presigned POST 생성 기능이 없다. 그래서 다음처럼 한다.

1. 프론트는 presign 요청 시 `contentType`과 `contentLength`(파일 바이트 수)를 백엔드에 보낸다.
2. 백엔드는 `contentType`이 허용 목록에 있고 `contentLength ≤ 209,715,200`인지 검사한 뒤, `PutObjectRequest`에 `contentType`과 `contentLength`를 지정해 서명한다. 서명된 크기와 다른 크기로 PUT하면 S3가 `403 SignatureDoesNotMatch`로 거부한다.
3. 확장자는 `contentType`에서 정한다: `video/mp4` → `mp4`, `video/quicktime` → `mov`.
4. 업로드 완료 알림을 받으면 백엔드가 `HeadObject`로 객체 존재와 `ContentLength`를 다시 확인한 뒤 분석 요청을 발행한다.
5. Lambda도 처리 전에 `HeadObject`로 크기를 확인하고 200 MiB를 넘으면 처리하지 않는다(이중 방어).

### 왜 15분인가
200 MiB를 모바일 업로드 속도 5 Mbps로 올리면 약 5분 40초가 걸린다. 15분이면 느린 회선에서도 충분하고, 유출되더라도 악용 가능 시간이 짧다. presigned URL의 만료는 **요청 시작 시점**에 검사되므로, 업로드 도중에 만료돼도 진행 중인 업로드는 끊기지 않는다.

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
    "AllowedHeaders": ["Content-Type", "Content-Length"],
    "ExposeHeaders": ["ETag"],
    "MaxAgeSeconds": 3000
  }
]
```

- `{cloudfrontDomain}`: 웹 CloudFront 배포 도메인(`dxxxxxxxx.cloudfront.net`). 나중에 커스텀 도메인을 쓰면 추가한다.
- `http://localhost:5173`: 로컬 프론트 개발 서버(Vite 기본 포트). 프론트가 다른 포트를 쓰면 알려 달라.
- `AllowedOrigins`에 `*`를 쓰지 않는다.
- `web` 버킷과 `artifacts` 버킷에는 CORS를 설정하지 않는다(브라우저가 직접 호출하지 않음).

---

## 6. 수명주기 정책

| 규칙 | 대상 | 동작 | 이유 |
|---|---|---|---|
| `expire-uploads` | `media` / `uploads/` | 생성 후 **30일**에 삭제 | 원본 영상이 저장 용량 대부분을 차지한다. 분석이 끝나면 결과 JSON만으로 화면을 그릴 수 있다. 하루 3개 × 평균 60MB 가정 시 30일 보관량 ≈ 5.4GB |
| `abort-mpu` | `media`, `web`, `artifacts` 전체 | 완료되지 않은 멀티파트 업로드 **1일** 후 정리 | 중단된 업로드 조각이 보이지 않게 용량을 차지하는 것을 막는다 |
| `expire-artifacts` | `artifacts` / `backend/` | 생성 후 **14일**에 삭제 | 배포 jar는 최근 것만 있으면 된다 |
| (없음) | `media` / `references/` | 보관 | 수가 적고 재생성 비용이 크다 |
| (없음) | `media` / `results/` | 보관 | JSON이라 작다(분석당 수십~수백 KB 예상) |

- 버전 관리(Versioning)는 **끈다**. 켜면 덮어쓴 이전 버전과 삭제 마커가 쌓여 용량이 늘어난다. 1인용 포트폴리오에서 복구 요구가 낮다.
- 30일이 지난 영상의 결과를 볼 때 영상 재생은 불가능하다. 백엔드는 영상이 없을 때(`HeadObject` 404)를 처리해야 한다(요청 사항 참고).
- 보관 기간은 Terraform 변수 `upload_retention_days`(기본 30)로 바꿀 수 있게 한다.

---

## 7. 이벤트 알림 (결과 반영 방식 A)

| 이벤트 이름 | 이벤트 | prefix | suffix | 대상 |
|---|---|---|---|---|
| `analysis-result-created` | `s3:ObjectCreated:*` | `results/` | `/result.json` | SQS `golf-analysis-result-events` |
| `analysis-error-created` | `s3:ObjectCreated:*` | `results/` | `/error.json` | SQS `golf-analysis-result-events` |

- 두 규칙은 suffix가 겹치지 않으므로 같은 prefix로 공존할 수 있다.
- 메시지 형식은 AWS가 정한 S3 이벤트 형식이다. 백엔드는 `Records[].s3.object.key`에서 `analysisId`와 파일 종류(`result.json` / `error.json`)를 파싱한다.
- 키는 URL 인코딩되어 들어온다(UUID와 `/`만 쓰므로 실제로 바뀌는 문자는 없지만, 디코딩 후 사용한다).
- 알림 설정 직후 S3가 `"Event": "s3:TestEvent"` 메시지를 한 번 보낸다. 백엔드는 `Records`가 없는 메시지를 무시하고 삭제한다.
- `uploads/`, `references/`에는 이벤트를 걸지 않는다(분석 요청은 백엔드가 업로드 완료 API를 받고 발행한다).

---

## 8. 암호화와 접근 차단

| 항목 | 설정 |
|---|---|
| 기본 암호화 | **SSE-S3 (AES256)** — 3개 버킷 모두. 추가 비용 없음 |
| SSE-KMS | 쓰지 않는다. 고객 관리형 KMS 키는 월 $1/키 + 요청 요금이 생기고, S3 → SQS 이벤트 경로에서 키 정책 설정이 추가로 필요하다 |
| 퍼블릭 액세스 차단 | 3개 버킷 모두 4개 항목 전부 **켬** |
| 객체 소유권 | `BucketOwnerEnforced` (ACL 비활성화) |
| TLS 강제 | 버킷 정책에 `aws:SecureTransport = false`이면 거부하는 문 추가 |
| `web` 버킷 읽기 | CloudFront OAC(Origin Access Control)만 허용하는 버킷 정책 |

클라이언트는 업로드할 때 암호화 헤더(`x-amz-server-side-encryption`)를 보낼 필요가 없다. 버킷 기본 암호화가 자동으로 적용된다.

---

## 9. 로컬 개발 대응

- 로컬(LocalStack 등)에서도 **같은 키 규칙**을 쓴다. 버킷 이름만 환경변수 `S3_MEDIA_BUCKET`으로 바꾼다.
- 키를 만드는 코드는 각 영역에서 이 문서의 형식을 그대로 문자열로 구현하고, 테스트로 고정한다(예: `uploads/{userId}/{videoId}.mp4` 생성 테스트).

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1.0 | 2026-12-01 | 초안 |
