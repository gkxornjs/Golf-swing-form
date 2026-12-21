# 크레딧 기반 계정의 비용·운영 계획

- 작성: 클라우드/배포 에이전트
- 기준일: **2026-12-21** (정책·요금은 바뀔 수 있다. `apply` 전에 끝의 출처를 다시 확인한다)
- 전제: AWS 계정은 **2025-07-15 이후 생성**(크레딧 기반 프리티어) — [003 D4](../../docs/decisions/003-phase1-pm-decisions.md)
- 대상 구성: [contracts/infra/architecture.md](../../contracts/infra/architecture.md)
- 2025-07-15 이전 계정(레거시 12개월 프리티어)은 이 프로젝트에 해당하지 않으므로 [부록 A](#부록-a-레거시-12개월-프리티어-참고)로 줄였다.

---

## 요약 (PM이 먼저 볼 것)

1. 이 구성을 **24시간 켜 두면 크레딧 차감 전 월 약 $35**가 든다. 크레딧 $200이면 **약 5.7개월**, 기본 $100만 있으면 **약 2.8개월**이면 바닥난다.
2. 개발 기간에는 EC2·RDS를 밤마다 끄는 **개발 모드**(하루 평균 4시간 가동 가정)로 두면 **월 약 $12**다. 이때는 크레딧보다 **플랜 기간**(무료 6개월, 유료 전환 시 크레딧 12개월)이 먼저 끝난다.
3. **무료 플랜은 6개월이 지나거나 크레딧이 바닥나면 계정이 정지**되고, 90일 안에 유료로 바꾸지 않으면 **계정과 데이터가 영구 삭제**된다. 포트폴리오를 6개월 넘게 띄울 거라면 유료 플랜 전환이 필수다.
4. 알림은 `golf-credit-burn` 예산 하나로 **크레딧 25/50/75/90%** 사용 시점을 받는다. 90% 알림이 오면 "유료 전환 / 모드 변경 / teardown" 중 하나를 그 주에 결정한다.
5. **가입 방식을 확인해야 한다.** 2026-09-16 이후 "새 가입 방식(projects)"으로 만든 계정이면 리전이 **시드니(`ap-southeast-2`)로 고정**된다(0절).

---

## 0. PM 확인 순서 (첫 `apply` 전에)

| # | 확인할 것 | 어디서 | 기록할 값 |
|---|---|---|---|
| 1 | 계정 생성일 | 결제 및 비용 관리 콘솔 홈의 프리 티어/플랜 정보, 또는 가입 확인 메일 | `T` = 생성일 |
| 2 | 플랜 (무료 / 유료) | 결제 및 비용 관리 콘솔 홈 | 무료면 종료 예정일 = `T + 6개월`과 크레딧 소진일 중 빠른 날 |
| 3 | 크레딧 잔액과 만료일 | 결제 콘솔 → **크레딧(Credits)** 페이지 | 잔액 `C`, 만료일 |
| 4 | 가입 방식 | 콘솔 상단에 리전 선택기가 있으면 일반 가입. 없고 [AWS Settings](https://settings.aws.com)에 Project가 있으면 새 가입 방식 → Project → Additional Info의 **Region** | `aws_region` 값 |
| 5 | 획득 가능한 크레딧 활동 | 콘솔 홈 "Explore AWS"류 위젯 | 남은 활동 수 |

- `T + 6개월`, `T + 12개월`을 개인 달력에 넣는다. AWS가 크레딧 잔액 메일을 주기적으로 보내지만 날짜 알림은 직접 챙긴다.
- 현재 날짜가 2026-12-21이므로, **무료 플랜 계정이라면 `T`는 2026-06-21 이후**여야 아직 살아 있다. 그보다 앞서 만든 계정이 지금 동작한다면 이미 유료 플랜이다.

---

## 1. 무료 플랜 vs 유료 플랜

| | 무료 플랜 (Free plan) | 유료 플랜 (Paid plan) |
|---|---|---|
| 요금 | 청구 없음. 사용액은 크레딧에서만 차감 | 크레딧을 먼저 쓰고, 넘거나 크레딧이 안 되는 서비스는 일반 요금 청구 |
| 기간 | **가입 후 6개월 또는 크레딧 소진 중 빠른 쪽**. 연장 불가 | 기간 제한 없음 |
| 크레딧 만료 | 가입 후 6개월 | **가입 후 12개월** (무료 → 유료 전환 시 남은 크레딧 이어서 사용) |
| 끝나면 | **계정 정지**(리소스·데이터 접근 불가). 90일 보관 후 미전환 시 **계정과 모든 데이터 영구 삭제** | 계정 유지, 일반 요금 |
| 이용 가능 서비스 | 일부 제한(크레딧을 빠르게 소진할 서비스, Savings Plans·RI 등). 이 구성의 EC2, EBS, RDS, S3, Lambda, SQS, ECR, CloudFront, SNS, CloudWatch, SSM, Budgets, EventBridge는 새 가입 방식 무료 플랜 지원 목록에 있다 | 전부 |
| 적용 혜택 | 상시 무료(Always Free)만 | 상시 무료 + 단기 체험 |
| 비용 상한 | 플랜 자체가 상한 (넘으면 정지) | 기본은 상한 없음. 새 가입 방식이면 **spend limit** 설정 가능(6절) |
| 전환 | 콘솔 → 플랜 업그레이드. **되돌릴 수 없다**. AWS Organizations 가입 등을 하면 자동 전환된다 | — |

### 크레딧
- 가입 시 **$100**, 활동 완료 시 **$20씩 최대 $100 추가** → 최대 **$200**. 무료 플랜 계정은 다른 프로모션 크레딧을 받을 수 없다.
- 현재 활동 목록(7개 중 5개를 하면 최대치): Amplify 풀스택 앱 배포, **EC2 인스턴스 시작**, Bedrock 플레이그라운드 사용, **AWS Budgets 비용 예산 설정**, **Lambda로 웹앱 만들기**, **RDS 데이터베이스 만들기**, DynamoDB 테이블 만들기.
  - 굵게 표시한 4개는 이 프로젝트에서 어차피 한다. 콘솔 위젯 안내대로 진행해야 인정된다(Terraform으로 만들면 인정되지 않을 수 있다 — 확인되지 않음). 활동용 리소스는 끝나면 지운다.
  - 나머지 하나는 DynamoDB 테이블 생성(상시 무료 범위)이 가장 싸다.
  - advanced features를 켜거나 Organizations에 가입하면 더 이상 활동 크레딧을 받을 수 없다.
- **AWS 문서 사이에 크레딧 만료 표현이 섞여 있다**(무료 플랜 6개월 / 유료 12개월). 크레딧 페이지에 표시되는 만료일을 기준으로 삼는다.

---

## 2. 사용량 가정

| 항목 | 가정 |
|---|---|
| 사용자 | 1명 (PM) |
| 분석 건수 | 하루 3건 → 월 90건 (개발 모드는 더 적음) |
| 영상 | 15초 이하, 평균 60MB, 최대 200 MiB |
| Lambda 1건 | 3008MB × 90초 ≈ 264 GB-초 (AI 실측 전 잠정) |
| 원본 보관 | 30일 후 자동 삭제 |
| EC2 루트 볼륨 | gp3 12GB |
| 배포 | 백엔드·프론트·Lambda 각각 월 30회 이하 |

---

## 3. 월 비용 (크레딧 차감 전, 서울 리전 기준)

### 단가

| 항목 | 단가 | 확인 상태 |
|---|---|---|
| EC2 t3.micro | $0.0130/시간 | 제3자 가격표로 확인 (DoiT) |
| RDS db.t4g.micro PostgreSQL | 월 약 $18 (≈ $0.025/시간) | 제3자 가격표로 확인 (Bytebase). 시드니도 월 약 $18 |
| 퍼블릭 IPv4 | $0.005/시간 (사용 중·유휴 모두) | AWS 공지로 확인 |
| ECR 프라이빗 저장 | $0.10/GB-월 | AWS ECR 요금 페이지로 확인 |
| EBS gp3 | 약 $0.0912/GB-월 | **미확인 추정치** |
| RDS gp2 스토리지 | 약 $0.131/GB-월 | **미확인 추정치** |
| S3 Standard | 약 $0.025/GB-월 | **미확인 추정치** |

### 운영 모드별 월 비용

| 항목 | A. 상시 가동 (730시간) | B. 개발 모드 (EC2·RDS 월 120시간) | C. 보관 모드 (EC2 정지, RDS는 자동 재시작분만 약 50시간) |
|---|---|---|---|
| EC2 t3.micro | $9.49 | $1.56 | $0 |
| RDS db.t4g.micro | $18.25 | $3.00 | $1.25 |
| 퍼블릭 IPv4 (Elastic IP 유지) | $3.65 | $3.65 | $3.65 |
| EBS gp3 12GB | $1.09 | $1.09 | $1.09 |
| RDS 스토리지 gp2 20GB | $2.62 | $2.62 | $2.62 |
| S3 + ECR(이미지 2개 ≈ 0.8GB) | 약 $0.25 | 약 $0.2 | 약 $0.15 |
| Lambda, SQS, CloudFront, CloudWatch, SNS, SSM, Scheduler, Budgets | $0 (상시 무료) | $0 | $0 |
| **합계** | **약 $35.3** | **약 $12.1** | **약 $8.8** |
| Elastic IP를 끈 경우(5절) | — | 약 $9.1 | 약 $5.1 |

- 개발 모드 120시간 = 하루 평균 4시간. 실제 사용 패턴에 맞춰 다시 계산한다.
- 보관 모드의 RDS 50시간: RDS는 정지 7일 후 자동으로 켜지고, 야간 정지 스케줄이 다음 02:00에 다시 끈다(최악 월 약 100시간).
- 한 달 넘게 쉬면 RDS를 최종 스냅샷과 함께 삭제하고 나중에 복원하는 편이 싸다(스냅샷은 실제 데이터 크기만큼만 과금, 이 프로젝트는 1GB 미만 예상).

---

## 4. 크레딧 소진 예상

### 모드별 단순 계산 (크레딧 ÷ 월 비용)

| 크레딧 | A. 상시 ($35.3) | B. 개발 ($12.1) | C. 보관 ($8.8) |
|---|---|---|---|
| $100 (활동 없음) | **약 2.8개월** | 약 8.3개월 | 약 11.4개월 |
| $180 (프로젝트 중 활동 4개) | 약 5.1개월 | 약 14.9개월 | 약 20개월 |
| $200 (활동 5개) | **약 5.7개월** | 약 16.5개월 | 약 22.7개월 |

여기에 **플랜 기간 상한**이 겹친다: 무료 플랜은 6개월, 유료 플랜이어도 크레딧은 가입 후 12개월에 만료된다. 즉 실제 운영 가능 기간은 `min(크레딧 소진, 플랜/크레딧 만료)`다.

### 권장 시나리오 (크레딧 $200 가정, `T` = 계정 생성일)

| 기간 | 모드 | 크레딧 사용 | 누적 |
|---|---|---|---|
| T ~ T+3개월 (2~4단계 개발) | B 개발 | $36 | $36 |
| T+3 ~ T+6개월 (공개·지원 기간) | A 상시 | $106 | $142 |
| T+6개월 직전 | **유료 전환 여부 결정** | — | — |
| T+6 ~ T+7.6개월 (유료, 상시 유지 시) | A 상시 | $58 | $200 → **소진** |
| 이후 | 실제 청구 월 약 $35 (약 5만 원, 1달러 1,400원 가정) 또는 B/C로 전환 | | |

- **무료 플랜에 머무르면** 위 시나리오는 T+6개월에 계정이 정지된다(크레딧 $58이 남아도).
- **크레딧이 $100뿐이면** 같은 시나리오에서 T+4.8개월쯤 크레딧이 바닥나고, 무료 플랜이면 그 시점에 정지된다. 크레딧 활동을 먼저 끝내는 것이 가장 값싼 연장 수단이다.
- 유료 플랜에서 상시 대신 "공개 기간만 A, 나머지는 C"로 돌리면 T+12개월까지 $200 안에서 운영할 수 있다(예: B 3개월 + A 3개월 + C 6개월 ≈ $195).

---

## 5. 비용을 줄이는 운영 방법

| 방법 | 절감 | 방법·주의 |
|---|---|---|
| **야간 자동 정지 (기본)** | 상시 대비 월 약 $23 | EventBridge Scheduler `golf-dev-nightly-stop`이 매일 02:00(KST)에 `ec2:StopInstances`, `rds:StopDBInstance` 실행. Terraform 변수 `dev_stop_schedule_enabled`. 공개 기간에는 `false` |
| 필요할 때만 켜기 | — | `infra/scripts/dev-start.sh`(4단계에서 작성): EC2·RDS 시작 → RDS `available` 대기(수 분) → 헬스체크. RDS 시작이 오래 걸릴 수 있다 |
| RDS 7일 자동 재시작 대응 | — | 정지 7일이 지나면 RDS가 스스로 켜진다. 야간 정지 스케줄이 매일 돌아서 다시 끈다 |
| 퍼블릭 IPv4 줄이기 | 개발 모드 월 약 $3 | 정지 중인 EC2에 붙은 Elastic IP도 시간당 과금된다. 변수 `use_elastic_ip = false`로 두면 EC2 자동 할당 IP를 쓰고 정지 중엔 과금되지 않는다. 대신 켤 때마다 퍼블릭 DNS가 바뀌므로 시작 스크립트가 CloudFront 오리진을 새 DNS로 갱신한다(배포 반영에 수 분). 공개 기간에는 `true` 권장 |
| 퍼블릭 IPv4 개수 | — | EC2 1개만. RDS 퍼블릭 액세스 끔, NAT·ALB 없음 |
| 한 달 이상 휴면 | 월 약 $2.6 + RDS 시간 | RDS를 최종 스냅샷과 함께 삭제하고 필요할 때 복원. 또는 전체 teardown(8절) 후 Terraform으로 재생성 |
| ECR | — | 수명주기: 최근 2개 보관, 태그 없는 이미지 1일 후 삭제. 이미지 압축 크기를 450MB 안팎으로 유지(AI) |
| 로그 | — | Lambda 로그 14일 보존, 프레임별 로그 금지, 백엔드 로그는 EC2 로컬 |
| S3 | — | 원본 영상 30일 만료, 버전 관리 끔, 미완료 멀티파트 1일 정리 |
| Lambda 폭주 방지 | — | 이벤트 소스 매핑 최대 동시성 2, maxReceiveCount 3, API는 `X-API-Key`로 보호 |
| EC2 t4g.micro (선택) | 월 약 $2 (단가 미확인) | Java jar는 arm64에서도 그대로 돈다. Corretto arm64 설치만 바꾸면 된다. 기본안은 t3.micro 유지 |

### 프리티어를 벗어나는 위험 요소 (만들지 않는 것)

| 위험 | 비용 | 대응 |
|---|---|---|
| NAT Gateway | 월 약 $43 + GB당 약 $0.059 (미확인 추정) | 만들지 않는다 |
| VPC 인터페이스 엔드포인트 | 엔드포인트·AZ당 월 약 $9.5 (미확인 추정) | 만들지 않는다 |
| ALB | 월 약 $16~20 + IPv4 2개 이상 | CloudFront가 앞단 |
| RDS Multi-AZ·자동 확장·수동 스냅샷 누적 | 2배 / 누적 | Single-AZ, 자동 확장 끔, teardown 때 스냅샷 정리 |
| RDS Extended Support | vCPU·시간당 | PostgreSQL 16 표준 지원은 2029-02-28까지. 운영 기간과 무관 |
| CloudWatch Logs 무제한 보존 | 누적 | 로그 그룹을 Terraform으로 미리 만들고 14일 보존 |
| 다른 리전에 실수로 생성 | 놓치기 쉬움 | 프로바이더에 `aws_region` 고정, Budgets는 전 리전 합산 |

---

## 6. 계정 정지·데이터 삭제 위험

| 상황 | 결과 | 대응 |
|---|---|---|
| 무료 플랜 6개월 경과 | **계정 정지**, 리소스·데이터 접근 불가 | `T+5개월`에 유료 전환 또는 teardown 결정. 정지 전 백업 |
| 무료 플랜 크레딧 소진 (6개월 전이라도) | 같음 | `golf-credit-burn` 75·90% 알림에서 결정 |
| 정지 후 90일 안에 유료 전환하지 않음 | **계정과 모든 데이터 영구 삭제** | 전환하거나, 정지 전에 아래 백업을 끝낸다 |
| Organizations 가입, Control Tower 등 | 무료 → 유료 **자동 전환(되돌릴 수 없음)** | 이 프로젝트에서는 하지 않는다 |
| (유료) 크레딧 소진·만료 | 계정 유지, 일반 요금 청구 시작 | `golf-net-cost` $1 알림 |
| (새 가입 방식 + 유료) spend limit 도달 | 프로젝트 **일시 중지**, 모든 리소스 정지(데이터는 보존). 90일 방치 시 프로젝트 데이터 삭제(60·30·2일 전 알림) | 한도를 월 예상 비용보다 넉넉히(상시 $45, 개발 $20 이상). 한도를 올리면 재개되며 일부 리소스는 수동 재시작 |

### spend limit 설정 시 주의 (새 가입 방식 + 유료 플랜만)
- spend limit은 **크레딧을 빼지 않은 세전 금액**에 적용된다("Spend limits exclude credits and apply to pre-tax charges"). 크레딧으로 다 덮이는 달에도 월 비용이 한도를 넘으면 멈춘다.
- 최솟값은 $20 또는 AWS가 추정한 예상 지출 중 큰 값이다. 상시 모드(월 약 $35)라면 $20으로는 설정이 안 되거나 월중에 멈춘다.
- 조기 비용 제어 중 **"새 리소스 생성 중지"만 켠다.** "유휴 리소스 일시 중지"는 CPU 최대 5% 미만·네트워크 하루 5MB 미만인 EC2와 연결 없는 RDS를 멈추는데, 1인용 API 서버는 이 조건에 걸릴 수 있다. "비용 상위 리소스 일시 중지"도 서비스가 멈추므로 켜지 않는다.
- advanced features를 켜면 spend limit이 사라지고 다시 만들 수 없다.

### 정지·삭제 전 백업 목록
1. DB: SSM 포트 포워딩으로 `pg_dump -Fc` → PM 로컬
2. `references/` 전체(프로 `pose.json`, `source.*`): `aws s3 sync s3://golf-media-{acct}/references ./backup/references`
3. (선택) `results/`: 분석 결과 JSON
4. Terraform 상태 파일 사본 (`golf-tfstate-{acct}`)
5. 레포는 GitHub에 있으므로 IaC로 새 계정에 다시 만들 수 있다. 원본 영상(`uploads/`)은 30일 만료 대상이라 백업하지 않는다.

---

## 7. AWS Budgets 알림 단계

모든 예산은 **알림만** 쓴다(액션 없음 → 무료). 알림 대상: PM 이메일. Budgets 데이터는 하루 최대 3번 갱신(이전 갱신 후 8~12시간)되므로 알림이 반나절 늦을 수 있다.

| 예산 | 기간 | 금액 | 비용 기준 | 알림 |
|---|---|---|---|---|
| `golf-credit-burn` | **사용자 지정 기간**: 설정일 ~ 크레딧 만료일 | 설정 시점 크레딧 잔액 `C` (예: $200) | 크레딧 차감 전 (고급 옵션 → 요금 유형에서 **크레딧 제외**) | 실제 **25% / 50% / 75% / 90%**, 예측 100% |
| `golf-monthly-gross` | 월 | 상시 $40 / 개발 $15 (모드 바꿀 때 수정) | 크레딧 차감 전 | 실제 80%, 100% / 예측 100% |
| `golf-net-cost` | 월 | $1 | 크레딧 반영 후 = 실제 청구액 | 실제 100% |

### `golf-credit-burn` 단계별 할 일

| 알림 | 의미 ($200 기준) | 할 일 |
|---|---|---|
| 25% | $50 사용 | Cost Explorer "서비스별"로 예상 밖 항목 확인. 소진 속도가 4절 시나리오와 맞는지 비교 |
| 50% | $100 사용 | 남은 기간 대비 속도 점검. 상시 모드라면 개발/보관 모드 전환 검토 |
| 75% | $150 사용 | 무료 플랜이면 유료 전환 또는 teardown 날짜 확정, 6절 백업 1회 실행 |
| 90% | $180 사용 | **그 주에 결정**: 무료 플랜 → 유료 전환 또는 teardown(8절). 유료 플랜 → 소진 후 청구액(월 약 $35) 수용 여부, 아니면 보관 모드·teardown |
| 예측 100% | 기간 안에 소진 예상 | 위 75% 행과 같은 판단을 앞당긴다 |

- 예산 하나에 알림 5개(실제 4 + 예측 1)를 쓴다.
- 크레딧 잔액이 활동 완료로 늘면 `golf-credit-burn` 금액을 고친다.
- 추가로: 결제 기본 설정에서 **프리 티어 사용 알림** 켜기(상시 무료 한도 85% 도달 시 메일). 결제 콘솔 크레딧 페이지는 주 1회 확인.
- "AWS Budgets로 비용 예산 설정"은 크레딧 활동($20)이다. 콘솔에서 첫 예산을 만들 때 위젯 안내를 따라 한다.

---

## 8. Teardown 체크리스트

`terraform destroy`만으로는 남는 것이 있다. 아래 순서대로 한다. 모든 리소스에 태그 `Project=golf-swing-form`이 붙어 있다.

### 8.1 지우기 전
- [ ] 6절 백업(DB 덤프, `references/`, 필요하면 `results/`, tfstate 사본)
- [ ] Budgets 알림은 **마지막 청구서가 나올 때까지(다음 달 초) 남겨 둔다**

### 8.2 Terraform으로 지우기
- [ ] `terraform.tfvars`에서 `rds_deletion_protection = false`, `rds_skip_final_snapshot = true`(스냅샷을 남기려면 `false` — 남기면 GB-월 과금), `allow_destroy_data = true`(S3 `force_destroy`, ECR `force_delete`) → `terraform apply`
- [ ] `terraform destroy` → 출력에서 실패한 리소스가 없는지 확인. CloudFront 배포 비활성화·삭제는 수십 분 걸릴 수 있다

### 8.3 콘솔·CLI로 남은 것 확인 (`aws_region` 리전에서)
- [ ] EC2: 인스턴스 없음, **Elastic IP 할당 해제**(연결 안 된 IP도 과금), EBS 볼륨·스냅샷 없음
- [ ] RDS: 인스턴스 없음, 수동 스냅샷 정리, 자동 백업 보존(`Automated backups → Retained`) 없음
- [ ] S3: `golf-media-*`, `golf-web-*`, `golf-artifacts-*` 없음
- [ ] ECR: `golf-analyzer` 리포지토리 없음
- [ ] Lambda 함수, SQS 큐 4개, EventBridge Scheduler 일정, SNS 토픽 없음
- [ ] CloudWatch: 로그 그룹 `/aws/lambda/golf-analyzer`, 알람 3개 없음
- [ ] SSM Parameter Store `/golf/prod/*` 없음
- [ ] IAM: 역할 `golf-*`, OIDC 공급자 `token.actions.githubusercontent.com` 없음 (글로벌)
- [ ] CloudFront 배포 없음 (글로벌)
- [ ] 남은 태그 리소스 검색: `aws resourcegroupstaggingapi get-resources --tag-filters Key=Project,Values=golf-swing-form --region {aws_region}` 결과가 비어 있음
- [ ] 다른 리전에 실수로 만든 것이 없는지: Cost Explorer에서 "리전별" 그룹으로 최근 비용 확인

### 8.4 마지막
- [ ] 상태 버킷 `golf-tfstate-{acct}` 삭제(버전 관리가 켜져 있으므로 모든 버전 삭제 후 버킷 삭제)
- [ ] 다음 날 Cost Explorer에서 일별 비용이 0에 가까운지 확인, 다음 달 청구서 확인 후 Budgets 삭제
- [ ] AWS를 더 쓰지 않으면: 무료 플랜은 기간 종료 시 자동 정지·삭제된다. 유료 플랜은 계정 해지(해지 후 90일간 복구 가능, 이후 영구 삭제)

---

## 9. 상시 무료 한도 (두 플랜 공통)

| 서비스 | 상시 무료 한도 (월) | 이 구성 예상 사용량 (월, 상시 모드) | 판단 |
|---|---|---|---|
| Lambda | 요청 100만, 400,000 GB-초 | 요청 90, 약 23,800 GB-초 (6%) | 무료 |
| SQS | 요청 100만 | 백엔드 롱 폴링 약 13만 + 이벤트 소스 매핑 폴링(수십만 추정) | 대체로 무료. 넘어도 100만 요청당 $0.40 |
| CloudFront | 전송 1TB, 요청 1,000만 | 전송 수 GB, 요청 수만 | 무료 |
| 인터넷 아웃 데이터 전송 | 서비스 합산 100GB | 영상 재생 약 10GB | 무료 |
| CloudWatch | 로그 수집 5GB·저장 5GB, 알람 10개 | 로그 50MB 미만, 알람 3개 | 무료 |
| SNS | 이메일 1,000건 | 수 건 | 무료 |
| SSM Parameter Store | Standard 파라미터 무료 | 약 10개 | 무료 |
| KMS | AWS 관리형 키 월 요금 없음, API 2만 건 | 수십 건 | 무료 |
| AWS Budgets | 알림만 있는 예산 무료(액션 예산은 2개까지 무료) | 알림 예산 3개 | 무료 |
| EventBridge Scheduler | (한도 미확인) | 월 약 30회 | 사실상 0 |
| ECR | 프라이빗 500MB는 "신규 고객 1년" 혜택으로 안내됨. 크레딧 계정 적용 여부 미확인 | 이미지 2개 약 0.8GB | 적용 안 돼도 월 약 $0.08 |

---

## 부록 A. 레거시 12개월 프리티어 (참고)

2025-07-15 **이전**에 만든 계정에만 해당한다. 이 프로젝트의 계정은 해당하지 않는다.

- 구조: 상시 무료 + 가입 후 12개월 서비스별 무료 한도. 12개월이 지나면 일반 요금이 자동 청구된다(계정 정지 없음).
- 주요 12개월 한도: EC2 t2/t3.micro 750시간, EBS 30GB, 퍼블릭 IPv4 750시간, RDS micro Single-AZ 750시간·스토리지 20GB·백업 20GB, S3 5GB, ECR 500MB.
- 이 구성은 레거시 계정이면 12개월간 월 $1 안팎, 이후 월 약 $35.

---

## 출처

확인일: 2026-12-21 (일부 페이지는 도구의 저장본, 저장 시각 2026-11-08 ~ 2026-12-21)

**플랜·크레딧·정지**
- AWS Billing 사용 설명서 — Explore AWS services with AWS Free Tier: https://docs.aws.amazon.com/en_us/awsaccountbilling/latest/aboutv2/free-tier.html
- AWS Billing 사용 설명서 — Choosing an AWS Free Tier plan (정지·90일·업그레이드·자동 전환): https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html
- AWS Billing 사용 설명서 — 크레딧 활동 목록: https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans-activities.html
- AWS Free Tier FAQs (크레딧 만료 6/12개월, 정지·90일 보관·삭제): https://aws.amazon.com/free/free-tier-faqs/ , https://aws.amazon.com/free/faqs/
- AWS 공지 — AWS Free Tier now offers $200 in credits and 6-month free plan: https://aws.amazon.com/about-aws/whats-new/2025/07/aws-free-tier-credits-month-free-plan
- AWS News Blog — AWS Free Tier update ($200 credits): https://aws.amazon.com/blogs/aws/aws-free-tier-update-new-customers-can-get-started-and-explore-aws-with-up-to-200-in-credits
- Amazon EC2 사용 설명서 — Free Tier usage for Amazon EC2 (대상 인스턴스·EBS 유형): https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html
- AWS Builder Center — The $0 AWS account in 2026 (가이드레일 예시, 제3자 성격의 개인 글): https://builder.aws.com/content/3Kkt4kNiDSUnO3n6db2weSNubzE/the-dollar0-aws-account-in-2026-free-plan-credits-guardrails

**새 가입 방식·리전·spend limit**
- AWS 공지 (2026-09-16) — New AWS experience helps builders get started and ship faster: https://aws.amazon.com/about-aws/whats-new/2026/09/New-AWS-Builder-Experience
- AWS Account Management — Compare sign-up options: https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html
- AWS Account Management — AWS Regions for your projects (한국 → ap-southeast-2): https://docs.aws.amazon.com/accounts/latest/reference/project-regions.html
- AWS Account Management — Supported AWS services for Sign up for AWS (new): https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html
- AWS Account Management — Activate advanced AWS features (되돌릴 수 없음, spend limit 제거): https://docs.aws.amazon.com/accounts/latest/reference/activate-advanced-features.html
- AWS Account Management — Create a spend limit: https://docs.aws.amazon.com/accounts/latest/reference/create-spend-limit.html
- AWS Builder Center — AWS launched hard spend limits (개인 글): https://builder.aws.com/content/3KhRoY1377bjJA9xiynASsbuSeq/aws-launched-hard-spend-limits-heres-how-they-work

**요금**
- (제3자) DoiT — t3.micro ap-northeast-2 On-Demand $0.0130/시간: https://www.doit.com/compute/spot/ap-northeast-2/t3.micro
- (제3자) Bytebase — db.t4g.micro RDS 가격(서울·시드니 PostgreSQL 월 $18): https://www.bytebase.com/dbcost/rds/instance/db.t4g.micro/
- Amazon ECR 요금 ($0.10/GB-월, 신규 고객 500MB 1년): https://aws.amazon.com/ecr/pricing
- AWS Budgets 요금 (모니터링 무료, 액션 예산 2개 무료 후 일 $0.10): https://aws.amazon.com/aws-cost-management/aws-budgets/pricing
- AWS Cost Management — Managing your costs with AWS Budgets (사용자 지정 기간, 갱신 주기): https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html
- AWS 공지 — Public IPv4 750시간 (레거시): https://aws.amazon.com/about-aws/whats-new/2024/02/aws-free-tier-750-hours-free-public-ipv4-addresses
- AWS News Blog — New AWS Public IPv4 Address Charge: https://aws.amazon.com/blogs/aws/new-aws-public-ipv4-address-charge-public-ip-insights
- Amazon VPC 요금: https://aws.amazon.com/ko/vpc/pricing/
- Amazon VPC 사용 설명서 — NAT 게이트웨이 요금: https://docs.aws.amazon.com/ko_kr/vpc/latest/userguide/nat-gateway-pricing.html

**RDS 운영**
- Amazon RDS 사용 설명서 — Stopping an Amazon RDS DB instance temporarily (7일 후 자동 시작, 정지 중 과금 항목): https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_StopInstance.html
- Amazon RDS for PostgreSQL 릴리스 캘린더: https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html

### 출처로 확인하지 못한 값
- 서울 EBS gp3, RDS gp2 스토리지, S3 Standard, NAT Gateway, 인터페이스 엔드포인트, EC2 t4g.micro 단가: AWS 요금 페이지가 동적 로딩이라 수집하지 못했다. 기존 추정치를 썼다. [AWS Pricing Calculator](https://calculator.aws/)로 `apply` 전에 확인한다. 합계에 미치는 영향은 월 $1~2 수준이다.
- EC2 t3.micro, RDS db.t4g.micro 단가는 AWS 공식 페이지가 아닌 제3자 가격표로 확인했다.
- 크레딧 활동을 Terraform/CLI로 수행해도 인정되는지.
- 무료 플랜에서 막히는 서비스의 정확한 목록(일반 가입 방식 기준). 새 가입 방식은 지원 목록이 공개돼 있고 이 구성의 서비스가 모두 포함된다. 새 가입 방식 계정에서 AWS가 관리하는 SCP가 IAM 역할·OIDC 공급자 생성을 막는지는 첫 `apply`에서 확인한다.
- ECR 500MB 무료가 크레딧 계정에도 적용되는지, EventBridge Scheduler의 무료 한도.
