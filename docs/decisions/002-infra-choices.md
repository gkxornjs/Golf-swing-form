# 002. 인프라 기본 선택 (IaC, DB 엔진, 프론트 호스팅, EC2 배포, CI 인증)

- status: **proposed**
- 작성: 클라우드/배포 에이전트
- 날짜: 2026-12-01
- 영향 영역: 전체 (DB 엔진은 백엔드, 배포 방식은 백엔드·AI·프론트)

## 배경

1단계에서 정해야 할 인프라 선택지 5개를 정리한다. 기준은 프리티어 우선, 1인 운영, PM이 그대로 따라 할 수 있는 단순함, 포트폴리오 설명력이다.

## 요약

| 항목 | 권장안 | 대안 |
|---|---|---|
| IaC | **Terraform** (S3 백엔드 + 네이티브 잠금) | AWS CDK |
| DB 엔진 | **PostgreSQL** (RDS 지원 최신 메이저) | MySQL 8.4 |
| 프론트 호스팅 | **S3(비공개) + CloudFront OAC**, 같은 배포에서 `/api/*` → EC2 | EC2 Nginx 함께 서빙 |
| EC2 배포 | **jar + systemd**, GitHub Actions → S3 → SSM Run Command | Docker |
| CI 인증 | **GitHub OIDC** + `main` 브랜치 한정 역할 | 장기 액세스 키 (금지) |

---

## 1. IaC: Terraform vs AWS CDK

| 관점 | Terraform | AWS CDK |
|---|---|---|
| 언어 | HCL (선언형, 읽기 쉬움) | TypeScript/Python/Java 등 |
| 사전 준비 | 바이너리 1개 + 상태 저장 버킷 | Node.js + `cdk bootstrap`(계정에 S3 버킷·ECR·IAM 역할을 추가로 만든다) |
| 계획 확인 | `terraform plan`이 리소스 단위로 명확 | `cdk diff`(CloudFormation 변경 세트) |
| 삭제 | `terraform destroy` | `cdk destroy` (스택 단위, 일부 리소스는 남음) |
| 학습·취업 | 멀티 클라우드 표준, 채용 공고 빈도 높음 | AWS 한정 |
| 비용 | 없음 (상태 버킷 수 KB) | 없음 (bootstrap 리소스 소량) |

**권장: Terraform.**
- `plan` 출력이 사람이 읽기 쉬워서 PM이 `apply` 전에 "무엇이 생기는지"를 확인하기 좋다. 프리티어를 벗어나는 리소스가 섞였는지 눈으로 확인하는 게 중요하다.
- CDK bootstrap이 만드는 추가 리소스를 관리할 필요가 없다.
- 상태 파일은 S3 버킷 `golf-tfstate-{accountId}`(버전 관리 켬)에 저장하고, Terraform 1.10 이상의 **S3 네이티브 잠금(`use_lockfile = true`)** 을 써서 DynamoDB 잠금 테이블을 만들지 않는다. 이 버킷은 Terraform으로 관리하지 않고 최초 1회 CLI로 만든다(배포 가이드에 명령 포함).
- 버전 고정: `required_version = ">= 1.10"`, AWS 프로바이더 메이저 버전 고정.

## 2. DB 엔진: PostgreSQL vs MySQL

두 엔진 모두 RDS 프리티어 대상이다(`db.t3.micro`, `db.t4g.micro`, Single-AZ). 프리티어 관점에서는 차이가 없으므로 다른 기준으로 고른다.

| 관점 | PostgreSQL | MySQL |
|---|---|---|
| 프리티어 | 대상 | 대상 |
| JSON 저장 | `jsonb` (인덱스, 연산자 풍부) | `JSON` (가능하지만 기능 적음) |
| 결과 요약 저장 | 분석 결과 요약을 `jsonb` 컬럼에 두고 필요 시 조회 | 가능 |
| Spring Data JPA | 지원 우수 | 지원 우수 |
| 로컬 개발 | Docker `postgres` 이미지, Testcontainers | 동일 |
| **버전 지원 위험** | 최신 메이저 선택 시 수년간 표준 지원 | **MySQL 8.0은 RDS 표준 지원이 2026년 7월 31일에 종료**되어 지금 8.0을 고르면 Extended Support 요금이 붙는다. 8.4를 골라야 한다 |

**권장: PostgreSQL** (RDS가 지원하는 최신 메이저 버전).
- 분석 결과 일부를 `jsonb`로 저장하는 패턴이 자연스럽다(전체 결과는 S3에 있고, 목록 화면용 요약만 DB에).
- **주의(비용)**: RDS는 메이저 버전의 표준 지원이 끝나면 **RDS Extended Support 요금을 자동으로 부과**한다(vCPU·시간당 과금이라 db.t4g.micro라도 월 수 달러 이상). 생성 시 최신 메이저를 고르고, `auto_minor_version_upgrade = true`로 둔다. 생성 직전에 [RDS 지원 버전 문서](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html)에서 표준 지원 종료일을 확인한다.
- 인스턴스: `db.t4g.micro`(Graviton) 권장. 레거시 프리티어 계정은 t3/t4g 모두 무료이고, 크레딧 계정에서는 t4g가 조금 더 싸다.

## 3. 프론트 호스팅: S3 + CloudFront vs EC2 Nginx

| 관점 | S3 + CloudFront | EC2 Nginx |
|---|---|---|
| 비용 | CloudFront 상시 무료(월 1TB 전송, 1,000만 요청), S3 저장 수 MB | EC2 추가 비용 없음(같은 인스턴스) |
| HTTPS | `*.cloudfront.net` 기본 인증서로 즉시 HTTPS | 도메인 + Let's Encrypt 필요. EC2 기본 DNS(`*.amazonaws.com`)로는 인증서 발급 불가 |
| t3.micro 메모리 | 영향 없음 | Nginx가 1GB 중 일부 사용, JVM과 경쟁 |
| 백엔드와 독립 배포 | 가능 | 함께 묶임 |
| presigned URL과의 관계 | 페이지가 HTTPS → S3 presigned URL(HTTPS)과 잘 맞음 | HTTP 페이지면 일부 브라우저 기능(카메라 등) 제한 |

**권장: S3(비공개) + CloudFront(OAC).** 그리고 **같은 CloudFront 배포에 `/api/*` 동작을 추가해 EC2:8080을 오리진으로 둔다.**
- 브라우저는 HTTPS 한 도메인만 보므로 API에 CORS가 필요 없고, HTTPS 페이지에서 HTTP API를 부르는 혼합 콘텐츠 문제도 없다.
- ALB(월 약 $16~20)나 도메인 없이 HTTPS를 얻는 가장 싼 방법이다.
- `/api/*` 동작: 관리형 캐시 정책 `CachingDisabled`, 관리형 오리진 요청 정책 `AllViewerExceptHostHeader`, 허용 메서드 전체, 오리진 사용자 지정 헤더 `X-Origin-Verify`.
- **한계(수용)**: CloudFront → EC2 구간이 HTTP다. 도메인을 사면(연 $10~15, Route 53 호스팅 영역 월 $0.50) EC2에 Let's Encrypt를 붙이고 오리진 프로토콜을 HTTPS로 바꾼다.
- **4단계 검증 항목**: 인증 방식이 `Authorization` 헤더라면 CloudFront가 오리진으로 전달하는지 실제로 확인한다(캐시 정책·오리진 요청 정책 조합에 따라 GET 요청에서 전달되지 않을 수 있다). 문제가 되면 쿠키 기반 세션 또는 사용자 지정 헤더로 바꾼다.

## 4. EC2 배포: jar + systemd vs Docker

| 관점 | jar + systemd | Docker |
|---|---|---|
| 메모리 (t3.micro 1GB) | JVM만 | Docker 데몬 + 컨테이너 런타임 추가 사용 |
| 설치 | Amazon Corretto 21 하나 | Docker 엔진, (선택) ECR 로그인 |
| 이미지 저장 | 불필요 (jar를 S3 artifacts에) | ECR 저장 용량 추가 (프리티어 500MB를 Lambda 이미지와 나눠 씀) |
| 로컬·운영 일치성 | JDK 버전만 맞추면 됨 | 높음 |
| 롤백 | 이전 jar 심볼릭 링크로 전환 | 이전 태그로 재실행 |
| 포트폴리오 | 단순 | 컨테이너 경험 어필 (Lambda 이미지로 이미 확보) |

**권장: jar + systemd.**
- 1GB 메모리에서 JVM 힙(`-Xmx512m`)을 확보하는 게 우선이다. 여기에 스왑 1GB를 추가한다(배포 가이드에 포함).
- 컨테이너 경험은 Lambda 컨테이너 이미지로 이미 보여 줄 수 있다.
- ECR 저장 용량을 Lambda 이미지에만 쓴다.

**배포 흐름 (SSH 없음):**
1. GitHub Actions가 `./gradlew bootJar` → `s3://golf-artifacts-{acct}/backend/{gitSha}.jar` 업로드
2. `aws ssm send-command`(`AWS-RunShellScript`)로 EC2에서 배포 스크립트 실행
   - SSM에서 파라미터를 읽어 `/etc/golf/backend.env` 생성(권한 600)
   - jar 다운로드 → `/opt/golf/releases/{gitSha}.jar`, `/opt/golf/current.jar` 심볼릭 링크 교체
   - `systemctl restart golf-api` → `curl -f localhost:8080/actuator/health` 확인, 실패 시 이전 jar로 되돌림
3. `aws ssm get-command-invocation`으로 결과 확인

## 5. CI 인증: GitHub OIDC

**권장: GitHub Actions OIDC로 IAM 역할을 맡는다. 장기 액세스 키를 만들지 않는다.**

- IAM OIDC 공급자 `https://token.actions.githubusercontent.com`, 대상(audience) `sts.amazonaws.com`.
- 역할 `golf-ci-deploy-role`의 신뢰 정책 조건:
  - `token.actions.githubusercontent.com:aud` = `sts.amazonaws.com`
  - `token.actions.githubusercontent.com:sub` = `repo:{GITHUB_OWNER}/{GITHUB_REPO}:ref:refs/heads/main`
- PR에서 실행되는 워크플로(테스트·빌드)는 AWS 역할을 맡지 않는다. 배포는 `main` 푸시에서만.
- 워크플로: `permissions: { id-token: write, contents: read }`, `aws-actions/configure-aws-credentials` 액션에 `role-to-assume`만 지정.
- 권한 목록은 [contracts/infra/architecture.md](../../contracts/infra/architecture.md) 5.3절.
- 이유: 키 유출 위험이 없고, 세션이 1시간 이내로 만료되며, 브랜치 단위로 배포 권한을 제한할 수 있다. 비용 없음.

## 영향
- 백엔드: PostgreSQL 기준으로 ERD·마이그레이션(Flyway 권장) 작성, `/actuator/health` 노출, `X-Origin-Verify` 검증 필터, API 경로 `/api/*`.
- 프론트: API 기본 경로를 `/api`(같은 출처)로, SPA 라우팅은 CloudFront 오류 응답으로 처리.
- AI: Lambda 이미지는 ECR `golf-analyzer`, x86_64.
