# 백엔드 → 다른 영역 요청 (1단계, 0.4.0 갱신)

- 작성: 백엔드 에이전트 / 갱신일: 2026-12-28
- 기준 결정: [`docs/decisions/003-phase1-pm-decisions.md`](../../decisions/003-phase1-pm-decisions.md), [`docs/decisions/004-rule-based-diagnosis.md`](../../decisions/004-rule-based-diagnosis.md), [`docs/decisions/005-display-and-scoring.md`](../../decisions/005-display-and-scoring.md)
- 근거 계약(draft): `contracts/api/openapi.yaml` **0.4.0**, `contracts/db/erd.md` **0.4.0**, `contracts/messages/analysis-request.schema.json` 0.3.1(변경 없음)
- 표시: **[필수]**(답이 없으면 백엔드 구현이 막힘) / **[확인]**(가정했으니 맞는지 확인) / **[제안]**

**최신은 바로 아래 "005 반영" 절이다.** 그다음 "004 전환" 절, 1~3절과 "0.2.1 정합성 조정"은 이전 시점의 기록이며, 충돌하면 위쪽(최신) 절이 우선한다.

---

## 005 반영 (0.4.0, 2026-12-28)

AI 계약 결과 0.4.0·규칙(카탈로그) 0.2.0과 AI 요청 [`ai-requests.md` 7.1](ai-requests.md)(BE-005-1~7)을 반영했다.

### 백엔드 계약 변경 요약

| 계약 | 변경 |
|---|---|
| `openapi.yaml` 0.4.0 | 결과 사본을 AI 0.4.0과 필드·required·enum까지 일치: `DiagnosisCheck`(+`phaseId`·`verdictLabel`·`score`·`deduction`·`weight`), `DiagnosisSummary`(필수 6개, `overallScore` 정수 nullable), 새 `PhaseScore`·`PhaseDeduction`·`PhaseId`·`VerdictLabel`·`PhaseUnavailableReason`·`OverallUnavailableReason`, `TopImprovement`(+`phaseId`·`verdictLabel`·`score`·`deduction`). 카탈로그 사본: `MetricCatalog` 필수 +`verdictLabels`·`phases`·`scoring`(새 `VerdictLabels`·`MetricPhase`·`MetricScoring`), `MetricDefinition.phaseId`. 상단에 "결과 스키마 버전과 배포 순서"·"점수 비교 범위" 절. 목록 `summary` → 목록 전용 `AnalysisListSummary`, 항목에 `resultSchemaVersion`·`rulesVersion`·`rulesLine`. 목록·추이에 `rulesLine` 쿼리, 결과 조회·추이 항목에 `rulesLine`. `DiagnosisSummaryOrNull` 삭제. 예시는 AI 0.4.0 예시·카탈로그 0.2.0 값 |
| `erd.md` 0.4.0 | 결과 반영 지원 범위 `0.4.x` + 전환기 `0.3.x`, 배포 순서. `analysis_result.rules_version`(NOT NULL) 추가, 설계 결정 8(점수 비교 범위·목록 쿼리). `overall_score`는 재도입 안 함(근거·재도입 시 규칙 명시). 추이 쿼리에 `rulesLine` 필터 |
| `analysis-request.schema.json` | 변경 없음(0.3.1). 요청 메시지는 005의 영향을 받지 않는다 |

### AI 요청(BE-005) 처리 결과

| # | 처리 | 내용 |
|---|---|---|
| BE-005-1 | 반영 | 위 결과 사본. 교차 점검 `[openapi↔ai]` DiagnosisCheck·DiagnosisSummary·PhaseScore·PhaseDeduction·TopImprovement 필드·required·enum 일치, AI 0.4.0 예시가 `DiagnosisResult`에 통과. 결과 조회 예시 = AI 예시(체크 9개 중 3개) |
| BE-005-2 | 반영 | `MetricCatalog`·`MetricDefinition`·`MetricPhase`·`MetricScoring`·`VerdictLabels` = 카탈로그 스키마 0.2.0 required. `catalog.json` 0.2.0이 `MetricCatalog`에 통과. `GET /metrics`는 파일 그대로 응답(변경 없음) |
| BE-005-3 | 반영 + 보완 | 지원 범위 `0.4.x`. **보완**: 전환기 동안 `0.3.x`도 계속 받는다 — 백엔드를 먼저 배포한 뒤 Lambda 0.4가 나가기 전까지, 그리고 큐에 남은 0.3 요청의 재시도(최악 90분) 결과가 `RESULT_INVALID`가 되지 않게 하기 위해서다. Lambda 0.4 배포 후 큐가 비면 다음 백엔드 버전에서 뺀다. 배포 순서 "백엔드 → Lambda"를 openapi 상단·erd 결과 반영 5에 명시 |
| BE-005-4 | 반영(방식 변경) | `overall_score` 컬럼은 0.3.0에서 이미 삭제했고, 점수 정렬·필터 API가 없어 다시 두지 않는다. 대신 `rules_version` 컬럼 + API `rulesLine`(major.minor) 필터·표시로 비교 범위를 나눈다. 목록 요약은 `scoreScheme`을 붙여 규칙 0.1.x(`LEGACY_PASS_RATE`)의 점수를 **내보내지 않는다**(`overallScore: null`, `phaseScores: []`). 점수 정렬 API 없음. 재도입 시 규칙은 erd 설계 결정 3에 적었다 |
| BE-005-5 | 반영 | 결과 조회는 `summary` 전체(구간 점수·감점 포함) 그대로. 목록은 전용 `AnalysisListSummary` = 종합 점수·사유·`verdictCounts`·구간 점수 요약(`phaseId`·`label`·`score`·`unavailableReason`)만. `checks`·`deductions`·`topImprovements` 제외 → AI 예시 기준 약 0.8KB(전체 `summary` 약 4KB) |
| BE-005-6 | 반영 | 추이 응답은 그대로 `check` 전달(새 필드 포함). 항목에 `rulesLine`, `rulesLine` 쿼리 추가. 명세에 "`check.score` 추이는 같은 `rulesLine`끼리만, `check.value`는 구분 표시" 명시 |
| BE-005-7 | 확인 | baseline 검증 "결과 `schemaVersion` 0.3.0 이상" 유지(0.4.x 포함). 문구에 0.4.x 포함을 덧붙임 |

### 판단 기록
- **목록에서 이전 방식 점수를 숨김(`null`)으로 택한 이유**: "이전 방식" 라벨만 붙이고 값을 내보내면 화면이 실수로 같은 축에 그릴 수 있다. 값이 필요하면 결과 조회 API의 원문(`result.summary.overallScore`)에 남아 있다.
- **`rules_version`을 컬럼으로 둔 이유**: 진단 값이 아니라 결과 메타데이터(`result_schema_version`과 같은 성격)이고 필터 조건이 되었다. AI 결과 0.3·0.4 모두 `pipeline.rulesVersion`이 필수라 구조 변화에 묶이지 않는다.
- **점수 계산은 백엔드가 하지 않는다**: 목록 요약도 AI가 계산한 값을 골라 담기만 한다. 0.1.x 결과를 0.2.0 공식으로 다시 계산하는 것은 1차 범위 밖(AI 의견과 같음).

### 5.1 AI 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| 005-A1 | [확인] | 결과 0.4.x 동안 `pipeline.rulesVersion`이 필수이고 `x.y.z` 형식이며 카탈로그 `catalogVersion`과 같은 줄을 유지하는가. 규칙 major.minor를 올릴 때(0.3 등) 점수 공식이 바뀌는지 변경 이력에 적어 달라 | 백엔드가 `rules_version`(NOT NULL)에 저장하고 `scoreScheme` 매핑을 rulesLine으로 정한다. 새 rulesLine은 백엔드 매핑 추가가 필요 |
| 005-A2 | [확인] | Lambda 0.4 배포 전까지 0.3.x 결과를 내는 Lambda가 계속 동작해도 되는가(백엔드는 두 버전을 모두 받음) | 배포 순서 BE-005-3 |
| 005-A3 | [제안] | `summary.phaseScores`의 `phaseId`·`label`·`score`·`unavailableReason`은 목록 API가 골라 쓰는 필드다. 이름·의미를 바꿀 때는 목록 영향도 함께 적어 달라 | 목록 전용 투영(BE-005-5) |

### 5.2 클라우드 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| 005-C1 | [확인] | 배포 순서 "백엔드(0.4.x 수용) → Lambda 0.4"를 배포 절차(4단계 배포 스크립트·체크리스트)에 넣어 달라. 리소스·권한 변경은 없다 | 반대 순서면 결과가 `RESULT_INVALID` |

### 5.3 프론트 영역 (오케스트레이터 경유)

- 결과 화면: `result.summary.overallScore`(null이면 `overallUnavailableMessage`) → `phaseScores[]` 카드 7개 → 카드 안 `deductions[]` → `checks[]`. 판정 배지 문구는 `verdictLabel`(하드코딩 금지). AI 7.3 전달 사항과 같다.
- 결과 `resultSchemaVersion`이 0.3.x면 구간 카드가 없고 점수는 이전 방식이다 → 구간 카드 생략, 점수 숨김 또는 "이전 방식".
- 목록: `summary`는 목록 전용(`AnalysisListSummary`) — `topImprovements`가 빠졌다(0.3.x 목록에는 있었음). 첫 화면 개선 포인트는 결과 조회 API에서. `summary.scoreScheme`이 `PHASE_WEIGHTED`가 아니면 점수 자리에 "이전 방식"을 보여 준다.
- 점수 비교·추이: 항목의 `rulesLine`이 다르면 같은 축에 그리지 않는다. 점수 추이는 `GET /metrics/{metricId}/history?rulesLine=0.2&cameraView=...`처럼 거른다. 목록에서 점수끼리 비교하는 화면이 있으면 `GET /analyses?rulesLine=...`.

### 5.4 PM·오케스트레이터에 요청
- `contracts/README.md` 표: `api/openapi.yaml`·`db/erd.md` 버전을 **0.4.0**으로(`analysis-request.schema.json`은 0.3.1 그대로). README는 공용 색인이라 백엔드가 고치지 않았다(교차 점검 `[readme]` 2건이 이 갱신을 기다림).
- 전환기 `0.3.x` 수용을 언제 뺄지(Lambda 0.4 배포 확인 후 다음 백엔드 PR)는 구현 단계에서 PR로 올린다.

---

## 004 전환 (0.3.0, 2026-12-24)

### 백엔드 계약 변경 요약

| 계약 | 변경 |
|---|---|
| `openapi.yaml` 0.3.0 | `/pro-golfers*` 삭제. `cameraView`·`clubType`·`handedness`를 업로드 URL 요청 → **분석 요청 본문**으로 이동, 선택 `baselineAnalysisId` + 422 `BASELINE_NOT_FOUND`/`BASELINE_NOT_COMPLETED`/`BASELINE_VIEW_MISMATCH`/`BASELINE_POSE_UNAVAILABLE`. 결과 조회는 `result`(result.json 원문) + `detail`(detail.json URL) + `videoAvailable`/`userVideo`, `referenceVideo`·`proGolfer` 삭제. 목록 `summary`(그대로 전달)·필터 `cameraView`/`clubType`. 신규 `GET /metrics`, `GET /metrics/{metricId}/history`(+ `404 METRIC_NOT_FOUND`) |
| `erd.md` 0.3.0 | `pro_golfer`·`reference_swing` 삭제(끝 "보류된 설계" 절에 재도입 방법). 분석 설정 3개를 `analysis_job`으로 이동, `baseline_analysis_id` 자기 참조 FK. `overall_score` 삭제, 비정규화 컬럼 없음(근거·재도입 조건 명시). 추이는 JSONB 조회. 결과 지원 버전 `0.3.x` |
| `analysis-request.schema.json` 0.3.0 | `referenceSwingId`·`proGolferId`·`reference`·`handedness.reference` 삭제. 선택 `baseline{analysisId, bucket, key = results/{baselineAnalysisId}/pose.json}`. `handedness` 필수(`{user}`). `output`·`video`·`requestedAt` 유지 |

유지(결정 003): `X-Origin-Verify` → `X-API-Key` 검사, 결과 큐 롱 폴링·멱등·`result.json` 우선 규칙, 스위퍼(PROCESSING 120분 / PENDING 10분), 업로드 상한 200MiB·15초(Lambda), 상태 의미(`PROCESSING` = SQS 발행).

### 판단 기록
- **`GET /metrics` 둠.** 프론트가 지표 설명·기준 범위·출처를 보여 줘야 하고(결정 004 D1 "출처 명시"), 카탈로그를 프론트 번들에 복사하면 Lambda와 버전이 어긋나도 알 수 없다. 백엔드는 AI 카탈로그 파일을 빌드 시 리소스로 복사해 그대로 응답만 한다(DB·S3 없음, ETag 캐시). 결과 판정의 기준은 결과 `checks[]`에 담긴 범위라는 점을 명세에 적었다.
- **`GET /metrics/{metricId}/history` 둠, 테이블은 안 둠.** "성장 추적"은 결정 004의 핵심 가치(무엇을 고칠지 → 고쳐졌는지)라 1차에 필요하다. 다만 1인·수백 건이라 `result_json`의 `checks[]`를 JSONB 경로 조회로 꺼낸다(PostgreSQL 16에서 쿼리·인덱스 실측 확인). 지표 값 테이블은 AI 구조에 DB를 묶으므로 두지 않는다.
- **비정규화 컬럼 없음.** 목록은 `summary`를 그대로 전달. AI 요약 구조가 확정되지 않았고 정렬·필터 요구가 없다(erd.md 설계 결정 3).
- **분석 설정을 분석 요청으로 이동.** 적용 지표가 `cameraView`에 따라 달라지므로, 각도를 잘못 골랐을 때 재업로드 없이 다시 진단할 수 있어야 한다.

### 4.1 AI 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| 004-A1 | **[필수]** | 지표 카탈로그의 **기계 판독용 JSON**을 `contracts/rules/swing-metrics.json`(이름은 AI가 정해도 됨, 알려 달라)으로 함께 제공해 달라. 최상위 `catalogVersion`(문자열)과 `metrics[]`, 각 항목에 유일한 `metricId`만 있으면 나머지 구조(이름·설명·적용 `cameraView`·단위·클럽별 범위·출처·주의 문구)는 AI 자유. `swing-metrics.md`와 같은 내용을 유지 | 백엔드가 빌드 시 리소스로 복사해 `GET /metrics`로 그대로 제공. md는 서버가 읽을 수 없음 |
| 004-A2 | **[필수]** | `analysis-result.schema.json` 0.3.0: `checks[]` 각 항목에 카탈로그와 같은 **`metricId`**(문자열, 패턴 `^[A-Za-z0-9_.-]{1,64}$` 안), **한 결과 안에서 유일**. `summary`는 객체, `checks`는 배열로 고정 | 추이 API가 `checks[].metricId`로만 필터하고 항목을 그대로 전달. 목록 API는 `summary` 객체를 그대로 전달 |
| 004-A3 | **[필수]** | 성공 시 `{output.prefix}pose.json`(사용자 포즈 시퀀스, `contracts/pose/` 형식)을 **항상** 쓰고, `result.json`보다 먼저 써 달라 | 다음 분석의 baseline 키가 `results/{baselineAnalysisId}/pose.json`로 고정됨. 백엔드는 요청 시 이 파일을 `HeadObject`로 확인(없으면 `422 BASELINE_POSE_UNAVAILABLE`) |
| 004-A4 | [제안] | `baseline`을 읽지 못하면(삭제·형식 오류·각도 불일치) 분석 전체를 실패시키지 말고 **진단은 끝내고** `baselineComparison`을 빼고 경고(예: `BASELINE_UNAVAILABLE`)를 붙여 달라. `clubType`·`handedness`가 baseline과 다를 때의 경고 코드(예: `BASELINE_CLUB_TYPE_MISMATCH`)도 정의 | baseline은 덤 기능(D4). 백엔드는 클럽·손잡이 불일치를 허용하고 발행함 |
| 004-A5 | **[필수]** | 메시지 0.3.0 지원: 지원 범위 `0.3.x`, `reference`·`referenceSwingId`·`proGolferId`·`handedness.reference` 없음(0.2.x 메시지는 `INVALID_REQUEST`), `baseline` 선택, `cameraView`·`clubType`은 지표·범위 선택 입력 | 메시지 스키마 0.3.0 |
| 004-A6 | [확인] | `result.json` 0.3.0에서도 `schemaVersion`, `analysisId`, `status`(const `COMPLETED`), `detailRef.key`(같은 prefix 아래)는 그대로 유지되는가 | 백엔드가 해석하는 필드는 이것과 A2뿐. 지원 버전 `0.3.x`만 받고 0.2.x 결과는 `RESULT_INVALID` |
| 004-A7 | [확인] | 각 `checks[]` 항목이 **판정에 쓴 기준 범위와 카탈로그 버전**을 함께 담는가(결정 004 D1 "측정값 + 일반 범위 + 판정 + 신뢰도 + 피드백") | 프론트가 결과를 카탈로그 버전과 무관하게 표시. 추이 화면에서 범위가 바뀐 시점을 구분 |
| 004-A8 | [확인] | `analysis-error.schema.json`의 `errorCode`에서 `REFERENCE_NOT_FOUND`·`REFERENCE_INVALID`·`CAMERA_VIEW_MISMATCH`를 정리(삭제·`BASELINE_*`로 변경)한다면 알려 달라 | 백엔드는 0.3.0부터 AI 코드를 enum으로 고정하지 않고(DB CHECK 없음, OpenAPI 문자열) `x-ai-codes` 참고 목록만 갱신 |
| 004-A9 | [확인] | `detail.json`(`detailRef`)에 스켈레톤 오버레이용 프레임별 키포인트가 계속 들어가는가 | 결과 조회가 `detail` presigned URL을 오버레이용으로 안내 |

### 4.2 클라우드 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| 004-C1 | **[필수]** | Lambda 역할에 **`s3:GetObject` on `{media}/results/*/pose.json`**(또는 `results/*`) 추가 | baseline 포즈 시퀀스 읽기(D4, 결정 004 영향 "이전 분석 포즈 시퀀스 읽기 권한") |
| 004-C2 | **[필수]** | `s3-keys.md` 2절에 `results/{analysisId}/pose.json`을 정식 키로(작성 Lambda, 성공 시 `result.json`보다 먼저, 이벤트 없음, 보관 — 다른 분석의 baseline). 7절 이벤트 suffix(`result.json`·`error.json`)는 그대로 | 메시지 `baseline.key` 규칙 |
| 004-C3 | [확인] | EC2 역할의 `s3:GetObject on results/*` + `s3:ListBucket`(prefix 조건 `results/*` 포함)이 유지되는가 | 백엔드가 baseline `pose.json` `HeadObject`. ListBucket이 없으면 없는 객체가 403이 되어 404와 구분 불가 |
| 004-C4 | [제안] | `references/` 관련 권한(EC2 `ReferencesRead`, Lambda `references/*` 읽기)과 s3-keys.md 4절 "프로 영상 재생" presign 행은 1차에서 쓰지 않으므로 제거하거나 "보류"로 표시 | 최소 권한. 1차 백엔드는 `references/`에 접근하지 않음 |

### 4.3 프론트 영역

| # | 우선 | 요청 |
|---|---|---|
| 004-F1 | 필수 | 프로 선택 화면과 `/pro-golfers` 호출 제거. `POST /videos/upload-url`은 `fileName`, `contentType`, `contentLength`만. 촬영 각도·클럽·타석 방향은 업로드 후 **`POST /videos/{videoId}/analyses` 본문**으로 보낸다(`handedness` 생략 시 RIGHT) |
| 004-F2 | 필수 | 결과 화면: `GET /analyses/{id}/result`의 `result`(result.json 원문 — 필드는 AI `analysis-result.schema.json` 0.3.x)에서 `summary`·`checks[]`·`warnings`·(선택)`baselineComparison`을 렌더. 스켈레톤 오버레이는 `detail.url`(10분, 직접 `fetch`). `videoAvailable: false`면 원본 삭제 안내. 체형·클럽·스타일에 따라 다를 수 있다는 안내(결정 004 D1) |
| 004-F3 | 필수 | 이전 내 스윙과 비교(선택): 후보는 `GET /analyses?status=COMPLETED&cameraView={이번 각도}`. 422 `BASELINE_NOT_FOUND`·`BASELINE_NOT_COMPLETED`·`BASELINE_VIEW_MISMATCH`·`BASELINE_POSE_UNAVAILABLE`은 `detail` 메시지 표시 후 baseline 없이 다시 요청하도록 안내. 화면 노출 여부는 프론트 단계에서 결정(D4) |
| 004-F4 | 필수 | 지표 설명: `GET /metrics`(ETag 지원, 앱 시작 시 1회 + 캐시). 판정 범위는 결과 `checks[]` 쪽 값을 우선 표시하고 카탈로그는 설명·출처용 |
| 004-F5 | 선택 | 성장 추적: `GET /metrics/{metricId}/history?clubType=&cameraView=&limit=` — `completedAt` 오름차순, `items[].check`는 checks[] 항목 그대로 |
| 004-F6 | 확인 | 0.2.x → 0.3.0 필드 변경: 상태·목록·결과의 `referenceSwingId`·`proGolferId`·`proGolfer`·`referenceVideo`·`overallScore` 삭제, `cameraView`·`clubType`·`handedness`·`baselineAnalysisId` 추가, 결과 `summary`·`warnings` → `result.summary`·`result.warnings`, 목록 `summary`·`failure` 추가. `failure.errorCode`는 이제 enum이 아니므로 모르는 값은 `message`로 표시 |

---

## 1. 받은 요청 처리 결과

### 1.1 클라우드 요청 (`cloud-requests.md` B1~B21)

| # | 결과 | 반영 위치 / 이유 |
|---|---|---|
| B1 | 반영 (변형) | 메시지에 `schemaVersion`, `analysisId`, `video{bucket,key}`, `reference{bucket,key}` 있음. `bucket`은 항상 `S3_MEDIA_BUCKET`. `output`은 D2에 따라 `{bucket, prefix}` |
| B2 | 반영 | `POST /videos/upload-url` 요청 필드를 `contentType`, `contentLength`로 맞춤(0.1.0의 `fileSizeBytes` 이름 변경). 허용 형식·200MiB 검사, 두 값을 서명, 확장자 `mp4`/`mov`, 만료 900초 |
| B3 | 반영 | 분석 요청 API에서 `HeadObject`로 존재·`ContentLength` 확인 후에만 발행 |
| B4 | 반영 | 키 형식 그대로, UUID 소문자. OpenAPI `Uuid`·메시지 스키마에 소문자 패턴 추가 |
| B5 | 반영 | PostgreSQL(RDS 최신 메이저) + Flyway |
| B6 | 반영 | `WaitTimeSeconds=20`, `MaxNumberOfMessages=10`, 키 URL 디코딩 후 파싱 (erd.md "결과 반영") |
| B7 | 반영 | DB 커밋 후 `DeleteMessage` |
| B8 | 반영 (0.2.1 수정) | `analysisId` 기준 멱등. 규칙: **`result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시.** 그 밖의 중복은 무시(erd.md 설계 결정 2). 0.2.0의 "첫 종료 결과 우선, `ANALYSIS_TIMEOUT`만 예외"는 철회 |
| B9 | 반영 | `Records` 없는 메시지는 무시·삭제 |
| B10 | 반영 | `APP_ANALYSIS_TIMEOUT`(기본 `PT120M`), 기준은 `published_at`, 코드 `ANALYSIS_TIMEOUT`. 추가로 `PENDING` 10분 초과 → `QUEUE_PUBLISH_FAILED` |
| B11 | **일부 반영** | `PROCESSING` = 분석 요청 발행 완료(D5)는 그대로. 다만 `PENDING`은 "업로드 전·중"이 아니라 **"분석 레코드 생성 후 발행 전"**으로 정의했다. 분석 레코드는 업로드 확인 후에 만들어지고, 업로드 진행 상태는 `swing_video.upload_status`(`AWAITING_UPLOAD`/`UPLOADED`)가 따로 가진다. 한 컬럼에 두 수명주기를 섞지 않기 위함 |
| B12 | 반영 | 모든 경로가 `/api/v1/...` |
| B13 | 반영 | `X-Origin-Verify` 불일치 → `403 ORIGIN_NOT_VERIFIED`. `/actuator/health`는 localhost만 예외. 로컬 프로필은 비밀값이 비어 있으면 검사 끔 |
| B14 | 반영 (0.2.1 수정) | architecture.md 7.1 이름(`APP_` 접두, 기간은 ISO-8601 Duration)으로 통일: `APP_API_KEY`, `APP_ORIGIN_VERIFY_SECRET`, `APP_S3_BUCKET`, `APP_S3_PRESIGN_PUT_TTL`(`PT15M`), `APP_S3_PRESIGN_VIDEO_GET_TTL`(`PT1H`), `APP_S3_PRESIGN_RESULT_GET_TTL`(`PT10M`), `APP_UPLOAD_MAX_BYTES`, `APP_SQS_ANALYSIS_REQUEST_QUEUE_URL`, `APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL`, `APP_ANALYSIS_TIMEOUT`(`PT120M`), `APP_CORS_ALLOWED_ORIGINS`. 0.2.0 중간본의 접두 없는 이름(`S3_MEDIA_BUCKET` 등)은 철회(`S3_MEDIA_BUCKET`은 Lambda 변수). `APP_INTERNAL_CALLBACK_TOKEN`은 B안 미채택으로 없음 |
| B15 | 반영 (구현 단계) | Actuator health만 노출 |
| B16 | 반영 | Java 21 `bootJar`, architecture.md 7.1의 `JAVA_TOOL_OPTIONS`(`-Xms256m -Xmx384m -XX:+UseSerialGC -XX:MaxMetaspaceSize=128m`) 기준. 무거운 의존성 추가 시 알림 |
| B17 | 반영 | 운영 CORS 끔, 로컬만 `APP_CORS_ALLOWED_ORIGINS` |
| B18 | 반영 | 결과 조회에 `videoAvailable` 추가, `HeadObject` 404면 `userVideo: null` |
| B19 | **미반영** | 현재 API에 영상·분석 **삭제 기능이 없다**(프론트 요구 미접수). 삭제 API를 추가할 때 `uploads/...`와 `results/{analysisId}/` 객체를 함께 지우도록 계약에 넣겠다 |
| B20 | 반영 (구현 단계) | S3 이벤트 샘플 JSON을 `backend/src/test/resources/sqs/`에 둔다 |
| B21 | 답변 | `Authorization`이 아니라 **사용자 지정 헤더 `X-API-Key`**. `AllViewerExceptHostHeader` 정책이면 전달될 것으로 보며, 4단계에서 GET·POST 모두 확인 요청(C5) |

### 1.2 AI 요청 (`ai-requests.md` 2절)

| 항목 | 결과 | 반영 위치 / 이유 |
|---|---|---|
| 2.1-1 `handedness` 유지 | 반영 | 메시지 `handedness{user, reference}` 유지, 백엔드가 항상 채움. `user` 출처: 업로드 요청의 선택 필드 `handedness`(→ `swing_video.handedness`), 없으면 사용자 기본값 |
| 2.1-1-1 `output{bucket,key}` | 대체됨 | D2에 따라 `output{bucket, prefix}`. Lambda는 `{prefix}detail.json` → `{prefix}result.json`(마지막), 실패 시 `{prefix}error.json`만 |
| 2.1-2 `cameraView` = 사용자 촬영 각도 | 확인 | 메시지 설명에 명시 |
| 2.1-3 `proGolferId`는 백엔드 DB 기준 | 확인 | |
| 2.2 같은 `cameraView` 기준 선택 | 반영 | 다르면 API가 `422 VIDEO_REFERENCE_MISMATCH`로 발행 전에 거부 |
| 2.2 `clubType` 다르면 경고만 | 반영 | 0.1.0은 clubType 불일치도 422였으나 **허용으로 완화**. 메시지 `clubType`은 사용자 영상 값 |
| 2.2 `ReferenceSwing`에 `cameraView`, `clubType`, `handedness` | 반영 | `reference_swing.handedness` 추가 |
| 2.3 업로드 제약 100MB·1.5~15초 | 대체됨 | D3: 200MiB·15초. 최소 길이·fps는 백엔드가 검사하지 않음(Lambda `VIDEO_TOO_SHORT`, `VIDEO_UNSUPPORTED`). `content-length-range`는 presigned PUT에 없어 `Content-Length` 서명으로 대신함 |
| 2.4 result.json 전체를 DB, detail.json은 키만 | 반영 | `analysis_result.result_json`(JSONB), `detail_s3_key`. 결과 API는 `detail.json` presigned URL을 줌 |
| 2.4 모르는 major는 저장하되 표시 차단 | **변형 반영** | DB에는 저장하지 않고 `FAILED(RESULT_INVALID)` 처리. 원본은 S3 `results/`에 영구 보관되므로 백엔드 수정 후 재반영 가능. 프론트가 버전별 표시 차단 로직을 갖지 않아도 되게 하기 위함 |
| 2.4 실패 `retryable`, `message` | 반영 (0.2.1 수정) | `error.json` 최상위 `errorCode` → `failure_code`, `message` → `failure_message`(varchar 500), `retryable` → `failure_retryable`. API는 같은 이름 `failure.errorCode`·`failure.message`·`failure.retryable`. 메시지는 그대로 표시 |
| 2.5 멱등 upsert | 반영 | erd.md "결과 반영" |
| 2.5 스위퍼 20분이면 충분 | **미반영** | 120분 사용. 크래시가 나면 메시지는 가시성 타임아웃(1800초) 뒤에야 재수신되므로 최악 1800초 × 3회 ≈ 90분 뒤 DLQ로 간다. 20분이면 정상 재시도 중인 분석을 FAILED로 만든다 |
| 2.6 `status.json` | 해당 없음 | D5로 두지 않음 |
| 2.7 `durationSec` | 반영 | 변환하지 않고 `reference_swing.duration_sec`(초)로 저장, API도 `durationSec` |
| 2.7 ID는 AI 배치가 생성 | 반영 | 시드 JSON → PM이 시드 SQL로 등록 |
| 2.7 `REFERENCE_NOT_FOUND`/`REFERENCE_INVALID`, 백엔드 전용 코드 | 확인 | 백엔드 전용: `ANALYSIS_TIMEOUT`, `QUEUE_PUBLISH_FAILED`, `RESULT_INVALID`(결과 파일에는 나오지 않음) |

---

## 2. 새 요청

### 2.1 AI 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| A-1 | **해결됨** | `analysis-error.schema.json` 0.2.0이 정의됨. 백엔드는 AI 스키마의 **최상위 필드** `schemaVersion`, `analysisId`, `status`(`FAILED`), `errorCode`, `message`(한국어, 500자 이내), `retryable`, `occurredAt`을 읽는다(선택 `videoId`, `referenceSwingId`, `attempt`, `processingMs`, `pipeline`, `detail`은 로그용). 0.2.0 초안의 중첩 `error{code, message, retryable}`·`completedAt` 가정은 철회(erd.md 0.2.1) | `error.json` 파싱 |
| A-2 | **해결됨** | (AI 0.2.0 반영: `status` const `COMPLETED`, `error` 제거) `analysis-result.schema.json`을 D2에 맞춰 달라: `result.json`의 `status`는 `COMPLETED`만, `error` 필드·`FAILED` 분기 제거(또는 deprecated 표시). (0.2.1: 백엔드의 0.1.0 `status: FAILED` result.json 호환 처리도 제거 — `RESULT_INVALID`) | 실패 경로 단일화 |
| A-3 | **해결됨** | (AI 0.2.0 반영) 결과 파일 위치는 메시지 `output.prefix` + 파일 이름으로 정해 달라. `detailRef.key`는 반드시 같은 prefix(`results/{analysisId}/`) 아래여야 한다(아니면 백엔드가 `RESULT_INVALID` 처리) | presigned GET 권한이 `results/*`에만 있음 |
| A-4 | **해결됨** | (AI 0.2.0에서 소문자 패턴) 결과 스키마의 `uuid` 패턴이 대문자를 허용한다(`[0-9a-fA-F]`). 키 규칙은 소문자뿐이므로 소문자 패턴으로 좁혀 주면 좋겠다. 백엔드는 항상 소문자로 보낸다 | s3-keys.md 2절 |
| A-5 | **해결됨** | (pipeline.md: 0.x 동안 major.minor, 현재 `0.2.x`) 메시지 `schemaVersion` 0.1.0 → 0.2.0은 `output` 형식이 바뀐 **호환 안 되는 변경**이다. Lambda가 "major 일치"만 보면 0.x에서는 구분이 안 되므로, 0.x 동안은 지원 버전을 `0.2.x`로 검사해 달라 | 0.x semver |
| A-6 | **해결됨** | (ai-requests.md B-4가 120분) `ai-requests.md` 2.5의 "타임아웃 스위퍼 20분" 서술을 120분으로 고쳐 달라(1.2 표 참고) | 문서 일관성 |

### 2.2 클라우드 영역

| # | 우선 | 요청 | 이유 |
|---|---|---|---|
| C1 | **해결됨** | (architecture.md 7.1에 `APP_API_KEY` 있음) architecture.md 7.1에 **`APP_API_KEY`**(SSM SecureString `/golf/prod/backend/api-key` 제안)를 추가해 달라 | 모든 API의 `X-API-Key` 검사(D5) |
| C2 | **해결됨** | (architecture.md 5.1 `ReferencesRead`, `MediaList` 조건 없음) EC2 역할 `golf-api-role`에 **`s3:GetObject` on `{media}/references/*/source.*`**(또는 `references/*`)를 추가해 달라. 현재는 `references/*` 권한이 없어 기준 원본 영상(`source.{ext}`) presigned GET이 403이 된다. `ListBucket` prefix 조건에도 `references/*` 추가 필요(없는 기준 영상 확인 시 404 구분) | 나란히 보기(D5 기준 영상 키) |
| C3 | **해결됨** | (architecture.md 0.2.1 2.1절: 사용자 지정 오류 응답 제거, 기본 동작 전용 CloudFront Function `golf-spa-rewrite`) **CloudFront 사용자 지정 오류 응답(403/404 → `/index.html` 200)은 배포 전체에 적용되어 `/api/*` 응답도 바꾼다.** 그러면 API의 `403 ORIGIN_NOT_VERIFIED`, `404 ANALYSIS_NOT_FOUND` 등이 HTML 200으로 바뀌어 프론트가 에러를 구분할 수 없다. SPA 라우팅은 기본 동작(`/*`)에만 CloudFront Function(뷰어 요청에서 확장자 없는 경로를 `/index.html`로 재작성)으로 처리하는 방식을 검토해 달라 | API 에러 계약 보존 |
| C4 | **해결됨** | (architecture.md 7.2 = 15) Lambda `MAX_VIDEO_SECONDS`가 architecture.md 7.2에 `20`으로 되어 있다. D3는 15초이므로 `15`로 맞춰 달라 | D3 |
| C5 | **해결됨** | (architecture.md 2.1: GET·POST 확인) 4단계 검증 항목에 "`X-API-Key` 헤더가 CloudFront `/api/*`에서 GET·POST 모두 오리진으로 전달되는지"를 넣어 달라 | B21 답 |
| C6 | **해결됨** | (architecture.md 6.1·6.4) 분석 요청 큐의 가시성 타임아웃·`maxReceiveCount`를 바꾸면 백엔드 `APP_ANALYSIS_TIMEOUT`(≥ 가시성 × maxReceiveCount + 여유)도 같이 바꿔야 한다. architecture.md 6.1에 이 연결을 한 줄 적어 달라 | 스위퍼 오판 방지 |
| C7 | **해결됨** | (s3-keys.md 0.2.0 머리말이 003·001 accepted 기준) s3-keys.md 2절 키 표와 7절 이벤트 표는 0.2.0 계약과 일치한다(`result.json`·`error.json`, `detail.json`은 `{name}.{ext}` 규칙). 백엔드 쪽 추가 요청 없음. 1절 "결정이 바뀌면…" 문구와 001 `proposed` 전제는 003으로 갱신 필요 | 문서 일관성 |

### 2.3 프론트 영역

| # | 우선 | 요청 |
|---|---|---|
| F-1 | 필수 | 모든 API 호출에 `X-API-Key` 헤더(읽기 포함). 키는 빌드에 넣지 말고 최초 1회 입력받아 localStorage에 보관. `401 UNAUTHORIZED`면 키 입력 화면으로. `X-Origin-Verify`는 보내지 않는다(CloudFront가 붙임) |
| F-2 | 필수 | 업로드: 브라우저에서 **영상 길이를 먼저 확인**(15초 초과면 안내, 서버는 검사하지 않음) → `POST /videos/upload-url`에 `contentType`, `contentLength`(= `File.size`) → `uploadUrl`에 PUT, `uploadHeaders`를 그대로 붙이고 파일 자체를 본문으로(크기가 다르면 S3 403) → `POST /videos/{videoId}/analyses`. URL은 15분 후 만료 |
| F-3 | 필수 | 기준 스윙은 영상과 **같은 `cameraView`**여야 한다(아니면 422). 클럽은 달라도 되지만 같은 클럽을 우선 보여 주길 권장 |
| F-4 | 필수 | 상태 폴링 3초. 보통 첫 응답부터 `PROCESSING`. 5분 넘게 `PROCESSING`이면 간격을 늘리고 지연 안내. `FAILED`면 `failure.message`를 표시하고 `failure.retryable`로 "다시 분석"/"다시 촬영" 분기. 모르는 `failure.errorCode`도 `message`로 표시. `FAILED`는 드물게 나중에 `COMPLETED`로 바뀔 수 있다(`result.json` 우선 규칙) — 목록·상세 재진입 시 서버 상태를 따른다 |
| F-5 | 필수 | 결과: `summary`·`warnings`로 1차 화면, 프레임 데이터는 `detail.url`(detail.json, **10분**)을 직접 `fetch`. 영상 URL은 1시간. `videoAvailable: false`면 "원본 영상이 보관 기간(30일)이 지나 삭제됨" 안내. `referenceVideo`는 null 가능. URL 만료(S3 403) 시 결과 API 재호출 |
| F-6 | 필수 | 에러는 `application/problem+json`, `code`로 분기(목록: openapi `ErrorCode`, `ORIGIN_NOT_VERIFIED` 추가) |
| F-7 | 확인 | 0.1.0 → 0.2.0 필드 변경: 요청 `fileSizeBytes` → `contentLength`, 상태 `startedAt` → `publishedAt`, 기준 스윙 `durationMs` → `durationSec`, 결과 `detail`이 `detail.json`을 가리킴, `failure.retryable`·`warnings`·`videoAvailable` 추가. 0.2.1: `failure.code` → `failure.errorCode`(AI `error.json`과 같은 이름, enum `AnalysisFailureCode`) |
| F-8 | 확인 | `docs/agents/requests/frontend-api-needs.md`가 아직 없다. 빠진 API(삭제, 영상 목록, 사용자 손잡이 설정 등)가 있으면 그 문서에 적어 달라 |

---

## 3. 0.1.0 요청 처리 결과

| 0.1.0 요청 | 상태 |
|---|---|
| AI 1 (`schemaVersion`·`analysisId`·`status`) | 해결 — 결과 스키마에 있음 |
| AI 2 (실패도 같은 키에) | **대체** — D2: `error.json` 별도 파일 |
| AI 3·4 (요약 분리 / 직렬화 순서) | 해결 — `result.json`(요약) / `detail.json`(상세) 파일 분리 |
| AI 5·6·8 (`output`, semver, 멱등) | 해결 — `output`은 D2로 `prefix` |
| AI 7 (`handedness` 필요?) | 해결 — 필요, 유지 |
| AI 9 (`status.json`) | 해결 — D5로 두지 않음 |
| AI 10 (영상 제약) | 해결 — D3 |
| AI 11 (pose 메타·ID 생성 주체) | 해결 — `durationSec`, AI 배치가 ID 생성 |
| 클라우드 1·3 (키 규칙, 버킷 1개) | 해결 — s3-keys.md |
| 클라우드 2 (기준 영상 키) | 해결 — `source.{ext}`(D5). EC2 읽기 권한은 C2 |
| 클라우드 4 (CORS) | 해결 — s3-keys.md 5절 |
| 클라우드 5 (수명주기) | 해결 — 30일, `videoAvailable` |
| 클라우드 6 (IAM) | 해결 — architecture.md 5.1. 단 `references/*` 없음 → C2 |
| 클라우드 7 (큐 설정) | 해결 — 표준 큐, 1800초, maxReceiveCount 3 |
| 클라우드 8 (HTTPS) | 해결 — CloudFront 같은 출처 `/api/*` |
| 클라우드 9 (JVM) | 해결 — architecture.md 값(`-Xmx384m`) 수용 |
| 클라우드 10 (PostgreSQL) | 해결 — 최신 메이저 |
| 환경변수 표 | 해결 — architecture.md 7.1 이름으로 통일, `APP_API_KEY`만 C1 |
| 프론트 1~7 | 2.3으로 갱신 |

---

## 0.2.1 정합성 조정 (오케스트레이터, 2026-12-21)

| 항목 | 내용 |
|---|---|
| `error.json` 형식 | AI `analysis-error.schema.json`의 최상위 `errorCode`·`message`·`retryable`·`occurredAt`이 기준. 중첩 `error{code,message,retryable}` 가정 제거(erd.md, openapi.yaml, 이 문서 A-1·1.2) |
| 결과 우선순위 | `result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시(B8) |
| 스위퍼·환경변수 | `APP_ANALYSIS_TIMEOUT` = `PT120M`. 백엔드 환경변수는 architecture.md 7.1의 `APP_` 이름(B14) |
| API | `failure.code` → `failure.errorCode`, `AnalysisFailureCode` enum(AI 14 + 백엔드 전용 3), presigned GET 만료 영상 3600초 / `detail.json` 600초 |
| 클라우드 요청 C1~C7, AI 요청 A-1~A-6 | 모두 해결됨 |
