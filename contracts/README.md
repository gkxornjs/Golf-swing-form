# 계약 (Contracts)

영역 간 약속을 모아 두는 곳입니다. 구현은 항상 이 문서를 따르며, 바꿀 때는 계약 변경 PR을 먼저 올립니다.

| 파일 | 내용 | 소유 | 사용하는 영역 | 버전 | 상태 |
|---|---|---|---|---|---|
| `api/openapi.yaml` | REST API 명세 | 백엔드 | 프론트 | 0.2.1 | draft |
| `db/erd.md` | DB 스키마, 결과 반영·스위퍼 규칙 | 백엔드 | (참고: AI·클라우드) | 0.2.1 | draft |
| `messages/analysis-request.schema.json` | SQS 분석 요청 메시지 | 백엔드 | AI | 0.2.0 | draft |
| `messages/analysis-result.schema.json` (+ `analysis-result.example.json`) | 성공 결과 `result.json` / `detail.json` | AI | 백엔드, 프론트 | 0.2.0 | draft |
| `messages/analysis-error.schema.json` (+ `analysis-error.example.json`) | 처리된 실패 결과 `error.json` | AI | 백엔드, (프론트: API 경유) | 0.2.0 | draft |
| `pose/pose-sequence.md` | 포즈 시퀀스·기준 시퀀스 포맷 | AI | (참고: 백엔드) | 0.2.0 | draft |
| `storage/s3-keys.md` | S3 버킷·키 규칙, presigned 만료, 이벤트 | 클라우드 | 백엔드, AI | 0.2.1 | draft |
| `infra/architecture.md` | 인프라 구성도, 환경변수, 권한 | 클라우드 | 전체 | 0.2.1 | draft |

- 기준 결정: [`docs/decisions/003-phase1-pm-decisions.md`](../docs/decisions/003-phase1-pm-decisions.md). 0.2.1은 영역 간 정합성 조정(오케스트레이터) 결과다.
- JSON 스키마는 파일 맨 위 `$comment`에, OpenAPI는 `info.x-contract-*`에 상태·소유·버전을 적는다.

## 상태 표기

각 계약 파일 맨 위에 다음을 적습니다.

```
status: draft | approved
owner: backend | ai | cloud
version: x.y.z   # semver
```

- `draft`: 제안 단계. 다른 영역이 의견을 남길 수 있음
- `approved`: PM 승인 완료. 이후 변경은 버전을 올리고 영향 영역을 명시
