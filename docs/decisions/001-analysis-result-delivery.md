# 001. 분석 결과 반영 방식

- status: **accepted**
- 작성: 클라우드/배포 에이전트
- 제안일: 2026-12-01
- 결정일: **2026-12-21** (PM, [003 D1·D2](003-phase1-pm-decisions.md))
- 영향 영역: 백엔드(결과 수신부), AI(Lambda 출력), 클라우드(S3 이벤트·SQS·IAM)

## 결정 (2026-12-21)

**A-1 채택: Lambda는 결과를 S3에만 쓰고, S3 `ObjectCreated` 이벤트 → SQS 결과 큐 `golf-analysis-result-events` → 백엔드 롱 폴링으로 DB에 반영한다.**

| 항목 | 결정 내용 | 근거 |
|---|---|---|
| 결과 전달 | S3 이벤트(`results/` prefix, suffix `result.json`·`error.json`) → SQS 결과 큐 → 백엔드 롱 폴링. 반영은 `analysisId` 기준 멱등 | 003 D1 |
| Lambda 위치 | VPC 밖. DB·백엔드에 직접 접근하지 않는다 | 003 D1 |
| 백엔드 S3 주기 폴링 (A-2, 백엔드 의견서의 "A-1") | **채택 안 함** | 003 D1 |
| 타임아웃 스위퍼 | **둔다.** `PROCESSING`이 `APP_ANALYSIS_TIMEOUT`(**`PT120M`**, 계약 0.2.1에서 90분 → 120분 통일)을 넘으면 `FAILED`. 시간 근거는 아래 "스위퍼 시간 재확인" | 003 D1 |
| 성공 결과 | `detail.json`을 먼저, `result.json`을 **마지막에** 쓴다 | 003 D2 |
| 처리된 실패 | `error.json`만 쓴다(`result.json` 없음). 스키마는 AI 소유 `analysis-error.schema.json` | 003 D2 |
| 처리 못 한 실패 | SQS 재시도 → DLQ, 백엔드 스위퍼가 `FAILED` 처리 | 003 D2 |
| 요청 메시지의 결과 위치 | `output: { bucket, prefix: "results/{analysisId}/" }` (개별 키가 아닌 prefix) | 003 D2 |
| `PROCESSING` 의미 | "백엔드가 SQS에 분석 요청을 발행함". Lambda 처리 시작 알림(`status.json`)은 **두지 않는다** | 003 D5 |

> 용어 주의: 이 문서의 A-1은 "S3 이벤트 → SQS", A-2는 "백엔드 주기 폴링"이다. 백엔드 의견서(`docs/agents/requests/backend-on-001.md`)는 두 이름을 반대로 썼다. 채택된 것은 **S3 이벤트 → SQS 방식**이다.

### 스위퍼 시간 재확인
제안 당시 120분이었던 값을 Lambda·SQS 설정에 맞춰 다시 계산했다([architecture.md 6.4절](../../contracts/infra/architecture.md#64-타임아웃-정합성-스위퍼-시간-근거)).

- Lambda 타임아웃 T = 300초, 요청 큐 가시성 타임아웃 V = 1800초(6T), maxReceiveCount N = 3
- 재시도 중 마지막 시도가 끝날 수 있는 가장 늦은 시각 = (N − 1) × V + T = **65분**
- 결정 당시에는 스위퍼가 이보다 빠르면 늦게 성공한 결과가 버려진다고 보고 **`PT90M`**(65분 + 여유 25분)으로 정했다.
- **계약 0.2.1 정합성 조정에서 `PT120M`(120분)으로 통일**했다. 근거: 메시지가 DLQ로 가는 최악 시각 N × V = 90분 + 여유 30분(백엔드 근거가 더 보수적). 또 결과 우선순위 규칙(`result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시) 덕분에 스위퍼가 먼저 돌아도 늦은 성공 결과는 살아남는다. 백엔드 초안의 20분은 V보다 짧아 맞지 않는다.
- 2단계 실측으로 T가 바뀌면 V = 6T, 스위퍼 = (N − 1) × V + T + 25분으로 다시 정한다.

### 결과 큐 이벤트 설정 (유지)
- `analysis-result-created`: `s3:ObjectCreated:*`, prefix `results/`, suffix `/result.json`
- `analysis-error-created`: `s3:ObjectCreated:*`, prefix `results/`, suffix `/error.json`
- 결과 큐 가시성 60초, 보존 4일, DLQ maxReceiveCount 5 ([architecture.md 6.2절](../../contracts/infra/architecture.md#62-결과-이벤트-큐-golf-analysis-result-events)). 백엔드(EC2)가 개발 모드로 꺼져 있어도 4일 안에 켜면 쌓인 이벤트가 반영된다.

---

아래는 제안 당시(2026-12-01)의 검토 내용이다. 결정과 다른 부분은 위 "결정"이 우선한다.

## 배경

Lambda가 분석을 끝내면 결과가 RDS에 반영되어야 프론트가 상태 조회 API로 볼 수 있다. 그런데 RDS는 VPC 프라이빗 서브넷에 있고, Lambda는 기본적으로 VPC 밖에서 실행된다.

- Lambda를 VPC에 넣으면 RDS에는 닿지만, 함수 코드가 인터넷 경로로 AWS API(S3, SSM 등)를 부르려면 NAT Gateway 또는 VPC 엔드포인트가 필요하다.
- Lambda를 VPC 밖에 두면 RDS에 직접 닿을 수 없으므로 다른 경로로 결과를 넘겨야 한다.

프로젝트 제약: 프리티어 우선, 1인용, 고가용성 불필요, 계약으로 영역 경계를 지킨다.

## 선택지

### A. Lambda가 결과를 S3에 저장 → 백엔드가 반영
Lambda는 `results/{analysisId}/result.json`(실패 시 `error.json`)만 쓴다. 백엔드가 이를 알아채는 방법은 두 가지다.

- **A-1. S3 이벤트 → SQS 결과 큐 → 백엔드 롱 폴링** (권장 → **채택**)
  `results/*/result.json`, `results/*/error.json` 생성 이벤트를 SQS `golf-analysis-result-events`로 보낸다. 백엔드는 20초 롱 폴링으로 받아 S3에서 결과를 읽고 RDS에 저장한 뒤 메시지를 삭제한다.
- **A-2. 백엔드 주기 폴링** (**채택 안 함**)
  백엔드가 1분마다 PROCESSING 상태 분석들에 대해 `HeadObject`로 결과 파일이 생겼는지 확인한다.

### B. Lambda가 백엔드 콜백 API 호출
Lambda가 분석 후 `POST /internal/analyses/{id}/result`를 호출한다. Lambda는 VPC 밖이므로 EC2의 **퍼블릭 엔드포인트**를 호출해야 한다.

- 인증: 공유 비밀 토큰(SSM에 보관, Lambda가 읽음) 또는 SigV4 서명 검증
- 전송 구간 암호화: 현재 구성은 도메인이 없어 EC2에 HTTPS가 없다. CloudFront 경유(`/api/internal/*`)로 HTTPS를 쓰거나, 도메인 + Let's Encrypt가 필요
- 백엔드가 내려가 있으면 콜백 실패 → Lambda 예외 → SQS 재수신 → **분석 전체를 다시 실행**(재분석 비용)하거나, Lambda가 결과를 S3에 따로 남겨야 함(결국 A와 같은 저장 + 추가 경로)

### C. Lambda가 VPC 안에서 RDS에 직접 쓰기
Lambda를 프라이빗 서브넷에 연결하고 RDS에 `INSERT`/`UPDATE`한다.

- 네트워크: SQS 트리거 수신과 CloudWatch 로그 전송은 Lambda 서비스가 처리하므로 VPC 연결과 무관하다. 그러나 **함수 코드의 S3 호출**에는 S3 게이트웨이 엔드포인트(무료)가 필요하고, SSM 등 다른 AWS API를 부르면 인터페이스 엔드포인트(서울 기준 엔드포인트·AZ당 약 $0.013/시간 → 1개 AZ만 써도 월 약 $9.5)나 NAT Gateway가 필요하다.
- NAT Gateway를 쓰면: 서울 기준 시간당 약 **$0.059** → **월 약 $43**(730시간) + 처리 데이터 GB당 약 $0.059. 프리티어 대상이 아니다. 이 프로젝트 전체 예상 비용의 2배 이상이다.
- DB 자격 증명: SSM에서 읽으려면 엔드포인트가 필요하므로 Lambda 환경변수에 넣게 된다(평문 노출 위험이 커진다).
- 연결 관리: 동시성 2라 연결 수 문제는 작지만, 콜드 스타트마다 새 연결, `psycopg` 의존성 추가.
- **영역 경계**: AI 코드가 백엔드 소유 테이블 구조를 알아야 한다. DB 스키마가 바뀔 때마다 AI 이미지도 바꿔야 한다. 계약 우선 원칙과 충돌한다.

## 비교표

| 관점 | A-1 S3 이벤트 → SQS | A-2 백엔드 주기 폴링 | B 콜백 API | C RDS 직접 쓰기 |
|---|---|---|---|---|
| **추가 월 비용** | $0 (SQS 상시 무료 100만 요청 내. 롱 폴링 1개 큐 ≈ 월 13만 요청) | $0 (S3 HEAD 요청 소량) | $0 (도메인 사면 연 $10~15) | 게이트웨이 엔드포인트만: $0 / 인터페이스 엔드포인트 1개: 월 약 $9.5 / **NAT: 월 약 $43 + GB당 $0.059** |
| **인프라 복잡도** | 낮음: S3 이벤트 2개, 큐 1개 + DLQ, 큐 정책 | 매우 낮음: 추가 리소스 없음 | 중간: 공개 엔드포인트, 비밀 토큰, HTTPS 구성 | 높음: Lambda VPC 서브넷·보안 그룹, 엔드포인트, DB 보안 그룹 규칙 |
| **코드 복잡도** | 백엔드: SQS 소비자 1개 / AI: S3 쓰기만 | 백엔드: 스케줄러 1개 / AI: S3 쓰기만 | 백엔드: 내부 API + 인증 / AI: HTTP 클라이언트 + 재시도 | AI: DB 드라이버, SQL, 트랜잭션 / 백엔드: 없음 |
| **반영 지연** | 수 초 | 폴링 주기(최대 1분) | 즉시 | 즉시 |
| **보안** | 외부 노출 없음. 모든 경로가 IAM | 외부 노출 없음 | 쓰기 가능한 내부 API가 인터넷에 노출, 토큰 유출 시 결과 위조 가능 | Lambda에 DB 쓰기 권한·비밀번호. 네트워크는 사설 |
| **장애 처리** | 백엔드가 꺼져 있어도 이벤트가 큐에 최대 4일 보관 → 켜지면 반영. 결과는 S3에 남아 재처리 가능 | 백엔드가 켜지면 다시 확인 → 반영 | 백엔드 다운 시 콜백 실패 → 재분석 또는 유실 | RDS 다운 시 Lambda 실패 → 재분석 |
| **영역 경계** | 깨끗함: 계약은 S3 키와 결과 JSON 스키마뿐 | 깨끗함 | API 계약 추가 필요 | AI가 DB 스키마에 결합 |
| **포트폴리오 설명력** | 이벤트 기반 비동기 처리, DLQ, 멱등성 | 단순하지만 비효율적인 폴링 | 일반적 | VPC 설계 |

## 권장안

**A-1: Lambda는 S3에만 쓰고, S3 이벤트 → SQS 결과 큐 → 백엔드 롱 폴링으로 반영한다.** 여기에 실패 감지용 안전장치 두 개를 더한다.

1. **처리된 실패**(포즈 검출 실패, 잘못된 영상 등): Lambda가 `results/{analysisId}/error.json`을 쓰고 정상 종료한다. 이 파일도 이벤트를 발생시켜 백엔드가 FAILED로 바꾼다. 재시도하지 않는다.
2. **처리되지 않은 실패**(타임아웃, 메모리 부족, 크래시): SQS가 최대 3번 재전달하고, 그래도 실패하면 요청 DLQ로 간다(CloudWatch 알람 → 이메일). 백엔드는 **타임아웃 스위퍼**로 PROCESSING 상태가 기준 시간을 넘은 분석을 FAILED로 바꾼다.
   - (제안 당시 120분 → 결정 시 `PT90M` → 계약 0.2.1에서 `PT120M`으로 통일. 위 "스위퍼 시간 재확인" 참고)

(결정 시 정리) A-2는 대체 수단으로도 두지 않는다. 로컬에서는 LocalStack의 S3 → SQS 알림을 쓰거나, 테스트에서 결과 큐에 S3 이벤트 형식 메시지를 직접 넣는다.

## 이유

- **비용**: 추가 비용이 0이다. C는 NAT를 쓰면 월 약 $43으로 프로젝트 전체 예상 비용(크레딧 차감 전 상시 가동 시 월 약 $35, [free-tier-budget.md](../../infra/docs/free-tier-budget.md))보다 크다. 게이트웨이 엔드포인트만 쓰는 C는 무료로 만들 수 있지만 영역 경계 문제가 남는다.
- **장애 내성**: 결과가 S3에 먼저 남고, 이벤트가 큐에 쌓이므로 백엔드가 재배포·재시작 중이어도 결과를 잃지 않고 분석을 다시 돌리지 않는다. 1인용에서 백엔드 재배포가 잦을 것이므로 중요하다.
- **보안**: 인터넷에 열린 쓰기 경로가 없다. 모든 접근이 IAM 역할로 제한된다.
- **계약 단순성**: AI와 백엔드의 약속은 "S3 키 규칙 + 결과 JSON 스키마"뿐이다. DB 스키마가 바뀌어도 Lambda 이미지를 다시 만들 필요가 없다.
- **비용 위험 낮음**: SQS 롱 폴링(20초)은 큐 1개당 월 약 13만 요청이다. Lambda 이벤트 소스 매핑의 폴링까지 합쳐도 상시 무료 100만 요청 근처이며, 넘더라도 100만 요청당 $0.40이다.

### 남는 위험
- 백엔드는 상태를 "Lambda가 처리를 시작함"으로 정확히 바꿀 수 없다(Lambda가 DB를 모름). → 003 D5에서 `PROCESSING` = "분석 요청 발행됨"으로 확정.
- S3 이벤트는 "최소 1회" 전달이라 드물게 중복된다. 백엔드 반영은 `analysisId` 기준 멱등이어야 한다.
- SQS 중복 전달로 같은 폴더에 `result.json`과 `error.json`이 함께 생길 수 있다(드묾). `result.json`(COMPLETED)이 항상 우선하며, 이미 FAILED여도 덮어쓰고 COMPLETED에 온 `error.json`은 무시한다([s3-keys.md 2절](../../contracts/storage/s3-keys.md#쓰기-순서와-멱등-중요)).

## 이 결정으로 바뀐 곳
- `contracts/storage/s3-keys.md` 0.2.0 — `detail.json`·`error.json`·`output.prefix`·`status.json` 미사용
- `contracts/infra/architecture.md` 0.2.0 — 6.4 타임아웃 정합성, 환경변수 `APP_ANALYSIS_TIMEOUT`
- 백엔드 결과 수신부(결과 큐 리스너, 스위퍼 `PT120M`), 요청 메시지 `output{bucket,prefix}`
- AI 핸들러의 실패 처리(`error.json`), 결과 위치를 `output.prefix`에서 읽기
