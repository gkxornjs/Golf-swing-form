```
status: draft
owner: cloud
version: 0.3.0
```

# 인프라 구성도·권한·환경변수

이 문서는 AWS에 무엇을 어떻게 만드는지, 각 컴포넌트가 어떤 권한과 환경변수를 받는지 정한다. 백엔드·AI 코드는 여기 적힌 환경변수 이름과 권한만 가정한다.

- 환경: `prod` 하나 (1인용, 스테이징 없음). 리소스 이름 접두사: `golf`. 모든 리소스에 태그 `Project=golf-swing-form` (Terraform `default_tags`)
- 전제 결정: [001 결과 반영 방식](../../docs/decisions/001-analysis-result-delivery.md) **accepted**, [002 인프라 선택](../../docs/decisions/002-infra-choices.md) proposed, [003 1단계 PM 결정](../../docs/decisions/003-phase1-pm-decisions.md) accepted, [004 규칙 기반 진단 전환](../../docs/decisions/004-rule-based-diagnosis.md) accepted(프로 비교·`references/` 보류, 선택적 이전 내 스윙 비교 = `results/*/pose.json` 읽기)
- S3 키 규칙: [contracts/storage/s3-keys.md](../storage/s3-keys.md)
- 비용·크레딧·teardown: [infra/docs/free-tier-budget.md](../../infra/docs/free-tier-budget.md)

---

## 0. 계정 유형과 리전

AWS 계정은 2025-07-15 이후 생성된 **크레딧 기반 프리티어 계정**이다([003 D4](../../docs/decisions/003-phase1-pm-decisions.md)). 그런데 2026-09-16부터 AWS가 새 가입 방식("Sign up for AWS (new)", 프로젝트 단위 계정)을 함께 운영하고 있어, 가입 방식에 따라 **리전을 고를 수 있는지**가 다르다.

| 가입 방식 | 확인 방법 | 리전 | 이 문서의 영향 |
|---|---|---|---|
| 일반 가입 (advanced) | 콘솔 우측 상단에 리전 선택기가 있음 | 자유 선택 | `aws_region = "ap-northeast-2"`(서울) 그대로 |
| 새 가입 방식 (projects) | [AWS Settings](https://settings.aws.com) → Project → Additional Info에 Region이 표시됨, 콘솔에 리전 선택기 없음 | 연락처 국가로 **고정**. 한국(KR)은 **`ap-southeast-2`(시드니)** | `aws_region = "ap-southeast-2"`. 서울을 쓰려면 "advanced features 활성화"가 필요한데, 유료 플랜 전환이 선행되고 **되돌릴 수 없으며** spend limit이 사라진다 |

- 모든 리전 값은 Terraform 변수 `aws_region` 하나에서 나온다. 문서·코드에 `ap-northeast-2`를 하드코딩하지 않는다(백엔드·AI는 `AWS_REGION` 환경변수 또는 SDK 기본값을 쓴다).
- 시드니로 가면 한국에서 API 왕복 지연이 늘어난다(약 100~150ms 추정). 1인 포트폴리오에서는 수용 가능하다. 단가는 서울과 비슷하다(RDS db.t4g.micro 월 약 $18로 동일, 출처는 free-tier-budget.md).
- **PM 확인 필요**: 계정이 어느 가입 방식인지. 확인 전에는 서울을 기본값으로 둔다.

---

## 1. 구성도

```mermaid
flowchart LR
    user([브라우저])

    subgraph edge[CloudFront 배포 1개]
        cf_web["기본 경로 /*"]
        cf_api["/api/* (+ X-Origin-Verify)"]
    end

    subgraph vpc[VPC 10.20.0.0/16 · NAT 없음]
        subgraph pub[퍼블릭 서브넷]
            ec2["EC2 t3.micro<br/>Spring Boot :8080<br/>(jar + systemd)"]
        end
        subgraph priv[프라이빗 서브넷 · 인터넷 경로 없음]
            rds[("RDS PostgreSQL 16<br/>db.t4g.micro · Single-AZ")]
        end
    end

    s3web[("S3 golf-web")]
    s3media[("S3 golf-media<br/>uploads/ results/<br/>(references/ 보류)")]
    sqsreq["SQS golf-analysis-request"]
    dlqreq["SQS golf-analysis-request-dlq"]
    sqsres["SQS golf-analysis-result-events"]
    dlqres["SQS golf-analysis-result-events-dlq"]
    lambda["Lambda golf-analyzer<br/>컨테이너 이미지 · VPC 밖"]
    ecr[("ECR golf-analyzer<br/>최근 2개 보관")]
    ssm[("SSM Parameter Store")]
    sched["EventBridge Scheduler<br/>개발 모드 야간 정지"]

    user --> cf_web --> s3web
    user --> cf_api --> ec2
    user -- "presigned PUT/GET" --> s3media
    ec2 --> rds
    ec2 -- "presign 발급 / HeadObject(영상·baseline pose) / 결과 읽기" --> s3media
    ec2 -- "SendMessage" --> sqsreq
    sqsreq -- "이벤트 소스 매핑<br/>batch 1, 최대 동시성 2" --> lambda
    sqsreq -. "3회 수신 후" .-> dlqreq
    lambda -- "영상·baseline pose 읽기 / pose→detail→result 또는 error 쓰기" --> s3media
    s3media -- "results/*/result.json, error.json<br/>ObjectCreated 이벤트" --> sqsres
    sqsres -. "5회 수신 후" .-> dlqres
    ec2 -- "롱 폴링" --> sqsres
    ecr -. 이미지 .-> lambda
    ssm -. "배포 시 비밀값" .-> ec2
    sched -. "StopInstances / StopDBInstance" .-> ec2
    sched -.-> rds
```

### 요청 흐름
1. 브라우저가 CloudFront에서 React 앱을 받는다. API는 같은 도메인의 `/api/v1/*`로 호출하고, CloudFront가 `X-Origin-Verify` 헤더를 붙여 EC2:8080으로 전달한다(같은 출처라 API에 CORS가 필요 없다).
2. 브라우저가 백엔드에서 presigned PUT URL을 받아 `golf-media/uploads/...`에 영상을 직접 올린다(200 MiB 이하, mp4/quicktime).
3. 분석 요청 API를 받은 백엔드가 `HeadObject`로 확인한 뒤 `golf-analysis-request`에 메시지를 발행하고 상태를 `PROCESSING`으로 둔다([003 D5](../../docs/decisions/003-phase1-pm-decisions.md): `PROCESSING` = 요청 발행됨).
4. Lambda가 메시지를 받아 영상(과 요청에 `baseline`이 있으면 이전 분석의 `results/{baselineAnalysisId}/pose.json`)을 읽고, 규칙 기반 진단 후 성공이면 `pose.json` → `detail.json` → `result.json`, 처리된 실패면 `error.json`을 `output.prefix`(`results/{analysisId}/`)에 쓴다. 이벤트는 `result.json`·`error.json`에만 걸린다.
5. S3 이벤트가 `golf-analysis-result-events`로 들어가고, 백엔드가 롱 폴링으로 받아 RDS에 멱등 반영한다.
6. 프론트는 상태 조회 API를 폴링해 결과를 표시한다.

---

## 2. 컴포넌트

| 컴포넌트 | 이름 | 사양 | 설명 |
|---|---|---|---|
| CloudFront | (배포 1개) | `PriceClass_200`, 기본 인증서(`*.cloudfront.net`) | `/*` → `golf-web`(OAC), `/api/*` → EC2. 2.1절 |
| S3 | `golf-web-{accountId}` | 퍼블릭 차단, SSE-S3 | React 빌드 결과. SPA 라우팅: 기본 동작(`/*`)에만 연결한 CloudFront Function `golf-spa-rewrite`(viewer request)가 확장자 없는 경로를 `/index.html`로 재작성(2.1절). 배포 전체에 걸리는 사용자 지정 오류 응답은 쓰지 않는다 |
| S3 | `golf-media-{accountId}` | 퍼블릭 차단, SSE-S3, CORS, 수명주기, 이벤트 알림 | [s3-keys.md](../storage/s3-keys.md) |
| S3 | `golf-artifacts-{accountId}` | 퍼블릭 차단, SSE-S3, 14일 만료 | 백엔드 jar |
| EC2 | `golf-api` | `t3.micro`, Amazon Linux 2023, **gp3 12GB**, IMDSv2 필수, 키 페어 없음, 스왑 1GB | Spring Boot jar를 systemd로 실행. 접속은 SSM Session Manager만 |
| Elastic IP | `golf-api-eip` | 1개 (Terraform 변수 `use_elastic_ip`, 기본 `true`) | EC2 재시작 시 퍼블릭 DNS가 바뀌어 CloudFront 오리진이 깨지는 것을 막는다. 개발 모드에서 끄는 선택지는 free-tier-budget.md 5절 |
| RDS | `golf-db` | **PostgreSQL 16**(최신 마이너), `db.t4g.micro`, gp2 20GB, Single-AZ | 2.2절 |
| SQS | `golf-analysis-request` (+`-dlq`) | 표준 큐, SSE-SQS | 분석 요청. 백엔드 → Lambda. 6.1절 |
| SQS | `golf-analysis-result-events` (+`-dlq`) | 표준 큐, SSE-SQS | S3 결과 생성 이벤트. S3 → 백엔드. 6.2절 |
| Lambda | `golf-analyzer` | 컨테이너 이미지, x86_64, VPC 밖, 3008MB / 300초 / `/tmp` 1024MB | 포즈 추출·규칙 기반 진단·(선택) 이전 스윙 DTW 비교. 6.3절 |
| ECR | `golf-analyzer` | 프라이빗, 태그 불변, 푸시 시 스캔 끔 | **수명주기: 태그 있는 이미지 최근 2개만 보관, 태그 없는 이미지 1일 후 삭제** |
| SSM Parameter Store | `/golf/prod/...` | Standard 등급, SecureString(`aws/ssm` 키) | 비밀값 |
| CloudWatch Logs | `/aws/lambda/golf-analyzer` | 보존 14일 | 8절 |
| SNS | `golf-alerts` | 이메일 구독 1개 | CloudWatch 알람 알림 |
| AWS Budgets | `golf-credit-burn` 등 3개 | 알림만(액션 없음) | 9절 |
| EventBridge Scheduler | `golf-dev-nightly-stop` | 매일 02:00 KST, 변수 `dev_stop_schedule_enabled`(기본 `true`) | EC2·RDS를 밤마다 정지. 켜는 것은 수동 스크립트. free-tier-budget.md 5절 |
| IAM OIDC 공급자 | `token.actions.githubusercontent.com` | — | GitHub Actions가 장기 키 없이 역할을 맡는다 |

### 2.1 CloudFront 설정

| 항목 | `/*` (기본) | `/api/*` |
|---|---|---|
| 오리진 | `golf-web` S3 (OAC) | EC2 Elastic IP의 퍼블릭 DNS, HTTP 전용, 포트 8080 |
| 뷰어 프로토콜 | HTTPS로 리디렉션 | HTTPS로 리디렉션 |
| 허용 메서드 | GET, HEAD | GET, HEAD, OPTIONS, PUT, POST, PATCH, DELETE |
| 캐시 정책 | `CachingOptimized` | `CachingDisabled` |
| 오리진 요청 정책 | 없음 | `AllViewerExceptHostHeader` (뷰어의 `X-API-Key`, `Content-Type`, 쿼리 문자열이 그대로 전달된다) |
| 오리진 사용자 지정 헤더 | 없음 | **`X-Origin-Verify: {ORIGIN_VERIFY_SECRET}`** |
| 함수 연결 (viewer request) | **CloudFront Function `golf-spa-rewrite`** (SPA 라우팅) | 없음 |
| 사용자 지정 오류 응답 (배포 단위) | **설정하지 않음** | 설정하지 않음 |
| 오리진 응답 제한 시간 | — | 30초 (기본값) |

**`X-Origin-Verify` 헤더 ([003 D5](../../docs/decisions/003-phase1-pm-decisions.md))**
- 값: Terraform `random_password`(길이 32, 특수문자 없음)로 만들고 SSM SecureString `/golf/prod/backend/origin-verify-secret`에 저장한다. 같은 값을 CloudFront 오리진 사용자 지정 헤더에 넣는다.
- 이 헤더는 CloudFront → 오리진 구간에만 붙고 뷰어에게는 보이지 않는다. 뷰어가 같은 이름의 헤더를 보내도 CloudFront가 오리진 사용자 지정 헤더 값으로 덮어쓴다.
- 백엔드는 이 값과 다르면 403을 돌려준다. `/actuator/health`는 EC2 내부(localhost) 요청에 한해 예외다(배포 스크립트 헬스체크용). CloudFront는 `/api/*`만 전달하므로 `/actuator/*`는 외부에서 닿지 않는다.
- 값은 Terraform 상태 파일과 CloudFront 설정(`cloudfront:GetDistributionConfig` 권한자)에 평문으로 남는다. 상태 버킷은 비공개·암호화이고 PM만 접근하므로 수용한다.
- 교체 절차: Terraform으로 새 값 적용(SSM + CloudFront 동시) → 백엔드 재배포(새 env 파일). CloudFront 배포 전파(수 분) 동안 일부 요청이 403이 될 수 있다. 1인용이라 수용한다.
- 인증 헤더는 `X-API-Key`(사용자 지정 헤더)로 결정됐다. `AllViewerExceptHostHeader`가 전달하므로 002의 `Authorization` 헤더 전달 우려는 해당 없다. 4단계에서 GET·POST 요청 모두 키가 오리진까지 전달되는지 확인한다.

**SPA 라우팅: CloudFront Function `golf-spa-rewrite`**
- CloudFront의 "사용자 지정 오류 응답"(403/404 → `/index.html` 200)은 **배포 전체**에 적용된다. 그러면 `/api/*`의 `403 ORIGIN_NOT_VERIFIED`, `404 ANALYSIS_NOT_FOUND` 같은 API 에러도 HTML 200으로 바뀌어 프론트가 `application/problem+json`의 `code`로 분기할 수 없다. 그래서 쓰지 않는다.
- 대신 **기본 동작(`/*`, S3 오리진)에만** viewer request 이벤트로 CloudFront Function을 연결해, 마지막 경로 조각에 확장자(`.`)가 없는 요청(예: `/analyses/7e1f...`)을 `/index.html`로 재작성한다. `/api/*` 동작에는 함수를 연결하지 않으므로 API 응답은 상태 코드·본문 그대로 전달된다.
- 확장자가 있는데 없는 파일(예: 지워진 `/assets/old.js`)은 재작성하지 않으므로 S3(OAC)의 403이 그대로 간다(의도한 동작).
- 런타임 `cloudfront-js-2.0`. 요금: CloudFront Functions 호출은 상시 무료 월 200만 건 안(1인 사용 기준 충분), 초과 시 100만 건당 $0.10.

```js
// golf-spa-rewrite — 기본 동작(/*)의 viewer request에만 연결
function handler(event) {
  var request = event.request;
  var uri = request.uri;
  var last = uri.substring(uri.lastIndexOf('/') + 1);
  if (last.indexOf('.') === -1) {   // 확장자 없음 = SPA 라우트
    request.uri = '/index.html';
  }
  return request;
}
```

### 2.2 RDS 설정 (비용 방지)

| 항목 | 값 | 이유 |
|---|---|---|
| 엔진 | PostgreSQL **16** (생성 시점 최신 마이너), `auto_minor_version_upgrade = true` | 백엔드 요청. RDS 표준 지원 종료 2029-02-28. 이후엔 Extended Support 요금이 자동 부과되므로 그 전에 메이저 업그레이드 |
| Multi-AZ | **끔** | 비용 2배 |
| 퍼블릭 액세스 | **끔** | 퍼블릭 IPv4 요금과 노출 방지 |
| 스토리지 | gp2 20GB(최소값), **자동 확장 끔** | |
| 백업 보존 | 1일 | 백업 저장은 DB 스토리지 크기까지 추가 요금 없음 |
| Performance Insights / 향상된 모니터링 / 로그 내보내기 | 모두 끔 | CloudWatch 요금 방지 |
| 삭제 보호 | 켬 | teardown 때만 끈다 |
| 최종 스냅샷 | 변수 `rds_skip_final_snapshot`(기본 `false`) | teardown 시 결정. 스냅샷을 남기면 GB-월 과금 |
| 마스터 비밀번호 | `manage_master_user_password = false`, SSM SecureString | Secrets Manager는 비밀당 월 $0.40 |
| 정지 | 개발 모드에서 Scheduler가 매일 정지. **정지 7일 후 RDS가 자동 시작**되므로 매일 정지 스케줄이 이를 다시 끈다 | free-tier-budget.md 5절 |

---

## 3. 네트워크

### VPC와 서브넷

| 이름 | CIDR | AZ | 라우팅 | 용도 |
|---|---|---|---|---|
| `golf-vpc` | `10.20.0.0/16` | — | — | |
| `golf-public-a` | `10.20.0.0/24` | `{region}a` | `0.0.0.0/0` → 인터넷 게이트웨이 | EC2 |
| `golf-public-c` | `10.20.1.0/24` | `{region}c` | `0.0.0.0/0` → 인터넷 게이트웨이 | 예비 (비어 있음) |
| `golf-private-a` | `10.20.10.0/24` | `{region}a` | VPC 내부만 | RDS |
| `golf-private-c` | `10.20.11.0/24` | `{region}c` | VPC 내부만 | RDS 서브넷 그룹 요건(2개 AZ) |

- AZ 이름은 `data "aws_availability_zones"`로 가져온 앞의 두 개를 쓴다(리전이 바뀌어도 동작).
- **NAT Gateway를 만들지 않는다**(월 약 $43). **VPC 인터페이스 엔드포인트도 만들지 않는다**(엔드포인트·AZ당 월 약 $9.5). Lambda는 VPC 밖이고, EC2는 인터넷 게이트웨이로 AWS API에 접근한다.
- IPv6는 쓰지 않는다.

### 보안 그룹

| 이름 | 방향 | 프로토콜/포트 | 출발지/목적지 | 이유 |
|---|---|---|---|---|
| `golf-api-sg` (EC2) | 인바운드 | TCP 8080 | 관리형 접두사 목록 `com.amazonaws.global.cloudfront.origin-facing` | CloudFront에서 오는 요청만 |
| `golf-api-sg` | 인바운드 | TCP 22 | **없음** | SSM Session Manager 사용 |
| `golf-api-sg` | 아웃바운드 | 전체 | `0.0.0.0/0` | AWS API, 패키지 설치 |
| `golf-db-sg` (RDS) | 인바운드 | TCP 5432 | `golf-api-sg` | EC2에서만 |
| `golf-db-sg` | 아웃바운드 | 없음 | — | |

- CloudFront 접두사 목록은 보안 그룹 규칙 할당량을 약 55개 차지한다(기본 한도 60). `golf-api-sg`에 다른 인바운드 규칙을 추가하지 않는다.
- 접두사 목록만으로는 "다른 사람의 CloudFront 배포"에서 오는 요청을 막지 못한다. 그래서 `X-Origin-Verify`를 함께 쓴다(2.1절).
- CloudFront → EC2 구간은 HTTP(평문)다. 1인 포트폴리오 범위에서 수용하고, 도메인을 사면 HTTPS 오리진으로 올린다([002](../../docs/decisions/002-infra-choices.md)).
- PM이 로컬에서 RDS에 붙어야 하면 SSM 포트 포워딩(`AWS-StartPortForwardingSessionToRemoteHost`)으로 EC2를 경유한다.

---

## 4. 데이터 흐름별 권한 요약

| 누가 | 무엇을 | 대상 |
|---|---|---|
| 브라우저 | presigned PUT/GET | `golf-media/uploads/*`, GET만 `golf-media/results/*/detail.json` |
| EC2 (백엔드) | presign 발급, HeadObject(영상·baseline `pose.json`), 결과 읽기, 삭제 | `golf-media/uploads/*`, `golf-media/results/*` |
| EC2 (백엔드) | 메시지 발행 | `golf-analysis-request` |
| EC2 (백엔드) | 메시지 수신·삭제 | `golf-analysis-result-events` |
| EC2 (백엔드) | 비밀값 읽기 | SSM `/golf/prod/backend/*` |
| EC2 (배포 스크립트) | jar 다운로드 | `golf-artifacts/backend/*` |
| Lambda | 메시지 수신·삭제 (이벤트 소스 매핑) | `golf-analysis-request` |
| Lambda | 영상·baseline 포즈 읽기 | `golf-media/uploads/*`, `golf-media/results/*/pose.json` |
| Lambda | 결과 쓰기 | `golf-media/results/*` |
| S3 서비스 | 이벤트 발행 | `golf-analysis-result-events` (큐 정책) |
| EventBridge Scheduler | EC2·RDS 정지 | `golf-api` 인스턴스, `golf-db` |
| GitHub Actions | 이미지 푸시, Lambda 갱신, 웹 배포, jar 업로드, EC2 배포 명령 | 5.3절 |
| PM (로컬) | 개발 모드 시작·정지 (프로 기준 시퀀스 업로드는 보류(004)) | EC2·RDS |

---

## 5. IAM 권한 (최소 권한)

아래 `{media}` = `arn:aws:s3:::golf-media-{accountId}`, `{acct}` = 계정 ID, `{region}` = `aws_region` 값.

### 5.1 EC2 인스턴스 역할 `golf-api-role`

| Sid | Action | Resource | 조건/비고 |
|---|---|---|---|
| `UploadsPresignAndHead` | `s3:PutObject`, `s3:GetObject` | `{media}/uploads/*` | presigned PUT/GET은 이 권한으로 실행된다. `HeadObject`는 `s3:GetObject` 권한을 쓴다 |
| `ResultsRead` | `s3:GetObject` | `{media}/results/*` | `result.json`/`error.json` 읽기, `detail.json` presigned GET, **baseline `pose.json` 존재 확인(`HeadObject`)**. `HeadObject`는 별도 Action이 없고 `s3:GetObject` 권한으로 허용되므로 추가 권한이 필요 없다 |
| `UserDataDelete` | `s3:DeleteObject` | `{media}/uploads/*`, `{media}/results/*` | 사용자 영상·결과 삭제 기능 |
| `MediaList` | `s3:ListBucket` | `{media}` | **조건 없음.** 없는 객체에 `HeadObject`가 403 대신 404를 받기 위함. `s3:prefix` 조건을 붙이면 `HeadObject` 평가 때 이 조건 키가 없어 다시 403이 날 수 있으므로 버킷 단위로 준다(4단계에서 실제 동작 확인) |
| `SendAnalysisRequest` | `sqs:SendMessage`, `sqs:GetQueueUrl` | `golf-analysis-request` ARN | |
| `ConsumeResultEvents` | `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility`, `sqs:GetQueueAttributes`, `sqs:GetQueueUrl` | `golf-analysis-result-events` ARN | |
| `ReadBackendParams` | `ssm:GetParameter`, `ssm:GetParameters`, `ssm:GetParametersByPath` | `arn:aws:ssm:{region}:{acct}:parameter/golf/prod/backend/*` | `aws/ssm` 관리형 키라 `kms:Decrypt` 불필요 |
| `ReadDeployArtifacts` | `s3:GetObject` | `arn:aws:s3:::golf-artifacts-{acct}/backend/*` | 배포 스크립트 |
| (관리형 정책) | `AmazonSSMManagedInstanceCore` | — | Session Manager, Run Command |

- 0.3.0: `ReferencesRead`(`{media}/references/*` GetObject)는 **보류(004)로 1차 IAM에서 제거**했다. 백엔드는 `references/`에 접근하지 않는다.
- baseline 검증: 백엔드는 `results/{baselineAnalysisId}/pose.json`에 `HeadObject`를 보내 존재만 확인한다(`ResultsRead`). 없는 객체는 `MediaList` 덕분에 403이 아닌 404로 와서 `422 BASELINE_POSE_UNAVAILABLE`로 구분된다. 키 자체는 규칙(`results/{id}/pose.json`)으로 만들어 SQS 메시지 `baseline.key`에 넣는다.

### 5.2 Lambda 실행 역할 `golf-analyzer-role`

| Sid | Action | Resource | 비고 |
|---|---|---|---|
| `ConsumeAnalysisRequest` | `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility`, `sqs:GetQueueAttributes` | `golf-analysis-request` ARN | 이벤트 소스 매핑이 사용 |
| `ReadInputs` | `s3:GetObject` | `{media}/uploads/*` | 사용자 영상 |
| `ReadBaselinePose` | `s3:GetObject` | `{media}/results/*/pose.json` | 0.3.0 추가. 요청에 `baseline`이 있을 때 이전 분석의 포즈 시퀀스 읽기(004 D4). `results/*`의 다른 파일은 읽지 않는다 |
| `WriteResults` | `s3:PutObject` | `{media}/results/*` | `pose.json` → `detail.json` → `result.json`(성공), `error.json`(처리된 실패) |
| `MediaList` | `s3:ListBucket` | `{media}` | 조건 없음(5.1과 같은 이유). 없는 baseline `pose.json`이 404로 와야 Lambda가 `BASELINE_NOT_FOUND`로 구분한다 |
| `Logs` | `logs:CreateLogStream`, `logs:PutLogEvents` | `arn:aws:logs:{region}:{acct}:log-group:/aws/lambda/golf-analyzer:*` | 로그 그룹은 Terraform이 미리 만든다(보존 기간 지정). `logs:CreateLogGroup`은 주지 않는다 |

- Lambda는 `results/*`에 **쓰기**만 하고(`DeleteObject` 없음), `results/` 아래에서 읽는 것은 **`results/*/pose.json`(baseline)뿐**이다. `uploads/*`는 **읽기만** 한다. `references/*` 권한은 보류(004)로 1차에서 뺐다.
- Lambda는 메시지의 `video.bucket`, `baseline.bucket`(있을 때), `output.bucket`이 `S3_MEDIA_BUCKET`과 같은지, `output.prefix`가 `results/{analysisId}/`인지 검사한다([s3-keys.md 2절](../storage/s3-keys.md#분석-요청-메시지와의-관계-outputprefix)).
- ECR 이미지 풀: ECR 리포지토리 정책에 `lambda.amazonaws.com`의 `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` 허용(조건 `aws:sourceArn` = 함수 ARN).

### 5.3 GitHub Actions 배포 역할 `golf-ci-deploy-role`

신뢰 정책: 공급자 `token.actions.githubusercontent.com`, 조건
- `token.actions.githubusercontent.com:aud` = `sts.amazonaws.com`
- `token.actions.githubusercontent.com:sub` = `repo:{GITHUB_OWNER}/{GITHUB_REPO}:ref:refs/heads/main`

| Sid | Action | Resource |
|---|---|---|
| `EcrAuth` | `ecr:GetAuthorizationToken` | `*` (리소스 지정 불가 API) |
| `EcrPush` | `ecr:BatchCheckLayerAvailability`, `ecr:InitiateLayerUpload`, `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, `ecr:PutImage`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` | `golf-analyzer` 리포지토리 ARN |
| `LambdaDeploy` | `lambda:UpdateFunctionCode`, `lambda:GetFunction`, `lambda:GetFunctionConfiguration` | `golf-analyzer` 함수 ARN |
| `WebDeploy` | `s3:PutObject`, `s3:DeleteObject`, `s3:ListBucket` | `golf-web-{acct}` 및 `/*` |
| `CdnInvalidate` | `cloudfront:CreateInvalidation` | 웹 배포 ARN |
| `ArtifactUpload` | `s3:PutObject` | `golf-artifacts-{acct}/backend/*` |
| `Ec2Deploy` | `ssm:SendCommand` | 문서 `arn:aws:ssm:{region}::document/AWS-RunShellScript` + `golf-api` 인스턴스 ARN |
| `Ec2DeployStatus` | `ssm:GetCommandInvocation` | `*` |

- Terraform `apply`는 CI에서 하지 않는다. PM이 로컬에서 관리자 권한으로 실행한다. CI 역할은 IAM·VPC·RDS를 바꿀 수 없다.
- EC2가 정지된 동안 백엔드 배포 워크플로는 실패한다(Run Command 대상 없음). 개발 모드에서는 EC2를 켠 뒤 배포한다.

### 5.4 EventBridge Scheduler 역할 `golf-scheduler-role`

| Sid | Action | Resource |
|---|---|---|
| `StopApi` | `ec2:StopInstances` | `golf-api` 인스턴스 ARN |
| `StopDb` | `rds:StopDBInstance` | `golf-db` ARN |

신뢰 정책: `scheduler.amazonaws.com`, 조건 `aws:SourceAccount` = `{acct}`. 시작(`StartInstances`, `StartDBInstance`)은 PM이 로컬에서 수동으로 한다.

### 5.5 PM 로컬 작업
- (보류 004) 프로 기준 시퀀스 배치(`references/*` 업로드)는 1차에서 하지 않는다. 재도입 시 PM 자격 증명으로 올리고 별도 역할은 만들지 않는다.
- 장기 액세스 키를 만들지 말고 `aws login` 또는 IAM Identity Center(SSO)의 임시 자격 증명을 쓴다. 새 가입 방식 계정은 Identity Center가 자동으로 켜져 있다.

### 5.6 리소스 정책
- `golf-analysis-result-events` 큐 정책: `s3.amazonaws.com`의 `sqs:SendMessage` 허용, 조건 `aws:SourceArn` = `{media}`, `aws:SourceAccount` = `{acct}`.
- `golf-web` 버킷 정책: CloudFront 서비스 주체의 `s3:GetObject` 허용, 조건 `AWS:SourceArn` = 웹 배포 ARN.
- 모든 버킷: `aws:SecureTransport = false` 거부.

### 5.7 보류(004) — 프로 비교 재도입 시 되살릴 권한

| 주체 | Sid | Action | Resource | 용도 |
|---|---|---|---|---|
| EC2 `golf-api-role` | `ReferencesRead` | `s3:GetObject` | `{media}/references/*` | 프로 영상 `source.{ext}` presigned GET·`HeadObject` |
| Lambda `golf-analyzer-role` | `ReadInputs`에 추가 | `s3:GetObject` | `{media}/references/*` | 프로 기준 `pose.json` |
| PM 로컬 | — | `s3:PutObject` | `{media}/references/*` | 기준 시퀀스 배치 업로드 |

1차(0.3.0)에는 위 권한을 **만들지 않는다**(최소 권한, 백엔드 004-C4·AI CL-004-3). 재도입은 결정 004 D3를 바꾸는 PM 결정과 s3-keys.md 2·3·4절 변경을 함께 한다.

---

## 6. SQS · Lambda 설정

### 6.1 분석 요청 큐 `golf-analysis-request`

| 항목 | 값 | 이유 |
|---|---|---|
| 유형 | 표준 큐 | FIFO 불필요. 중복 수신은 멱등 처리 |
| 가시성 타임아웃 | **1800초 (30분)** | AWS 권장: 함수 타임아웃의 **6배 이상**. 300초 × 6. AI 요청(≥ 720초) 충족 |
| 메시지 보존 | 345600초 (4일) | 기본값 |
| 수신 대기 | 20초 | |
| 암호화 | SSE-SQS | 무료 |
| 재처리 정책 | DLQ `golf-analysis-request-dlq`, **maxReceiveCount = 3** | AI 요청과 같다. Lambda도 환경변수 `MAX_RECEIVE_COUNT`로 같은 값을 받는다 |
| DLQ 보존 | 1209600초 (14일) | |

- 가시성 타임아웃이나 `maxReceiveCount`를 바꾸면 백엔드 스위퍼 `APP_ANALYSIS_TIMEOUT`(≥ 가시성 타임아웃 × maxReceiveCount + 여유)도 같이 바꾼다(6.4절).

### 6.2 결과 이벤트 큐 `golf-analysis-result-events`

| 항목 | 값 | 이유 |
|---|---|---|
| 가시성 타임아웃 | 60초 | 백엔드가 S3 읽기 + DB 반영에 쓰는 시간 |
| 수신 대기 | 20초 | 백엔드 롱 폴링 |
| 메시지 보존 | 345600초 (4일) | 백엔드(EC2)가 정지돼 있어도 4일 안에 켜면 반영된다 |
| 암호화 | **SSE-SQS** | S3 이벤트 알림은 `aws/sqs` 관리형 KMS 키 큐로 보낼 수 없다 |
| 재처리 정책 | DLQ `golf-analysis-result-events-dlq`, maxReceiveCount = 5 | 백엔드 일시 오류 여유 |

### 6.3 Lambda `golf-analyzer`

| 항목 | 시작값 | 이유 |
|---|---|---|
| 패키지 형식 | 컨테이너 이미지 (ECR) | MediaPipe 네이티브 라이브러리 때문에 zip 한도(250MB)를 넘는다 |
| 베이스 이미지 | `public.ecr.aws/lambda/python:3.12` (AI 소유) | AI 요청. 3.11 이미지는 glibc가 낮아 mediapipe 휠 설치 불가 |
| 아키텍처 | x86_64 | AI가 arm64를 검증하면 전환 가능 |
| 메모리 | **3008 MB** | 003 D5 시작값. 약 1769MB당 1 vCPU. 2단계 실측 후 조정(AI 추정 2048MB도 후보) |
| 타임아웃 | **300초** | 003 D5 시작값. 15초 영상 = 30fps 샘플링 최대 약 450프레임(AI). 바뀌면 6.1 가시성 타임아웃과 6.4 스위퍼 값을 같이 바꾼다 |
| 임시 스토리지(`/tmp`) | **1024 MB** | 200 MiB 영상 + 중간 파일. 512MB 초과분 요금은 분석당 $0.0001 미만 |
| VPC | 연결 안 함 | NAT·엔드포인트 불필요 ([001](../../docs/decisions/001-analysis-result-delivery.md)) |
| 이벤트 소스 매핑 | 배치 크기 **1**, 배치 윈도 0, **최대 동시성 `ScalingConfig.MaximumConcurrency` = 2** | 비용 폭주 방지. 제한에 걸린 메시지는 수신되지 않고 큐에 남으므로 수신 횟수가 늘지 않는다 |
| 예약 동시성 | 설정하지 않음 | 신규 계정은 계정 동시성 한도가 낮아(10) 예약 동시성을 설정하지 못할 수 있다 |
| 로그 형식 | JSON, 보존 14일 | |

**비용 감각**: 3008MB(2.94GB) × 90초 ≈ 264 GB-초/분석. 상시 무료 400,000 GB-초/월이면 월 약 1,500건까지 무료다.

### 6.4 타임아웃 정합성 (스위퍼 시간 근거)

처리 못 한 실패(크래시·메모리 초과)는 결과 파일이 생기지 않으므로 백엔드 스위퍼만이 `FAILED`로 바꿀 수 있다. 스위퍼는 SQS가 메시지를 DLQ로 보내기 전에 정상 재시도 중인 분석을 실패시키지 않도록, 재시도가 모두 끝날 수 있는 시각보다 길게 잡는다.

| 기호 | 값 |
|---|---|
| T (Lambda 타임아웃) | 300초 |
| V (요청 큐 가시성 타임아웃) | 1800초 |
| N (maxReceiveCount) | 3 |
| 마지막 시도의 가장 늦은 종료 | (N − 1) × V + T = 2 × 1800 + 300 = 3900초 (65분) |
| 메시지가 DLQ로 가는 가장 늦은 시각 | N × V = 3 × 1800 = 5400초 (90분) |
| 스위퍼 기준 `APP_ANALYSIS_TIMEOUT` | **`PT120M`** (120분 = N × V 90분 + 큐 대기·이벤트 전달·스위퍼 주기 여유 30분) |

- 기준 시각은 분석 요청 발행 시각(`published_at`, `PROCESSING` 진입)이다.
- 값은 **120분**으로 통일한다(0.2.1). 0.2.0의 `PT90M`(65분 + 25분)보다 보수적인 백엔드 근거(N × V)를 따른다.
- **결과 우선순위 규칙**: `result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시. 그래서 스위퍼가 먼저 `FAILED`(`ANALYSIS_TIMEOUT`)로 바꿔도 늦게 성공한 결과는 버려지지 않는다. 스위퍼 시간은 "사용자가 분석중을 얼마나 오래 보는가"만 좌우한다.
- AI가 약속한 동작(마지막 시도에서 `retryable: true` `error.json`, 남은 시간 10초 미만이면 `PROCESSING_TIMEOUT` `error.json`) 덕분에 대부분의 실패는 결과 파일로 온다. 스위퍼는 크래시 대비 안전장치다.
- 2단계 실측 후 T를 줄이면 V = 6T, 스위퍼 ≥ N × V + 30분으로 다시 계산한다. 예: T = 120초 → V = 720초 → 스위퍼 ≈ `PT66M`.
- (해결) 백엔드 초안의 20분은 0.2.0에서 120분으로 고쳐졌고, 0.2.1에서 이 문서·erd.md·openapi.yaml이 이름 `APP_ANALYSIS_TIMEOUT`, 값 `PT120M`으로 일치한다.

---

## 7. 환경변수 (값 제외)

### 7.1 백엔드 (EC2, Spring Boot)

systemd 서비스가 `/etc/golf/backend.env`(권한 600, root 소유)를 `EnvironmentFile`로 읽는다. 이 파일은 배포 스크립트가 SSM Parameter Store에서 값을 받아 만든다. 비밀값은 SSM SecureString에만 있고 레포·AMI·user_data에 넣지 않는다. 이름은 백엔드 요청(`APP_` 접두사)을 따른다.

| 이름 | 의미 (기본값) | SSM 파라미터 | 비밀 |
|---|---|---|---|
| `SPRING_PROFILES_ACTIVE` | `prod` | — | |
| `AWS_REGION` | `aws_region` 값 | — | |
| `SERVER_PORT` | `8080` | — | |
| `DB_URL` | `jdbc:postgresql://{endpoint}:5432/golf` | `/golf/prod/backend/db-url` | |
| `DB_USERNAME` | DB 사용자 | `/golf/prod/backend/db-username` | |
| `DB_PASSWORD` | DB 비밀번호 | `/golf/prod/backend/db-password` | ✔ SecureString |
| `APP_API_KEY` | 프론트 → 백엔드 고정 API 키(`X-API-Key`) | `/golf/prod/backend/api-key` | ✔ SecureString |
| `APP_ORIGIN_VERIFY_SECRET` | CloudFront가 붙이는 `X-Origin-Verify` 값 | `/golf/prod/backend/origin-verify-secret` | ✔ SecureString |
| `APP_S3_BUCKET` | 미디어 버킷 이름 | `/golf/prod/backend/s3-media-bucket` | |
| `APP_S3_PRESIGN_PUT_TTL` | 업로드 URL 만료 (`PT15M`) | — | |
| `APP_S3_PRESIGN_VIDEO_GET_TTL` | 내 영상 URL 만료 (`PT1H`) | — | |
| `APP_S3_PRESIGN_RESULT_GET_TTL` | `detail.json` URL 만료 (`PT10M`) | — | |
| `APP_UPLOAD_MAX_BYTES` | 업로드 최대 크기 (`209715200`) | — | |
| `APP_SQS_ANALYSIS_REQUEST_QUEUE_URL` | 분석 요청 큐 URL | `/golf/prod/backend/sqs-analysis-request-url` | |
| `APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL` | 결과 이벤트 큐 URL | `/golf/prod/backend/sqs-analysis-result-events-url` | |
| `APP_ANALYSIS_TIMEOUT` | 스위퍼 기준 (ISO-8601, `PT120M`, 6.4절) | — | |
| `APP_CORS_ALLOWED_ORIGINS` | 로컬 개발용 허용 출처. 운영은 같은 출처라 **비움** | — | |
| `JAVA_TOOL_OPTIONS` | `-Xms256m -Xmx384m -XX:+UseSerialGC -XX:MaxMetaspaceSize=128m` (백엔드 제안) | — | |

AWS 자격 증명 환경변수는 **설정하지 않는다.** SDK 기본 체인이 EC2 인스턴스 역할을 쓴다. 기간 값은 Spring `Duration` 바인딩을 위해 ISO-8601로 통일했다.

### 7.2 Lambda (`golf-analyzer`)

| 이름 | 값 | 의미 |
|---|---|---|
| `S3_MEDIA_BUCKET` | 미디어 버킷 이름 | 메시지의 `bucket` 일치 검사용. 결과 위치는 메시지 `output.prefix`를 따른다 |
| `MAX_VIDEO_BYTES` | `209715200` | 영상 최대 크기(200 MiB) |
| `MAX_VIDEO_SECONDS` | `15` | 영상 최대 길이(초). 초과 시 `VIDEO_TOO_LONG` |
| `MAX_RECEIVE_COUNT` | `3` | 6.1 redrive `maxReceiveCount`와 같은 값. Terraform에서 같은 변수로 넣어 어긋나지 않게 한다 |
| `LOG_LEVEL` | `INFO` | |

`AWS_REGION` 등 Lambda 예약 변수는 설정하지 않는다. 모델 경로 등 이미지 내부 설정은 AI가 Dockerfile에서 정한다.

### 7.3 프론트 (빌드 시점)

| 이름 | 의미 |
|---|---|
| `VITE_API_BASE_URL` | 운영 `/api/v1` (CloudFront 같은 출처), 로컬 `http://localhost:8080/api/v1` |

### 7.4 GitHub Actions (리포지토리 Variables, 비밀 아님)

| 이름 | 의미 |
|---|---|
| `AWS_REGION` | `aws_region` 값 |
| `AWS_DEPLOY_ROLE_ARN` | `golf-ci-deploy-role` ARN |
| `ECR_REPOSITORY` | `golf-analyzer` |
| `LAMBDA_FUNCTION_NAME` | `golf-analyzer` |
| `WEB_BUCKET` | `golf-web-{accountId}` |
| `CLOUDFRONT_DISTRIBUTION_ID` | 웹 배포 ID |
| `ARTIFACTS_BUCKET` | `golf-artifacts-{accountId}` |
| `EC2_INSTANCE_ID` | `golf-api` 인스턴스 ID |

OIDC를 쓰므로 GitHub Secrets에 AWS 키를 저장하지 않는다.

---

## 8. 로그 보존

| 로그 | 위치 | 보존 |
|---|---|---|
| Lambda | CloudWatch `/aws/lambda/golf-analyzer` | **14일** |
| 백엔드 | EC2 journald, `SystemMaxUse=200M` | 디스크 한도 내 |
| RDS, CloudFront 접근 로그, VPC Flow Logs | 끔 | — |

- 백엔드 로그를 CloudWatch로 보내지 않는다(에이전트가 t3.micro 메모리를 쓰고 무료 수집 5GB를 잡아먹는다).
- Lambda는 프레임마다 로그를 찍지 않는다(단계별 1줄 JSON).

---

## 9. 알람과 비용 알림

### CloudWatch 알람 (상시 무료 10개 중 3개) → SNS `golf-alerts` → 이메일

| 알람 | 지표 | 조건 |
|---|---|---|
| `golf-analysis-request-dlq-not-empty` | `ApproximateNumberOfMessagesVisible` (request DLQ) | ≥ 1, 5분 |
| `golf-result-events-dlq-not-empty` | `ApproximateNumberOfMessagesVisible` (result-events DLQ) | ≥ 1, 5분 |
| `golf-analyzer-errors` | Lambda `Errors` | ≥ 1, 5분 합계 |

### AWS Budgets (모두 알림만, 무료)

| 예산 | 기간 | 금액 | 비용 기준 | 알림 |
|---|---|---|---|---|
| `golf-credit-burn` | **사용자 지정 기간**: 설정일 ~ 크레딧 만료일 | 설정 시점 크레딧 잔액(예: $200) | **크레딧 차감 전**(요금 유형에서 "크레딧" 제외) | 실제 **25 / 50 / 75 / 90%**, 예측 100% |
| `golf-monthly-gross` | 월 | 상시 모드 $40 / 개발 모드 $15 | 크레딧 차감 전 | 실제 80·100%, 예측 100% |
| `golf-net-cost` | 월 | $1 | 크레딧 반영 후(실제 청구액) | 실제 100% |

- 세부 근거, 무료/유료 플랜 차이, 크레딧 소진 예상, 운영 모드, teardown 체크리스트는 [infra/docs/free-tier-budget.md](../../infra/docs/free-tier-budget.md).
- 새 가입 방식 계정을 유료 플랜으로 바꾼 경우 spend limit을 추가로 둘 수 있다(같은 문서 6절). spend limit의 "유휴 리소스 일시 중지"는 켜지 않는다(이 EC2는 CPU 5% 미만이 흔해 유휴로 판정될 수 있다).

---

## 10. 쓰지 않는 것 (과설계 방지)

| 쓰지 않음 | 이유 / 대체 |
|---|---|
| NAT Gateway | 월 약 $43 |
| ALB | 월 약 $16~20 + 퍼블릭 IPv4 2개 이상. CloudFront가 앞단 |
| Multi-AZ RDS, Auto Scaling | 1인용 |
| Secrets Manager | 비밀당 월 $0.40. SSM SecureString으로 대체 |
| 고객 관리형 KMS 키 | 월 $1/키. SSE-S3, SSE-SQS로 대체 |
| Route 53 | 도메인 없이 `*.cloudfront.net`. 도메인 도입 시 호스팅 영역 월 $0.50 |
| VPC 인터페이스 엔드포인트 | 엔드포인트·AZ당 월 약 $9.5 |
| Lambda 처리 시작 알림(`status.json`) | 003 D5 |
| CloudFront 사용자 지정 오류 응답(SPA용 403/404 → `/index.html`) | 배포 전체에 걸려 `/api/*` 에러까지 HTML 200으로 바뀐다. 2.1절 CloudFront Function으로 대체 |
| 백엔드 S3 주기 폴링 | 001 채택 안 함 |
| Lambda 콜백 API(B안) 관련 환경변수 | 001에서 B안 미채택 |

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1.0 | 2026-12-01 | 초안 |
| 0.2.0 | 2026-12-21 | 003 PM 결정 반영. 0절 계정 유형·리전 추가(새 가입 방식은 시드니 고정), 리전을 변수화(D4). CloudFront `/api/*` 설정과 `X-Origin-Verify` 생성·전달·교체 절차 명시(D5). ECR 수명주기 최근 2개(D5). Lambda 시작값 3008MB/300초/`/tmp` 1024MB 유지, 15초=450프레임으로 정정, `MAX_RECEIVE_COUNT` 추가, `MAX_VIDEO_SECONDS` 20→15(D3·D5). 6.4 타임아웃 정합성 추가, 스위퍼 120분→`PT90M`(D1). 백엔드 환경변수를 `APP_` 이름으로 통일하고 `APP_API_KEY`·presign TTL 분리 추가. EC2 역할에 `references/*` 읽기 추가, `s3:ListBucket` prefix 조건 제거. RDS PostgreSQL 16, EC2 gp3 20→12GB, JVM 옵션 백엔드 제안값, EventBridge Scheduler 야간 정지·Scheduler 역할 추가. Budgets를 크레딧 소진 단계(25/50/75/90%) 중심으로 재구성 |
| 0.2.1 | 2026-12-21 | **0.2.1 정합성 조정**(오케스트레이터). 스위퍼 `APP_ANALYSIS_TIMEOUT`을 `PT90M` → **`PT120M`**으로 통일하고 6.4 근거를 N × V 기준으로 재작성, 결과 우선순위 규칙(`result.json` 항상 우선) 문장 추가, 6.1에 스위퍼 연동 한 줄. SPA 라우팅을 배포 단위 사용자 지정 오류 응답(403/404 → `/index.html`)에서 기본 동작 전용 CloudFront Function `golf-spa-rewrite`(viewer request)로 교체(함수 코드 포함), 10절에 미사용 명시. `X-API-Key` 전달 확인 대상을 GET·POST로 |
| 0.3.0 | 2026-12-24 | **결정 004 반영**(오케스트레이터 대리, 백엔드 004-C1·C3·C4, AI CL-004-1·3·4). Lambda에 `ReadBaselinePose`(`s3:GetObject` on `{media}/results/*/pose.json`) 추가, `ReadInputs`에서 `references/*` 제거, Lambda 읽기 범위 문구와 메시지 검사(`reference.bucket` → `baseline.bucket`) 갱신. EC2 `ReferencesRead` 제거, `ResultsRead`가 baseline `pose.json` `HeadObject`를 포함함을 명시(`HeadObject`는 `s3:GetObject`로 충분, 404 구분은 `MediaList`). 브라우저 `references/*/source.*` presigned GET 제거, PM `references/` 업로드 보류. 보류 권한 목록 5.7 신설. 구성도·요청 흐름에 `pose.json` → `detail.json` → `result.json` 쓰기 순서와 baseline 읽기 반영, Lambda 설명을 규칙 기반 진단으로. `APP_S3_PRESIGN_VIDEO_GET_TTL` 설명에서 기준 영상 제거. 결과 큐 이벤트(`result.json`·`error.json`)는 변경 없음 |
