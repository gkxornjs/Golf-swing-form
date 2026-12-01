```
status: draft
owner: cloud
version: 0.1.0
```

# 인프라 구성도·권한·환경변수

이 문서는 AWS에 무엇을 어떻게 만드는지, 각 컴포넌트가 어떤 권한과 환경변수를 받는지 정한다. 백엔드·AI 코드는 여기 적힌 환경변수 이름과 권한만 가정한다.

- 리전: `ap-northeast-2` (서울), 환경: `prod` 하나 (1인용, 스테이징 없음)
- 리소스 이름 접두사: `golf`
- 전제 결정: [001 결과 반영 방식](../../docs/decisions/001-analysis-result-delivery.md) 권장안 A, [002 인프라 선택](../../docs/decisions/002-infra-choices.md) 권장안 (둘 다 `proposed` — PM이 바꾸면 이 문서도 갱신)
- S3 키 규칙: [contracts/storage/s3-keys.md](../storage/s3-keys.md)

---

## 1. 구성도

```mermaid
flowchart LR
    user([브라우저])

    subgraph edge[CloudFront 배포 1개]
        cf_web["기본 경로 /*"]
        cf_api["/api/*"]
    end

    subgraph vpc[VPC 10.20.0.0/16 · NAT 없음]
        subgraph pub[퍼블릭 서브넷]
            ec2["EC2 t3.micro<br/>Spring Boot :8080<br/>(jar + systemd)"]
        end
        subgraph priv[프라이빗 서브넷 · 인터넷 경로 없음]
            rds[("RDS PostgreSQL<br/>db.t4g.micro · Single-AZ")]
        end
    end

    s3web[("S3 golf-web")]
    s3media[("S3 golf-media<br/>uploads/ references/ results/")]
    sqsreq["SQS golf-analysis-request"]
    dlqreq["SQS golf-analysis-request-dlq"]
    sqsres["SQS golf-analysis-result-events"]
    dlqres["SQS golf-analysis-result-events-dlq"]
    lambda["Lambda golf-analyzer<br/>컨테이너 이미지 · VPC 밖"]
    ecr[("ECR golf-analyzer")]
    ssm[("SSM Parameter Store")]

    user --> cf_web --> s3web
    user --> cf_api --> ec2
    user -- "presigned PUT/GET" --> s3media
    ec2 --> rds
    ec2 -- "presign 발급 / HeadObject / 결과 읽기" --> s3media
    ec2 -- "SendMessage" --> sqsreq
    sqsreq -- "이벤트 소스 매핑<br/>batch 1, 최대 동시성 2" --> lambda
    sqsreq -. "3회 실패" .-> dlqreq
    lambda -- "영상·기준 읽기 / 결과 쓰기" --> s3media
    s3media -- "results/*/result.json, error.json<br/>ObjectCreated 이벤트" --> sqsres
    sqsres -. "3회 실패" .-> dlqres
    ec2 -- "롱 폴링" --> sqsres
    ecr -. 이미지 .-> lambda
    ssm -. "배포 시 DB 비밀번호 등" .-> ec2
```

### 요청 흐름
1. 브라우저가 CloudFront에서 React 앱을 받는다. API 호출은 같은 도메인의 `/api/*`로 보내고, CloudFront가 EC2:8080으로 전달한다(같은 출처라 API에 CORS가 필요 없다).
2. 브라우저가 백엔드에서 presigned PUT URL을 받아 `golf-media/uploads/...`에 영상을 직접 올린다.
3. 업로드 완료 API를 받은 백엔드가 `HeadObject`로 확인한 뒤 `golf-analysis-request`에 메시지를 발행한다.
4. Lambda가 메시지를 받아 영상과 기준 시퀀스를 읽고, `results/{analysisId}/result.json`(실패 시 `error.json`)을 쓴다.
5. S3 이벤트가 `golf-analysis-result-events`로 들어가고, 백엔드가 롱 폴링으로 받아 RDS에 반영한다.
6. 프론트는 상태 조회 API를 폴링해 결과를 표시한다.

---

## 2. 컴포넌트

| 컴포넌트 | 이름 | 사양 | 설명 |
|---|---|---|---|
| CloudFront | (배포 1개) | 가격 등급 `PriceClass_200`(아시아 포함), 기본 인증서(`*.cloudfront.net`) | `/*` → `golf-web`(OAC), `/api/*` → EC2 퍼블릭 DNS:8080 (HTTP, 캐시 비활성화) |
| S3 | `golf-web-{accountId}` | 퍼블릭 차단, SSE-S3 | React 빌드 결과. SPA 라우팅을 위해 CloudFront 사용자 지정 오류 응답 403/404 → `/index.html`(200) |
| S3 | `golf-media-{accountId}` | 퍼블릭 차단, SSE-S3, CORS, 수명주기 | 영상·기준 시퀀스·결과 ([s3-keys.md](../storage/s3-keys.md)) |
| S3 | `golf-artifacts-{accountId}` | 퍼블릭 차단, SSE-S3, 14일 만료 | 백엔드 jar 배포 산출물 |
| EC2 | `golf-api` | `t3.micro`, Amazon Linux 2023, gp3 20GB, IMDSv2 필수, 키 페어 없음 | Spring Boot jar를 systemd로 실행. 접속은 SSM Session Manager만 사용(SSH 포트 열지 않음) |
| Elastic IP | `golf-api-eip` | 1개 | EC2 재시작 시 퍼블릭 DNS가 바뀌어 CloudFront 오리진이 깨지는 것을 막는다 |
| RDS | `golf-db` | PostgreSQL(RDS 지원 최신 메이저), `db.t4g.micro`, gp2 20GB, Single-AZ | 아래 RDS 설정 참고 |
| SQS | `golf-analysis-request` (+`-dlq`) | 표준 큐, SSE-SQS | 분석 요청. 백엔드 → Lambda |
| SQS | `golf-analysis-result-events` (+`-dlq`) | 표준 큐, SSE-SQS | S3 결과 생성 이벤트. S3 → 백엔드 |
| Lambda | `golf-analyzer` | 컨테이너 이미지, x86_64, VPC 밖 | 포즈 추출·DTW 비교. 6절 참고 |
| ECR | `golf-analyzer` | 프라이빗, 태그 불변(IMMUTABLE), 푸시 시 스캔 끔 | Lambda 이미지. 수명주기: 최근 이미지 3개만 보관 |
| SSM Parameter Store | `/golf/prod/...` | Standard 등급, SecureString(`aws/ssm` 키) | DB 비밀번호 등 비밀값 |
| CloudWatch Logs | `/aws/lambda/golf-analyzer` | 보존 14일 | 8절 참고 |
| SNS | `golf-alerts` | 이메일 구독 1개 | CloudWatch 알람 알림 |
| AWS Budgets | `golf-monthly` 등 | — | 9절 참고 |
| IAM OIDC 공급자 | `token.actions.githubusercontent.com` | — | GitHub Actions가 장기 키 없이 역할을 맡는다 |

### RDS 설정 (프리티어·비용 방지)

| 항목 | 값 | 이유 |
|---|---|---|
| Multi-AZ | **끔** | 프리티어는 Single-AZ만. 켜면 비용 2배 |
| 퍼블릭 액세스 | **끔** (`publicly_accessible = false`) | 퍼블릭 IPv4 요금과 노출 방지 |
| 스토리지 | gp2 20GB, **자동 확장 끔** (`max_allocated_storage` 미설정) | 프리티어 20GB를 넘지 않게 |
| 백업 보존 | 1일 | 자동 백업은 DB 크기만큼 무료. 길게 둘 필요 없음 |
| Performance Insights | 끔 | |
| 향상된 모니터링 | 끔 (`monitoring_interval = 0`) | CloudWatch Logs 요금 발생 방지 |
| 로그 내보내기 | 끔 | 같은 이유 |
| 삭제 보호 | 켬 | 실수 삭제 방지. teardown 때만 끈다 |
| 엔진 버전 | RDS가 지원하는 최신 PostgreSQL 메이저 | 표준 지원이 끝난 버전은 **RDS Extended Support 요금**이 자동 부과된다 |
| 마스터 비밀번호 | `manage_master_user_password = false`, 비밀번호는 SSM SecureString | Secrets Manager는 비밀 1개당 월 $0.40 유료 |

---

## 3. 네트워크

### VPC와 서브넷

| 이름 | CIDR | AZ | 라우팅 | 용도 |
|---|---|---|---|---|
| `golf-vpc` | `10.20.0.0/16` | — | — | |
| `golf-public-a` | `10.20.0.0/24` | ap-northeast-2a | `0.0.0.0/0` → 인터넷 게이트웨이 | EC2 |
| `golf-public-c` | `10.20.1.0/24` | ap-northeast-2c | `0.0.0.0/0` → 인터넷 게이트웨이 | 예비 (현재 비어 있음) |
| `golf-private-a` | `10.20.10.0/24` | ap-northeast-2a | VPC 내부만 | RDS |
| `golf-private-c` | `10.20.11.0/24` | ap-northeast-2c | VPC 내부만 | RDS 서브넷 그룹 요건(2개 AZ) 충족용 |

- **NAT Gateway를 만들지 않는다.** 프라이빗 서브넷에는 RDS만 있고 RDS는 외부로 나갈 일이 없다. NAT Gateway는 서울 기준 시간당 약 $0.059(월 약 $43) + 처리 GB당 약 $0.059다.
- **VPC 엔드포인트도 만들지 않는다.** Lambda는 VPC 밖이고, EC2는 퍼블릭 서브넷에서 인터넷 게이트웨이로 S3·SQS·SSM에 접근한다(같은 리전 S3 전송은 무료).
- RDS는 서브넷 그룹 요건 때문에 2개 AZ에 서브넷이 필요하지만, Single-AZ이므로 인스턴스는 하나만 뜬다.
- IPv6는 쓰지 않는다.

### 보안 그룹

| 이름 | 방향 | 프로토콜/포트 | 출발지/목적지 | 이유 |
|---|---|---|---|---|
| `golf-api-sg` (EC2) | 인바운드 | TCP 8080 | 관리형 접두사 목록 `com.amazonaws.global.cloudfront.origin-facing` | CloudFront에서 오는 요청만 받는다 |
| `golf-api-sg` | 인바운드 | TCP 22 | **없음** | SSH 대신 SSM Session Manager 사용 |
| `golf-api-sg` | 아웃바운드 | 전체 | `0.0.0.0/0` | AWS API, 패키지 설치 |
| `golf-db-sg` (RDS) | 인바운드 | TCP 5432 | `golf-api-sg` | EC2에서만 DB 접속 |
| `golf-db-sg` | 아웃바운드 | 없음 | — | |

- CloudFront 접두사 목록은 보안 그룹 규칙 할당량을 약 55개 차지한다(기본 한도 60). `golf-api-sg`에 다른 인바운드 규칙을 추가하지 않는다.
- 접두사 목록만으로는 "다른 사람의 CloudFront 배포"에서 오는 요청을 막지 못한다. 그래서 CloudFront가 오리진 요청에 비밀 헤더 `X-Origin-Verify: {ORIGIN_VERIFY_SECRET}`을 붙이고, 백엔드는 이 헤더가 맞지 않는 요청을 403으로 거부한다(백엔드 요청 사항).
- CloudFront → EC2 구간은 HTTP다. 이 구간도 인터넷을 지나므로 평문이다. 1인 포트폴리오 범위에서 수용하고, 도메인을 사면 HTTPS 오리진으로 올린다([002](../../docs/decisions/002-infra-choices.md) 참고).
- PM이 로컬에서 RDS에 붙어야 하면 SSM 포트 포워딩(`AWS-StartPortForwardingSessionToRemoteHost`)으로 EC2를 경유한다. 보안 그룹을 열지 않는다.

---

## 4. 데이터 흐름별 권한 요약

| 누가 | 무엇을 | 대상 |
|---|---|---|
| 브라우저 | presigned PUT/GET | `golf-media/uploads/*` |
| EC2 (백엔드) | presign 발급, HeadObject, 결과 읽기, 삭제 | `golf-media/uploads/*`, `golf-media/results/*` |
| EC2 (백엔드) | 메시지 발행 | `golf-analysis-request` |
| EC2 (백엔드) | 메시지 수신·삭제 | `golf-analysis-result-events` |
| EC2 (백엔드) | 비밀값 읽기 | SSM `/golf/prod/backend/*` |
| EC2 (배포 스크립트) | jar 다운로드 | `golf-artifacts/backend/*` |
| Lambda | 메시지 수신·삭제 (이벤트 소스 매핑) | `golf-analysis-request` |
| Lambda | 영상·기준 읽기 | `golf-media/uploads/*`, `golf-media/references/*` |
| Lambda | 결과 쓰기 | `golf-media/results/*` |
| S3 서비스 | 이벤트 발행 | `golf-analysis-result-events` (큐 정책) |
| GitHub Actions | 이미지 푸시, Lambda 갱신, 웹 배포, jar 업로드, EC2 배포 명령 | 5.3절 |
| PM (로컬) | 기준 시퀀스 업로드 | `golf-media/references/*` |

---

## 5. IAM 권한 (최소 권한)

아래 `{media}` = `arn:aws:s3:::golf-media-{accountId}`, `{acct}` = 계정 ID, 리전 = `ap-northeast-2`.

### 5.1 EC2 인스턴스 역할 `golf-api-role`

| Sid | Action | Resource | 조건/비고 |
|---|---|---|---|
| `UploadsPresignAndHead` | `s3:PutObject`, `s3:GetObject` | `{media}/uploads/*` | presigned PUT/GET은 이 권한으로 실행된다. `HeadObject`는 `s3:GetObject` 권한을 쓴다 |
| `ResultsRead` | `s3:GetObject` | `{media}/results/*` | 결과 JSON 읽기 |
| `UserDataDelete` | `s3:DeleteObject` | `{media}/uploads/*`, `{media}/results/*` | 사용자 영상·결과 삭제 기능 |
| `MediaListForClear404` | `s3:ListBucket` | `{media}` | `s3:prefix` 조건 `uploads/*`, `results/*`. 없는 객체에 403 대신 404를 받기 위함 |
| `SendAnalysisRequest` | `sqs:SendMessage`, `sqs:GetQueueUrl` | `golf-analysis-request` ARN | |
| `ConsumeResultEvents` | `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility`, `sqs:GetQueueAttributes`, `sqs:GetQueueUrl` | `golf-analysis-result-events` ARN | |
| `ReadBackendParams` | `ssm:GetParameter`, `ssm:GetParameters`, `ssm:GetParametersByPath` | `arn:aws:ssm:ap-northeast-2:{acct}:parameter/golf/prod/backend/*` | `aws/ssm` AWS 관리형 키는 키 정책이 SSM 경유 복호화를 허용하므로 `kms:Decrypt` 불필요 |
| `ReadDeployArtifacts` | `s3:GetObject` | `arn:aws:s3:::golf-artifacts-{acct}/backend/*` | 배포 스크립트용 |
| (관리형 정책) | `AmazonSSMManagedInstanceCore` | — | Session Manager 접속, Run Command 배포 |

EC2에는 `references/*` 권한이 없다. 기준 시퀀스 키는 DB에 저장된 값을 그대로 SQS 메시지에 넣기만 한다.

### 5.2 Lambda 실행 역할 `golf-analyzer-role`

| Sid | Action | Resource | 비고 |
|---|---|---|---|
| `ConsumeAnalysisRequest` | `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility`, `sqs:GetQueueAttributes` | `golf-analysis-request` ARN | 이벤트 소스 매핑이 사용 |
| `ReadInputs` | `s3:GetObject` | `{media}/uploads/*`, `{media}/references/*` | |
| `WriteResults` | `s3:PutObject` | `{media}/results/*` | |
| `MediaListForClear404` | `s3:ListBucket` | `{media}` | `s3:prefix` 조건 `uploads/*`, `references/*` |
| `Logs` | `logs:CreateLogStream`, `logs:PutLogEvents` | `arn:aws:logs:ap-northeast-2:{acct}:log-group:/aws/lambda/golf-analyzer:*` | 로그 그룹은 Terraform이 미리 만든다(보존 기간 지정 위해). `logs:CreateLogGroup`은 주지 않는다 |

- Lambda는 `results/*`를 **쓸 수만** 있고, `uploads/*`·`references/*`는 **읽을 수만** 있다.
- Lambda는 메시지의 `video.bucket`, `reference.bucket`이 환경변수 `S3_MEDIA_BUCKET`과 같은지 검사하고 다르면 처리하지 않는다(IAM으로도 막히지만 오류 메시지를 명확히 하기 위함).
- ECR 이미지 풀 권한: 같은 계정 ECR은 Lambda 서비스가 리포지토리 정책으로 가져간다. Terraform에서 ECR 리포지토리 정책에 `lambda.amazonaws.com`의 `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`를 허용(조건 `aws:sourceArn` = 함수 ARN)한다.

### 5.3 GitHub Actions 배포 역할 `golf-ci-deploy-role`

신뢰 정책: 공급자 `token.actions.githubusercontent.com`, 조건
- `token.actions.githubusercontent.com:aud` = `sts.amazonaws.com`
- `token.actions.githubusercontent.com:sub` = `repo:{GITHUB_OWNER}/{GITHUB_REPO}:ref:refs/heads/main`

(`main` 브랜치 워크플로만 배포 가능. PR 워크플로는 이 역할을 못 맡는다.)

| Sid | Action | Resource |
|---|---|---|
| `EcrAuth` | `ecr:GetAuthorizationToken` | `*` (리소스 지정 불가 API) |
| `EcrPush` | `ecr:BatchCheckLayerAvailability`, `ecr:InitiateLayerUpload`, `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, `ecr:PutImage`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` | `golf-analyzer` 리포지토리 ARN |
| `LambdaDeploy` | `lambda:UpdateFunctionCode`, `lambda:GetFunction`, `lambda:GetFunctionConfiguration` | `golf-analyzer` 함수 ARN |
| `WebDeploy` | `s3:PutObject`, `s3:DeleteObject`, `s3:ListBucket` | `golf-web-{acct}` 및 `/*` |
| `CdnInvalidate` | `cloudfront:CreateInvalidation` | 웹 배포 ARN |
| `ArtifactUpload` | `s3:PutObject` | `golf-artifacts-{acct}/backend/*` |
| `Ec2Deploy` | `ssm:SendCommand` | 문서 `arn:aws:ssm:ap-northeast-2::document/AWS-RunShellScript` + 인스턴스 ARN(`golf-api`) |
| `Ec2DeployStatus` | `ssm:GetCommandInvocation` | `*` |

- Terraform `apply`는 CI에서 하지 않는다. PM이 로컬에서 관리자 권한(MFA)으로 실행한다.
- CI 역할은 IAM·VPC·RDS를 바꿀 수 없다.

### 5.4 PM 로컬 작업
- AI 기준 시퀀스 배치는 PM 로컬에서 PM 자격 증명으로 `references/*`에 업로드한다. 별도 역할을 만들지 않는다.
- 장기 액세스 키를 만들지 말고 IAM Identity Center(SSO) 또는 `aws login`류의 임시 자격 증명을 권장한다.

### 5.5 리소스 정책
- `golf-analysis-result-events` 큐 정책: `s3.amazonaws.com`의 `sqs:SendMessage` 허용, 조건 `aws:SourceArn` = `{media}`, `aws:SourceAccount` = `{acct}`.
- `golf-web` 버킷 정책: CloudFront 서비스 주체의 `s3:GetObject` 허용, 조건 `AWS:SourceArn` = 웹 배포 ARN.
- 모든 버킷: `aws:SecureTransport = false` 거부.

---

## 6. SQS · Lambda 설정

### 6.1 분석 요청 큐 `golf-analysis-request`

| 항목 | 값 | 이유 |
|---|---|---|
| 유형 | 표준 큐 | FIFO 불필요. 중복 수신은 멱등 처리로 대응 |
| 가시성 타임아웃 | **1800초 (30분)** | AWS 권장: Lambda 타임아웃의 **6배 이상**. 300초 × 6 = 1800초. 처리 중 메시지가 다른 Lambda에 다시 보이는 것을 막는다 |
| 메시지 보존 | 345600초 (4일) | 기본값 |
| 수신 대기(롱 폴링) | 20초 | 빈 응답 요청 수를 줄인다 |
| 암호화 | SSE-SQS | 무료 |
| 재처리 정책 | DLQ `golf-analysis-request-dlq`, **maxReceiveCount = 3** | 일시 오류는 2번 더 시도, 계속 실패하는 메시지는 DLQ로 |
| DLQ 보존 | 1209600초 (14일) | 원인 분석 기간 |

### 6.2 결과 이벤트 큐 `golf-analysis-result-events`

| 항목 | 값 | 이유 |
|---|---|---|
| 가시성 타임아웃 | 60초 | 백엔드가 S3 읽기 + DB 반영에 쓰는 시간 |
| 수신 대기 | 20초 | 백엔드 롱 폴링 |
| 암호화 | **SSE-SQS** | S3 이벤트 알림은 SSE-KMS(`aws/sqs` 관리형 키) 큐로 보낼 수 없다. SSE-SQS는 가능 |
| 재처리 정책 | DLQ `golf-analysis-result-events-dlq`, maxReceiveCount = 5 | 백엔드 일시 오류(DB 재시작 등) 여유 |

### 6.3 Lambda `golf-analyzer`

| 항목 | 권장값 | 이유 |
|---|---|---|
| 패키지 형식 | 컨테이너 이미지 (ECR) | MediaPipe·OpenCV 의존성이 zip 한도(250MB)를 넘는다. 이미지 한도는 10GB |
| 아키텍처 | x86_64 | MediaPipe 휠 호환성이 가장 확실. arm64는 AI가 검증하면 전환 가능 |
| 메모리 | **3008 MB** (잠정) | 메모리에 비례해 vCPU가 할당된다(약 1769MB당 1 vCPU). 프레임별 포즈 추정이 CPU 집약이라 2 vCPU 근처를 준다. AI 측정 후 조정 |
| 타임아웃 | **300초** (잠정) | 15초 영상(최대 900프레임) 처리 예상치 + 여유. AI 측정 후 조정, 바뀌면 가시성 타임아웃도 6배로 맞춘다 |
| 임시 스토리지(`/tmp`) | **1024 MB** | 200MB 영상 + 중간 파일. 512MB 초과분 요금은 분석당 $0.0001 미만 |
| VPC | 연결 안 함 | NAT·엔드포인트 불필요 ([001](../../docs/decisions/001-analysis-result-delivery.md)) |
| 이벤트 소스 매핑 | 배치 크기 **1**, 배치 윈도 0, **최대 동시성(`ScalingConfig.MaximumConcurrency`) = 2** | 영상 1개 = 호출 1번. 동시에 최대 2개만 처리 |
| 예약 동시성 | **설정하지 않음** (계정 한도가 1000 이상이면 2로 설정 가능) | 아래 참고 |
| 재시도 | SQS 재수신으로 처리 (Lambda 자체 비동기 재시도 아님) | |
| 로그 형식 | JSON, 로그 그룹 보존 14일 | |

**비용 폭주 방지에 대해**: 예약 동시성은 "계정의 미예약 동시성이 10 이상 남아야 한다"는 규칙이 있다. 새 계정은 동시 실행 한도가 10으로 시작하는 경우가 있어, 이때는 예약 동시성을 1이라도 설정할 수 없다. 그래서 **이벤트 소스 매핑의 최대 동시성(최솟값 2)** 으로 동시 실행을 제한한다. 이 방식은 제한에 걸린 메시지를 실패로 세지 않고 큐에 남겨 두므로 DLQ로 잘못 넘어가지도 않는다. 계정 한도는 Service Quotas 콘솔의 "Concurrent executions"에서 확인한다.

**비용 감각**: 3008MB × 90초 = 약 271 GB-초/분석. 상시 무료 400,000 GB-초/월이면 월 약 1,470건까지 무료다. 하루 수 건이면 사용률 1% 미만이다.

---

## 7. 환경변수 (값 제외)

### 7.1 백엔드 (EC2, Spring Boot)

systemd 서비스가 `/etc/golf/backend.env`(권한 600, root 소유)를 `EnvironmentFile`로 읽는다. 이 파일은 배포 스크립트가 SSM Parameter Store에서 값을 받아 만든다. 비밀값은 SSM SecureString에만 있고 레포·AMI·user_data에 넣지 않는다.

| 이름 | 의미 | SSM 파라미터 | 비밀 |
|---|---|---|---|
| `SPRING_PROFILES_ACTIVE` | 활성 프로필 (`prod`) | — | |
| `AWS_REGION` | `ap-northeast-2` | — | |
| `SERVER_PORT` | `8080` | — | |
| `DB_URL` | JDBC URL (`jdbc:postgresql://{endpoint}:5432/golf`) | `/golf/prod/backend/db-url` | |
| `DB_USERNAME` | DB 사용자 | `/golf/prod/backend/db-username` | |
| `DB_PASSWORD` | DB 비밀번호 | `/golf/prod/backend/db-password` | ✔ SecureString |
| `S3_MEDIA_BUCKET` | 미디어 버킷 이름 | `/golf/prod/backend/s3-media-bucket` | |
| `S3_PRESIGN_PUT_EXPIRES_SECONDS` | presigned PUT 만료 (`900`) | — | |
| `S3_PRESIGN_GET_EXPIRES_SECONDS` | presigned GET 만료 (`3600`) | — | |
| `UPLOAD_MAX_BYTES` | 업로드 최대 크기 (`209715200`) | — | |
| `SQS_ANALYSIS_REQUEST_QUEUE_URL` | 분석 요청 큐 URL | `/golf/prod/backend/sqs-analysis-request-url` | |
| `SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL` | 결과 이벤트 큐 URL | `/golf/prod/backend/sqs-analysis-result-events-url` | |
| `ANALYSIS_TIMEOUT_MINUTES` | PROCESSING이 이 시간을 넘으면 FAILED 처리 (`120`) | — | |
| `ORIGIN_VERIFY_SECRET` | CloudFront가 붙이는 `X-Origin-Verify` 헤더 값 | `/golf/prod/backend/origin-verify-secret` | ✔ SecureString |
| `APP_CORS_ALLOWED_ORIGINS` | 로컬 개발용 허용 출처 (운영은 같은 출처라 비움) | — | |
| `JAVA_TOOL_OPTIONS` | JVM 옵션 (`-Xms256m -Xmx512m -XX:+UseSerialGC` 권장) | — | |

AWS 자격 증명 환경변수(`AWS_ACCESS_KEY_ID` 등)는 **설정하지 않는다.** SDK 기본 자격 증명 체인이 EC2 인스턴스 역할을 자동으로 쓴다.

### 7.2 Lambda (`golf-analyzer`)

| 이름 | 의미 |
|---|---|
| `S3_MEDIA_BUCKET` | 미디어 버킷 이름. 메시지의 bucket과 일치 검사용 |
| `MAX_VIDEO_BYTES` | `209715200` |
| `MAX_VIDEO_SECONDS` | `20` (5~15초 가정 + 여유) |
| `LOG_LEVEL` | `INFO` |

`AWS_REGION`, `AWS_LAMBDA_FUNCTION_NAME` 등은 Lambda가 자동으로 넣는 예약 변수라 설정하지 않는다. 모델 파일 경로 등 이미지 내부 설정은 AI가 Dockerfile에서 정한다.

### 7.3 프론트 (빌드 시점)

| 이름 | 의미 |
|---|---|
| `VITE_API_BASE_URL` | 운영 `/api` (CloudFront 같은 출처), 로컬 `http://localhost:8080/api` |

### 7.4 GitHub Actions (리포지토리 Variables, 비밀 아님)

| 이름 | 의미 |
|---|---|
| `AWS_REGION` | `ap-northeast-2` |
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
| 백엔드 애플리케이션 | EC2 journald (`journalctl -u golf-api`), `SystemMaxUse=200M` | 디스크 용량 한도 내 |
| RDS | 내보내지 않음 | — |
| CloudFront 접근 로그 | 끔 | — |
| VPC Flow Logs | 끔 | — |

- 백엔드 로그를 CloudWatch로 보내지 않는다(CloudWatch 에이전트가 t3.micro 메모리를 쓰고, 수집량이 프리티어 5GB를 잡아먹는다). 필요해지면 그때 추가한다.
- Lambda는 프레임마다 로그를 찍지 않는다(AI 요청 사항). 분석 1건당 수 KB 수준이면 월 5GB 무료 수집 한도에 한참 못 미친다.

---

## 9. 알람과 비용 알림

### CloudWatch 알람 (상시 무료 10개 중 3개 사용) → SNS `golf-alerts` → 이메일

| 알람 | 지표 | 조건 |
|---|---|---|
| `golf-analysis-request-dlq-not-empty` | `ApproximateNumberOfMessagesVisible` (request DLQ) | ≥ 1, 5분 |
| `golf-result-events-dlq-not-empty` | `ApproximateNumberOfMessagesVisible` (result-events DLQ) | ≥ 1, 5분 |
| `golf-analyzer-errors` | Lambda `Errors` | ≥ 1, 5분 합계 |

### AWS Budgets

| 예산 | 기준 | 한도 | 알림 |
|---|---|---|---|
| `golf-net-cost` | 월 비용, **크레딧 반영 후**(실제 청구액) | $1 | 실제 100%, 예측 100% |
| `golf-gross-cost` | 월 비용, **크레딧 제외 안 함 = 크레딧 차감 전 금액**(고급 옵션 → 요금 유형에서 "크레딧" 해제) | $40 | 실제 50%·80%·100% |

- `golf-net-cost`는 "실제로 돈이 나가기 시작했다"를 알려 준다.
- `golf-gross-cost`는 크레딧을 얼마나 빨리 소모하는지 본다(신규 계정 크레딧 플랜일 때 특히 중요).
- 추가로 결제 콘솔 → 결제 기본 설정에서 **"프리 티어 사용 알림 받기"** 를 켠다.
- 세부 금액과 근거는 [infra/docs/free-tier-budget.md](../../infra/docs/free-tier-budget.md).

---

## 10. 쓰지 않는 것 (과설계 방지)

| 쓰지 않음 | 이유 / 대체 |
|---|---|
| NAT Gateway | 월 약 $43. 필요 없음 |
| ALB | 월 약 $16~20 + 퍼블릭 IPv4 2개 이상. CloudFront가 앞단 역할 |
| Multi-AZ RDS, Auto Scaling | 1인용 |
| Secrets Manager | 비밀당 월 $0.40. SSM SecureString으로 대체 |
| 고객 관리형 KMS 키 | 월 $1/키. SSE-S3, SSE-SQS로 대체 |
| Route 53 | 도메인 없이 `*.cloudfront.net` 사용. 도메인 도입 시 호스팅 영역 월 $0.50 |
| VPC 인터페이스 엔드포인트 | 서울 기준 엔드포인트·AZ당 시간당 약 $0.013(월 약 $9.5) |

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1.0 | 2026-12-01 | 초안 |
