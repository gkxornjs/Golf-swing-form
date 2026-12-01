# 프리티어 한도와 예상 사용량

- 작성: 클라우드/배포 에이전트
- 기준일: **2026-12-01** (AWS 정책·요금은 바뀔 수 있으므로 `apply` 전에 문서 끝의 출처를 다시 확인한다)
- 대상 구성: [contracts/infra/architecture.md](../../contracts/infra/architecture.md)

---

## 0. 먼저 확인할 것: 내 계정은 어떤 프리티어인가

AWS 프리티어는 **2025년 7월 15일**을 기준으로 완전히 다른 두 제도로 나뉜다. **계정 생성일**에 따라 적용 제도가 정해지고, 같은 구성이라도 비용이 크게 달라진다.

| | 레거시 프리티어 | 신규 프리티어 (크레딧 기반) |
|---|---|---|
| 대상 | **2025-07-15 이전** 생성 계정 | **2025-07-15 이후** 생성 계정 |
| 구조 | 상시 무료 + **12개월 무료**(서비스별 사용량 한도) + 단기 체험 | 상시 무료 + **크레딧** (가입 시 $100, 활동 5개 완료 시 $20씩 최대 $100 추가 = 최대 $200) |
| EC2·RDS | 12개월 동안 월 750시간 무료 (아래 표) | 사용량이 **크레딧에서 차감**된다 |
| 기간 | 가입 후 12개월. 이후 일반 요금 | **무료 플랜**: 6개월 또는 크레딧 소진 중 빠른 쪽까지 / **유료 플랜**: 기간 제한 없음, 크레딧 소진 후 과금 |
| 끝나면 | 자동으로 일반 요금 청구 시작 | **무료 플랜은 계정이 정지**되고 리소스 접근 불가. 90일 안에 유료 플랜으로 업그레이드하지 않으면 **계정과 데이터가 영구 삭제** |

신규 계정 크레딧 활동 5개(각 $20): EC2 인스턴스 시작·종료, RDS 데이터베이스 기본 설정 학습, Lambda 함수 URL로 웹앱 만들기, Bedrock 플레이그라운드 프롬프트 제출, **AWS Budgets 예산 설정**. 이 중 EC2·RDS·Lambda·Budgets는 이 프로젝트를 하면서 자연히 하게 되므로, 콘솔의 "Explore AWS" 위젯에서 활동으로 인정되는 방식으로 진행하면 크레딧을 받을 수 있다. 활동은 계정 생성 후 6개월 안에 완료해야 한다.

### PM 확인 순서
1. 결제 및 비용 관리 콘솔 → **프리 티어** 페이지에서 어떤 제도가 적용되는지 확인한다(크레딧 잔액이 보이면 신규, 12개월 서비스 한도 표가 보이면 레거시).
2. 레거시라면 **가입일 + 12개월**이 언제인지 기록한다.
3. 신규 무료 플랜이라면 **가입일 + 6개월**을 달력에 기록하고, 포트폴리오를 계속 띄워 둘 계획이면 그 전에 **유료 플랜으로 업그레이드**한다(업그레이드해도 남은 크레딧은 가입 후 최대 12개월까지 사용 가능). 업그레이드 후에는 되돌릴 수 없다.
4. 무료 플랜에서는 일부 서비스가 제한될 수 있다(크레딧을 즉시 소진할 서비스 등). 이 구성의 서비스(EC2, RDS, S3, Lambda, SQS, ECR, CloudFront)가 막히는지 첫 `apply` 때 확인하고, 막히면 오류 메시지를 보고한다.

---

## 1. 사용량 가정

| 항목 | 가정 |
|---|---|
| 사용자 | 1명 (PM) |
| 분석 건수 | 하루 3건 → **월 90건** |
| 영상 | 5~15초, 평균 60MB, 최대 200MB |
| Lambda 1건 | 3008MB × 90초 ≈ 271 GB-초 (AI 측정 전 잠정치) |
| 원본 보관 | 30일 후 자동 삭제 |
| 배포 | 백엔드·프론트·Lambda 각각 월 30회 이하 |
| 운영 | EC2·RDS 24시간 상시 가동 (월 730시간) |

---

## 2. 서비스별 한도와 예상 사용량

"레거시"는 12개월 무료 기간 기준, "신규"는 크레딧 플랜 기준이다. "상시 무료"는 두 제도 모두 기간 제한 없이 적용된다.

| 서비스 | 레거시 프리티어 한도 (월) | 신규 계정 | 이 구성의 예상 사용량 (월) | 판단 |
|---|---|---|---|---|
| **EC2** | t2.micro/t3.micro **750시간** (12개월) | 크레딧 차감. 대상 유형: t3.micro, t3.small, t4g.micro, t4g.small, c7i-flex.large, m7i-flex.large 등 | t3.micro 1대 × 730시간 | 레거시: 무료 / 신규: 약 $9.5 크레딧 |
| **EBS** | 범용 SSD **30GB** (12개월) | 크레딧 차감 | gp3 20GB | 레거시: 무료 / 신규: 약 $1.8 |
| **퍼블릭 IPv4** | EC2에 연결된 주소 **750시간** (12개월) | 크레딧 차감, **$0.005/시간** | Elastic IP 1개 × 730시간 | 레거시: 무료 / 신규: **$3.65** |
| **RDS** | db.t2/t3/t4g.micro Single-AZ **750시간**, 범용 SSD **20GB**, 백업 **20GB** (12개월) | 크레딧 차감. db.t3.micro, db.t4g.micro | db.t4g.micro × 730시간, gp2 20GB, 백업 1일 | 레거시: 무료 / 신규: 약 $18 + 스토리지 약 $2.6 |
| **S3** | Standard **5GB**, GET **20,000**, PUT **2,000** (12개월) | 크레딧 차감 (금액 미미) | 저장 약 6~7GB (영상 30일분 ≈ 5.4GB + jar 14일분 ≤ 1GB + 결과·웹 수십 MB), PUT 약 900, GET 수천 | 레거시: 5GB 초과분 약 $0.05 / 신규: 약 $0.2 |
| **ECR** | 프라이빗 저장 **500MB** (12개월) | 크레딧 차감, GB-월 $0.10 | Lambda 이미지 1~2GB × 최근 3개(레이어 공유로 실제 2~3GB) | 레거시도 초과: 약 $0.2~0.3 |
| **Lambda** | 상시 무료: 요청 **100만**, **40만 GB-초** | 동일 | 요청 90, 약 24,400 GB-초 (6%) | 무료 |
| **SQS** | 상시 무료: 요청 **100만** | 동일 | 백엔드 롱 폴링 약 13만 + Lambda 이벤트 소스 매핑 폴링(빈 큐 롱 폴링, 수십만 건 추정) | 대체로 무료. 넘어도 100만 요청당 $0.40 |
| **CloudFront** | 상시 무료: 전송 **1TB**, 요청 **1,000만** | 동일 | 전송 수 GB, 요청 수만 | 무료 |
| **데이터 전송(인터넷 아웃)** | 상시 무료: 서비스 합산 **100GB** | 동일 | 영상 재생(presigned GET) 약 10GB | 무료 |
| **CloudWatch** | 상시 무료: 로그 수집 **5GB**, 저장 **5GB**, 알람 **10개**, 사용자 지정 지표 10개 | 동일 | 로그 50MB 미만, 알람 3개 | 무료 |
| **SNS** | 상시 무료: 이메일 알림 1,000건 | 동일 | 알람 메일 수 건 | 무료 |
| **SSM Parameter Store** | Standard 파라미터 무료 | 동일 | 파라미터 6개 | 무료 |
| **KMS** | AWS 관리형 키(`aws/ssm`) 월 요금 없음, API 2만 건 무료 | 동일 | 배포 시 복호화 수십 건 | 무료 |
| **AWS Budgets** | 알림만 있는 예산은 무료 범위 | 동일 | 예산 2개 | 무료 |

### 월 비용 요약 (크레딧 차감 전 금액, 서울 리전)

| 항목 | 금액 (추정) |
|---|---|
| EC2 t3.micro | $9.49 |
| EBS gp3 20GB | $1.82 |
| 퍼블릭 IPv4 1개 | $3.65 |
| RDS db.t4g.micro (PostgreSQL) | 약 $18.25 |
| RDS 스토리지 gp2 20GB | 약 $2.62 |
| S3, ECR | 약 $0.5 |
| Lambda, SQS, CloudFront, CloudWatch, SNS | $0 |
| **합계** | **약 $36/월** |

| 계정 상태 | 실제 청구 예상 |
|---|---|
| 레거시, 가입 12개월 이내 | **월 $0.3~1** (ECR·S3 초과분) |
| 레거시, 12개월 이후 | 월 약 $36 |
| 신규 크레딧 $200 | 크레딧 약 5.5개월분. 무료 플랜 6개월 한도와 거의 같다 |
| 신규, 크레딧 소진 후 (유료 플랜) | 월 약 $36 |

> **주의**: 서울 리전 단가(EC2 $0.0130/시간, RDS db.t4g.micro 약 $0.025/시간, gp3 $0.0912/GB-월, RDS gp2 약 $0.131/GB-월)는 AWS 요금 계산기·요금 페이지에서 **작성 시점에 직접 다시 확인하지 못한 추정치**다(요금 페이지가 동적 로딩이라 자동 수집이 안 됨). 퍼블릭 IPv4 $0.005/시간은 AWS 공지로 확인했다. `apply` 전에 [AWS Pricing Calculator](https://calculator.aws/)로 한 번 계산해 보길 권한다.

### 비용을 더 줄여야 할 때 (기본안 아님, PM 결정 사항)
- **RDS를 쓰지 않고 EC2에 PostgreSQL 직접 설치**: 월 약 $21 절감. 대신 t3.micro 1GB에 JVM과 DB가 같이 올라가 메모리가 매우 빠듯하고, 백업을 직접 관리해야 한다. 포트폴리오 설명력(관리형 DB 운영)도 줄어든다.
- **데모할 때만 켜기**: EC2·RDS를 중지하면 인스턴스 시간 요금이 멈춘다. 단 RDS는 중지 후 **7일이 지나면 자동으로 다시 시작**되고, 스토리지와 Elastic IP(연결 안 된 상태도 $0.005/시간)는 계속 과금된다.

---

## 3. 프리티어를 벗어날 수 있는 위험 요소와 대응

| # | 위험 | 얼마나 나오나 | 대응 (이 구성에서 한 것) |
|---|---|---|---|
| 1 | **퍼블릭 IPv4 요금** | 주소 1개당 $0.005/시간 = **월 $3.65**. 2024년 2월부터 사용 중·유휴 모두 과금. 레거시 12개월 무료는 EC2에 연결된 주소 750시간까지만 | 퍼블릭 IPv4는 EC2 Elastic IP **1개만**. RDS 퍼블릭 액세스 끔, NAT·ALB 없음. 인스턴스를 지운 뒤 Elastic IP를 꼭 해제 |
| 2 | **NAT Gateway** | 서울 약 $0.059/시간 = **월 약 $43** + 처리 GB당 약 $0.059. 프리티어 없음 | 만들지 않는다. Lambda는 VPC 밖, RDS는 외부 통신 불필요 ([001](../../docs/decisions/001-analysis-result-delivery.md)) |
| 3 | **VPC 인터페이스 엔드포인트** | 서울 약 $0.013/시간/AZ = 엔드포인트·AZ당 **월 약 $9.5** | 만들지 않는다 |
| 4 | **ALB** | 월 약 $16~20 + 퍼블릭 IPv4 2개 이상($7.3+) | 만들지 않는다. CloudFront가 HTTPS 앞단 |
| 5 | **CloudWatch Logs** | 5GB 초과 수집분 GB당 약 $0.5~0.76(리전별), 보존 기간 무제한이면 저장량 누적 | Lambda 로그 그룹 **14일** 보존을 Terraform으로 미리 생성. 프레임별 로그 금지(AI 요청). RDS 향상된 모니터링·로그 내보내기 끔. 백엔드 로그는 EC2 로컬 |
| 6 | **ECR 저장 용량** | GB-월 $0.10. MediaPipe+OpenCV 이미지 1~2GB를 커밋마다 푸시하면 20개만 쌓여도 월 $2~4 | ECR 수명주기 정책: **최근 이미지 3개만 보관**. 태그 없는 이미지 1일 후 삭제 |
| 7 | **RDS 숨은 비용** | Multi-AZ는 2배, 스토리지 자동 확장, 수동 스냅샷 누적, **Extended Support**(표준 지원이 끝난 엔진 버전) | Single-AZ, 자동 확장 끔, 백업 1일, 최신 메이저 버전. teardown 시 최종 스냅샷 남길지 결정(남기면 GB-월 과금) |
| 8 | **S3 용량 증가** | Standard GB-월 약 $0.025. 최악(하루 3건 × 200MB × 30일) 18GB ≈ 월 $0.45 | 영상 30일 만료, 버전 관리 끔, 미완료 멀티파트 1일 정리 |
| 9 | **Lambda 폭주** | 무한 재시도나 대량 메시지 | 이벤트 소스 매핑 최대 동시성 2, maxReceiveCount 3 후 DLQ. Lambda는 S3 이벤트로 트리거되지 않으므로 **결과 쓰기 → 재실행 순환이 구조적으로 없다** |
| 10 | **신규 계정 무료 플랜 만료** | 요금은 아니지만 6개월 후 **계정 정지**, 90일 후 데이터 삭제 | 0절 확인 순서대로 날짜 기록, 필요 시 유료 플랜 업그레이드 |
| 11 | **레거시 12개월 종료** | 다음 달부터 월 약 $36 자동 청구 | `golf-net-cost` 예산 $1 알림으로 감지. 운영 종료 시 teardown |
| 12 | **teardown 후 잔여 리소스** | Elastic IP, EBS 스냅샷, RDS 스냅샷, ECR 이미지, 로그 그룹, tfstate 버킷 | 배포 가이드의 teardown 체크리스트로 확인(`terraform destroy` 후 콘솔 점검 항목 포함) |
| 13 | **리전 실수** | 다른 리전에 만들면 놓치기 쉽다 | Terraform 프로바이더에 리전 고정. Budgets는 전 리전 합산이므로 알림으로 감지 |

---

## 4. 비용 감시 설정 (요약)

| 설정 | 위치 | 값 |
|---|---|---|
| 예산 `golf-net-cost` | AWS Budgets | 월 $1, 실제·예측 100% 알림 |
| 예산 `golf-gross-cost` | AWS Budgets, 고급 옵션에서 **크레딧 제외 해제** | 월 $40, 실제 50/80/100% 알림 |
| 프리 티어 사용 알림 | 결제 기본 설정 | 켬 |
| DLQ·Lambda 오류 알람 | CloudWatch → SNS 이메일 | [architecture.md](../../contracts/infra/architecture.md) 9절 |
| Cost Explorer 확인 | 콘솔 | 주 1회, "서비스별" 그룹으로 예상 밖 항목 확인 |

---

## 출처

확인일: 2026-12-01

- AWS 공지 — AWS Free Tier now offers $200 in credits and 6-month free plan: https://aws.amazon.com/about-aws/whats-new/2025/07/aws-free-tier-credits-month-free-plan
- AWS News Blog — AWS Free Tier update: New customers can get started and explore AWS with up to $200 in credits: https://aws.amazon.com/blogs/aws/aws-free-tier-update-new-customers-can-get-started-and-explore-aws-with-up-to-200-in-credits
- AWS Billing 사용 설명서 — Explore AWS services with AWS Free Tier: https://docs.aws.amazon.com/en_us/awsaccountbilling/latest/aboutv2/free-tier.html
- AWS Billing 사용 설명서 — Trying services using AWS Free Tier (before July 15, 2025): https://docs.aws.amazon.com/en_us/awsaccountbilling/latest/aboutv2/billing-free-tier.html
- AWS Free Tier FAQs: https://aws.amazon.com/free/faqs/
- AWS Free Tier: https://aws.amazon.com/free/
- Amazon RDS Free Tier: https://aws.amazon.com/rds/free
- Amazon EC2 사용 설명서 — Track your Free Tier usage for Amazon EC2: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html
- AWS 공지 — AWS Free Tier includes 750 hours of free public IPv4 addresses (2024-02): https://aws.amazon.com/about-aws/whats-new/2024/02/aws-free-tier-750-hours-free-public-ipv4-addresses
- AWS News Blog — New AWS Public IPv4 Address Charge + Public IP Insights: https://aws.amazon.com/blogs/aws/new-aws-public-ipv4-address-charge-public-ip-insights
- Amazon VPC 요금: https://aws.amazon.com/ko/vpc/pricing/
- Amazon VPC 사용 설명서 — NAT 게이트웨이 요금: https://docs.aws.amazon.com/ko_kr/vpc/latest/userguide/nat-gateway-pricing.html
- AWS Builder Center — AWS Free Tier 2025: What's free and for how long: https://builder.aws.com/content/30mPEVUw3fzFwtEzPurrkoRXAIO/aws-free-tier-2025-whats-free-and-for-how-long
- (제3자 정리) Rackspace — AWS Free Tier Explained: What's Actually Free in 2026: https://spot.rackspace.com/blog/aws-free-tier

### 출처로 확인하지 못한 값
- 서울 리전 시간당 단가(EC2, RDS, EBS, NAT Gateway, 인터페이스 엔드포인트, CloudWatch Logs): 요금 페이지가 동적 로딩이라 수집하지 못해 기존 지식 기반 추정치를 썼다. [AWS Pricing Calculator](https://calculator.aws/)로 재확인 필요.
- 레거시 12개월 한도 세부 수치(EC2 750시간, EBS 30GB, RDS 750시간·20GB·백업 20GB, S3 5GB·GET 2만·PUT 2천, ECR 500MB): 레거시 문서 페이지 본문을 자동 수집하지 못했다. EC2 750시간·EBS 30GB는 AWS Builder Center 글로 확인했고, 나머지는 기존에 공개된 레거시 조건 기준이다. 콘솔 프리 티어 페이지에서 확인한다.
- 무료 플랜에서 사용이 제한되는 서비스의 정확한 목록: AWS 문서가 목록을 공개하지 않는다.
