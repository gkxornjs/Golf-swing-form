# 003. 1단계 계약 조정 — PM 결정 사항

- status: **accepted**
- 결정일: 2026-12-21
- 결정자: PM

## 배경
1단계에서 백엔드·AI·클라우드 에이전트가 계약 초안을 병렬로 작성했고, 아래 항목에서 서로 다른 가정을 했다. 이 문서가 기준이며, 각 계약 파일은 이 결정에 맞춰 수정한다.

## 결정

### D1. 결과 반영 방식: A — S3 저장 + S3 이벤트 → SQS 결과 큐
- Lambda는 결과를 S3에만 쓴다. DB·백엔드에 직접 접근하지 않는다 (VPC 밖).
- S3 `ObjectCreated` 이벤트(`results/` prefix, suffix `result.json`·`error.json`)가 SQS 결과 큐(`golf-analysis-result-events`)로 간다.
- 백엔드는 결과 큐를 롱 폴링으로 소비해 DB에 반영한다. 반영은 멱등이어야 한다 (같은 이벤트가 두 번 와도 결과 동일).
- 백엔드의 S3 주기 폴링 방식(백엔드 안)은 채택하지 않는다. 다만 이벤트 유실 대비 **타임아웃 스위퍼**(일정 시간 넘게 `PROCESSING`인 작업을 `FAILED` 처리)는 둔다.
- 001 문서는 이 결정으로 `accepted` 처리한다.

### D2. 실패 결과: `results/{analysisId}/error.json` 별도 파일
- 성공: Lambda가 `detail.json`을 먼저 쓰고 `result.json`을 **마지막에** 쓴다.
- 처리된 실패(포즈 검출 실패, 영상이 너무 김 등): Lambda가 `error.json`만 쓴다. `result.json`은 쓰지 않는다.
- 두 파일의 스키마는 AI가 소유한다 (`analysis-result.schema.json`, `analysis-error.schema.json`).
- 처리 못 한 실패(Lambda 크래시, 타임아웃): SQS 재시도 후 DLQ로 가고, 백엔드는 스위퍼로 `FAILED` 처리한다.
- 분석 요청 메시지의 `output`은 개별 키가 아니라 결과 위치 prefix를 전달한다: `output: { bucket, prefix: "results/{analysisId}/" }`.

### D3. 업로드 영상 상한: 15초 · 200MiB
- 크기(200MiB = 209,715,200 bytes): 백엔드가 presigned PUT 발급 시 요청의 크기를 검증하고 `Content-Length`를 서명에 포함한다.
- 길이(15초): 업로드 시점에는 검증하지 않는다. Lambda가 영상 메타데이터를 읽어 초과 시 `error.json`(`errorCode: VIDEO_TOO_LONG`)을 쓴다. 프론트는 업로드 전에 브라우저에서 길이를 미리 확인해 안내한다.
- 허용 형식: `video/mp4`, `video/quicktime`.

### D4. AWS 계정: 2025-07-15 이후 생성 (크레딧 기반 플랜)
- 무료 플랜은 크레딧 소진 또는 6개월 경과 시 계정이 정지될 수 있다. 비용 계획과 운영 기간은 이 기준으로 세운다 (상세: `infra/docs/free-tier-budget.md`).
- 크레딧 사용량 알람(AWS Budgets)과 리소스 일괄 삭제(teardown) 절차를 1급 요구사항으로 둔다.
- 상시 비용이 드는 리소스는 최소화한다. 개발 중에는 RDS·EC2를 필요할 때만 켜는 방식도 검토한다.

### D5. 그 밖의 정리 (오케스트레이터 조정, PM 확인)
- `PROCESSING`의 의미: "백엔드가 SQS에 분석 요청을 발행함". Lambda의 처리 시작 알림(`status.json`)은 두지 않는다.
- presigned URL 만료·S3 관련 수치는 클라우드 소유 `contracts/storage/s3-keys.md`를 기준으로 하고, 백엔드 OpenAPI는 그 값을 따른다.
- 프로 기준 영상 키는 `references/{proGolferId}/{referenceSwingId}/source.{ext}`로 통일한다.
- `pose.json`의 길이는 `durationSec`(초, 소수)로 두고, 백엔드가 필요하면 변환한다.
- Lambda 설정 시작값은 클라우드 안(3008MB / 300초 / `/tmp` 1024MB)으로 하고, 2단계 실측 후 조정한다.
- ECR은 최근 이미지 1~2개만 보관해 프리티어 저장 용량(500MB)을 넘지 않게 한다.
- 인증: 모든 API에 `X-API-Key` 필요 (읽기 API도 포함). CloudFront 경유 검증용 `X-Origin-Verify` 헤더도 백엔드가 검사한다.
- 원본 영상은 30일 후 삭제되므로, 결과 조회 응답에 영상 사용 가능 여부(`videoAvailable`)를 포함한다.
