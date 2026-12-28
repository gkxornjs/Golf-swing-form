# 계약 (Contracts)

영역 간 약속을 모아 두는 곳입니다. 구현은 항상 이 문서를 따르며, 바꿀 때는 계약 변경 PR을 먼저 올립니다.

| 파일 | 내용 | 소유 | 사용하는 영역 | 버전 | 상태 |
|---|---|---|---|---|---|
| `api/openapi.yaml` | REST API 명세 | 백엔드 | 프론트 | 0.3.1 | draft |
| `db/erd.md` | DB 스키마, 결과 반영·스위퍼·추이 조회 규칙 | 백엔드 | (참고: AI·클라우드) | 0.3.1 | draft |
| `messages/analysis-request.schema.json` | SQS 분석 요청 메시지(선택 `baseline`) | 백엔드 | AI | 0.3.1 | draft |
| `messages/analysis-result.schema.json` (+ `analysis-result.example.json`) | 성공 결과 `result.json` / `detail.json`(규칙 기반 진단 `checks[]`·규칙 점수, `summary` 종합·구간별 점수·한글 판정 문구, 선택 `baselineComparison`) | AI | 백엔드, 프론트 | 0.4.0 | draft |
| `messages/analysis-error.schema.json` (+ `analysis-error.example.json`) | 처리된 실패 결과 `error.json`(에러 코드 11개) | AI | 백엔드, (프론트: API 경유) | 0.3.0 | draft |
| `pose/pose-sequence.md` | 포즈 시퀀스 `pose.json` 포맷(baseline으로 재사용) | AI | (참고: 백엔드) | 0.3.1 | draft |
| `rules/swing-metrics.md` | 진단 지표·판정 규칙·한글 표시 문구·스윙 구간·점수 공식·피드백·출처(사람용 설명본) | AI | 프론트, (참고: 백엔드) | 0.2.0 | draft |
| `rules/swing-metrics.catalog.json` | 진단 지표 카탈로그 **기계용 원본**(`GET /metrics`가 그대로 응답; 판정 표시 문구·구간·점수 상수 포함) | AI | 백엔드, 프론트 | 0.2.0 | draft |
| `rules/swing-metrics.catalog.schema.json` | 위 카탈로그의 JSON Schema | AI | 백엔드 | 0.2.0 | draft |
| `storage/s3-keys.md` | S3 버킷·키 규칙(`results/*/pose.json` 포함), presigned 만료, 이벤트 | 클라우드 | 백엔드, AI | 0.3.0 | draft |
| `infra/architecture.md` | 인프라 구성도, 환경변수, 권한 | 클라우드 | 전체 | 0.3.0 | draft |

- 기준 결정: [`docs/decisions/003-phase1-pm-decisions.md`](../docs/decisions/003-phase1-pm-decisions.md), [`docs/decisions/004-rule-based-diagnosis.md`](../docs/decisions/004-rule-based-diagnosis.md)(규칙 기반 진단, 프로 비교 보류, 선택적 이전 내 스윙 비교), [`docs/decisions/005-display-and-scoring.md`](../docs/decisions/005-display-and-scoring.md)(한글 표시 문구, 종합·구간별 점수 — AI 결과 0.4.0·규칙 0.2.0). x.y.1(0.2.1, 0.3.1, 0.1.1)은 영역 간 정합성 조정(오케스트레이터) 결과다.
- `rules/`의 기계용 원본은 `swing-metrics.catalog.json`이고 `swing-metrics.md`는 설명본이다. 둘의 값은 같아야 한다(`catalogVersion` = md version = 결과 `pipeline.rulesVersion`).
- JSON 스키마·카탈로그 JSON은 파일 맨 위 `$comment`에, OpenAPI는 `info.x-contract-*`에 상태·소유·버전을 적는다.

## 상태 표기

각 계약 파일 맨 위에 다음을 적습니다.

```
status: draft | approved
owner: backend | ai | cloud
version: x.y.z   # semver
```

- `draft`: 제안 단계. 다른 영역이 의견을 남길 수 있음
- `approved`: PM 승인 완료. 이후 변경은 버전을 올리고 영향 영역을 명시
