# 결정 001 (분석 결과 반영 방식) — 백엔드 관점

> `docs/decisions/001-analysis-result-delivery.md`의 "백엔드 관점" 섹션에 들어갈 내용. 작성: 백엔드 에이전트, 상태: 의견(draft)
> 비용·네트워크 관점은 클라우드 에이전트가, 최종 결정은 PM이 한다.

> **결정 반영 메모 (2026-12-21, 결정 003 D1·D2)**
> - PM이 **A안 중 "S3 이벤트 → SQS 결과 큐 → 백엔드 롱 폴링"**(이 문서의 A-2, 클라우드 문서의 A-1)을 택했다. 이 문서가 선호한 **S3 주기 폴링(이 문서의 A-1)은 채택되지 않았다.** 아래 "A-1 동작 상세"는 기록으로만 남기며 구현하지 않는다.
> - 실패는 `result.json`의 `status: FAILED`가 아니라 **`results/{analysisId}/error.json` 별도 파일**이다. 메시지 `output`은 `{ bucket, prefix }`로 바뀌었다.
> - `status.json`(처리 시작 알림)은 두지 않는다. `PROCESSING` = 백엔드가 SQS에 발행함.
> - 타임아웃 기본값은 20분이 아니라 **120분**(`APP_ANALYSIS_TIMEOUT` = `PT120M`, 기준 `published_at`, 계약 0.2.1)이다. 늦게 온 `result.json`은 이미 FAILED여도 COMPLETED로 덮어쓴다(아래 "종료 상태는 다시 바뀌지 않는다" 전제는 이 예외로 수정됨). 분석 요청 큐 가시성 타임아웃 1800초 × maxReceiveCount 3을 고려한 값.
> - 확정된 동작은 `contracts/db/erd.md` 0.2.0 "결과 반영" 절이 기준이다.

## 전제

- 백엔드는 어떤 방식이든 DB 갱신을 `AnalysisResultIngestionService`(`markProcessing` / `applyResult` / `markFailed`) 한 곳에서만 한다. 방식 차이는 "누가 언제 이 메서드를 부르는가"뿐이다. (`contracts/db/erd.md` 참고)
- 상태 전이는 `PENDING → PROCESSING → COMPLETED|FAILED`이며 종료 상태는 다시 바뀌지 않는다. 이 규칙 덕분에 중복 수신은 "이미 종료면 무시"로 멱등 처리된다.
- SQS 표준 큐는 at-least-once 전달이라 Lambda가 같은 요청을 두 번 처리할 수 있다. 어떤 방식이든 **결과 중복 도착**을 견뎌야 한다.
- Lambda가 메시지를 끝내 처리하지 못하면(DLQ행, 크래시) 아무 신호도 오지 않는다. 어떤 방식이든 **타임아웃 스위퍼**(`@Scheduled`, 진행 중 작업이 N분 넘으면 `FAILED`/`ANALYSIS_TIMEOUT`)는 필요하다.

## 방식 비교

| 관점 | A. S3 저장 → 백엔드 반영 | B. 백엔드 콜백 API | C. Lambda → RDS 직접 |
|---|---|---|---|
| 백엔드 추가 구현 | A-1(폴링): `@Scheduled` 하나가 진행 중 작업의 `results/{analysisId}/result.json`을 `HeadObject`/`GetObject`로 확인. A-2(S3 이벤트→SQS): 결과 큐 리스너 1개 | 내부 API 1개 + 인증 필터(공유 비밀 또는 HMAC) + 요청 크기 제한 | 거의 없음(읽기만). 대신 DB 스키마를 Python 쪽과 공유 |
| 백엔드 구현 복잡도 | **낮음** (A-1 기준 클래스 2~3개) | 중간 | 백엔드 코드는 낮지만 **소유권·정합성 비용이 큼** |
| 백엔드 장애·재시작 중 결과 도착 | **안전**. 결과는 S3에 남아 있고, 재기동 후 다음 폴링에서 반영 | **위험**. 콜백 실패 → Lambda 재시도 → 소진 시 DLQ. 결과를 S3에도 써 두지 않으면 유실(그러면 사실상 A+B) | 백엔드와 무관하게 기록됨 |
| 1GB EC2 부담 | 요약만 파싱(상세는 S3에 그대로, presigned URL로 제공) | 결과 본문이 크면 콜백 요청 바디 파싱 부담. 요약만 보내도록 계약 필요 | 없음 |
| 멱등성 | 키가 `analysisId`로 고정 → 같은 키 덮어쓰기 + "종료 상태면 무시" | "종료 상태면 무시" + 동시 콜백 시 낙관적 락 충돌 처리(409 응답 → Lambda는 성공으로 간주해야 함) | Lambda 쪽에서 `UPDATE ... WHERE status IN ('PENDING','PROCESSING')` 조건을 정확히 써야 함. 백엔드가 강제할 수 없음 |
| `PROCESSING` 관측 | 기본은 불가(PENDING→COMPLETED). Lambda가 시작 시 `results/{analysisId}/status.json`을 쓰면 가능(PUT 1회 추가) | 시작 콜백으로 자연스럽게 가능 | 가능 |
| 반영 지연 | A-1: 폴링 주기(5~10초). A-2: 수 초 | 즉시 | 즉시 |
| 보안 | Lambda는 S3 쓰기 권한만. 외부 노출 엔드포인트 없음 | 인터넷에 내부 API 노출. EC2에 HTTPS가 없으면 토큰이 평문 전송. 토큰 회전·관리 필요 | Lambda가 DB 비밀번호 보유. RDS를 Lambda에 열어야 함 |
| 계약 결합도 | AI는 결과 JSON 스키마만 지키면 됨(이미 존재하는 계약) | 결과 JSON + 콜백 API 계약 추가 | **DB 스키마가 AI 영역과의 계약이 됨** → 마이그레이션마다 AI 영역 동시 수정, `@Version` 낙관적 락·JPA 캐시 우회 |
| 로컬 개발(3단계) | 쉬움. LocalStack S3 또는 로컬 폴더에 result.json을 두면 그대로 동작 | 쉬움(로컬 HTTP 호출) | DB 접속 정보를 AI 로컬 환경과 공유해야 함 |
| 테스트 | 스위퍼·폴러 단위 테스트 + LocalStack 통합 테스트 | MockMvc로 콜백 테스트 쉬움 | 교차 영역 통합 테스트 필요 |

## 선호안: **A-1 (S3 저장 + 백엔드 폴링)**, 필요해지면 A-2로 교체

이유 (백엔드 관점):
1. **장애에 가장 강하다.** 결과의 원본이 S3에 남으므로 EC2가 재시작·OOM·배포 중이어도 유실이 없다. 1GB EC2에서 재배포가 잦을 것을 감안하면 가장 중요한 성질이다.
2. **멱등성이 구조적으로 보장된다.** 결과 키가 `results/{analysisId}/result.json`으로 고정이라 Lambda 중복 실행은 같은 객체 덮어쓰기가 되고, 백엔드는 종료 상태면 무시하면 된다.
3. **구현이 가장 작다.** `@Scheduled(fixedDelay = 5s)`로 진행 중 작업(사용자 1명이라 동시에 1~2건)만 조회해 S3를 확인한다. 진행 중 작업이 없으면 S3 호출도 없다. S3 요청 수는 분석 1건(3분)당 수십 회 수준으로 프리티어 GET 한도에 영향이 미미하다.
4. **외부에 노출되는 내부 API와 비밀값이 없다.** B안은 EC2 HTTPS 구성이 선행되어야 안전하다.
5. **AI 영역과의 계약이 늘지 않는다.** 이미 필요한 결과 JSON 스키마 하나로 끝난다. C안은 DB 스키마를 공유 계약으로 만들어 "자기 영역만 수정" 원칙과 충돌한다.

감수할 점: 반영 지연이 폴링 주기(최대 5초)만큼 생긴다. 프론트도 3초 폴링을 하므로 체감 차이는 작다.

### A-1 동작 상세 (백엔드 구현 기준)

```
ResultPoller (@Scheduled fixedDelay=5s)
  jobs = analysisJobRepository.findByStatusIn([PENDING, PROCESSING])   // 부분 인덱스 사용
  for job in jobs:
    if S3 has results/{id}/result.json:
        envelope = GetObject → 요약/상태만 파싱 (Jackson streaming, 상세 배열은 건너뜀)
        validate(envelope.analysisId == id, schemaVersion major 일치)
        envelope.status == COMPLETED → ingestion.applyResult(id, envelope)
        envelope.status == FAILED    → ingestion.markFailed(id, envelope.error.code, envelope.error.message)
        파싱/검증 실패                 → ingestion.markFailed(id, "RESULT_INVALID", ...)
    else if S3 has results/{id}/status.json (선택):
        ingestion.markProcessing(id, startedAt)
TimeoutSweeper (@Scheduled fixedDelay=60s)
  requestedAt + APP_ANALYSIS_TIMEOUT(기본 20분) 경과한 진행 중 작업 → markFailed(id, "ANALYSIS_TIMEOUT")
```

- 결과 JSON 전체를 메모리에 올리지 않도록, 결과 계약에서 요약(`summary`)과 상태·에러가 상단에 오고 프레임 데이터가 뒤에 오면 좋다(스트리밍 파싱 시 조기 종료 가능). 순서 보장이 어렵다면 요약을 별도 파일(`results/{analysisId}/summary.json`)로 두는 방안도 가능 → AI 영역과 협의.
- 타임아웃 기본값 20분 = Lambda 최대 15분 + 여유. 클라우드 영역의 Lambda 타임아웃·SQS `maxReceiveCount`가 정해지면 `Lambda 타임아웃 × maxReceiveCount + 여유`로 조정한다.
- 폴링은 EC2 1대에서만 돈다(다중 인스턴스가 되면 ShedLock 등 필요 — 현재 범위 밖).

### A-2로 바꾸는 경우

S3 `ObjectCreated` 이벤트(prefix `results/`) → SQS 결과 큐 → 백엔드가 Long Polling으로 소비. 지연이 줄고 S3 확인 호출이 없어지지만, 큐 1개 + 리스너(Spring Cloud AWS `@SqsListener` 또는 직접 `ReceiveMessage` 루프) + EC2 역할에 `sqs:ReceiveMessage/DeleteMessage` 추가가 필요하다. `ResultPoller`만 `ResultQueueListener`로 바꾸고 `AnalysisResultIngestionService`는 그대로 쓴다.

### B안을 택할 경우 백엔드가 요구할 것

- 엔드포인트(초안): `POST /internal/v1/analyses/{analysisId}/events` — 바디 `{ "type": "STARTED" | "COMPLETED" | "FAILED", "resultS3Key", "summary", "error" }`. 상세 결과는 바디에 넣지 않고 S3 키로만 전달.
- 인증: `Authorization: Bearer <APP_INTERNAL_CALLBACK_TOKEN>`(SSM), 바디 최대 64KB.
- 응답: 반영/이미 종료 모두 `204`(Lambda가 재시도하지 않도록), 일시 오류만 `5xx`.
- 선행 조건: EC2(또는 앞단)에 HTTPS. 이 API는 결정 후 `contracts/api/`에 별도 계약 PR로 추가한다.

### C안에 대한 의견

권장하지 않는다. 백엔드가 상태 전이 규칙과 낙관적 락을 강제할 수 없고, DB 스키마 변경이 AI 영역 배포와 묶인다. 택한다면 Lambda가 쓰는 범위를 `analysis_job`의 상태 컬럼과 `analysis_result` 삽입으로 제한하고, 전용 DB 사용자(해당 테이블만 권한)를 두어야 한다.
