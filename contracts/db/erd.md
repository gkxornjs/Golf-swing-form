```
status: draft
owner: backend
version: 0.4.0
```

# DB 스키마 (ERD)

- 기준 결정: `docs/decisions/003-phase1-pm-decisions.md`, **`docs/decisions/004-rule-based-diagnosis.md`**(규칙 기반 스윙 진단 — 프로 골퍼·기준 스윙은 1차 범위에서 제외, 맨 끝 "보류된 설계" 참고), **`docs/decisions/005-display-and-scoring.md`**(종합·구간별 점수 — 점수 비교 범위는 설계 결정 8)
- 기준 엔진: **PostgreSQL** — RDS가 지원하는 최신 메이저(architecture.md 2절, Extended Support 요금 회피). 16 이상에서 동작하는 기능만 쓴다. 인스턴스 `db.t4g.micro`, gp2 20GB, Single-AZ.
- 마이그레이션: Flyway (`backend/src/main/resources/db/migration/V1__init.sql`) — 이 문서와 DDL이 다르면 DDL을 고친다. 아직 운영 데이터가 없으므로 0.4.0까지는 `V1__init.sql`을 이 문서대로 다시 쓴다(배포 후에는 새 버전 파일로만 바꾼다).
- JPA: `ddl-auto=validate`, enum은 `@Enumerated(EnumType.STRING)` + DB `CHECK` 제약, 시간은 `Instant` ↔ `timestamptz`, `hibernate.jdbc.time_zone=UTC`
- 이 DB는 **백엔드만 읽고 쓴다.** AI(Lambda, VPC 밖)·프론트는 DB에 직접 접근하지 않는다(결정 003 D1).
- 결과 반영: S3 `ObjectCreated` 이벤트 → SQS `golf-analysis-result-events` → 백엔드 롱 폴링 소비(결정 003 D1·D2, 아래 "결과 반영" 절).

## 공통 규칙

| 항목 | 규칙 |
|---|---|
| PK | `uuid`. 컬럼명은 `<엔터티>_id` (예 `analysis_id`, `video_id`) — JSON 필드명(`analysisId`, `videoId`)과 1:1 대응 |
| ID 생성 | **애플리케이션에서 UUID v4 생성** (`UUID.randomUUID()`, 문자열화 시 소문자). S3 키·SQS 메시지에 ID가 DB 저장 전부터 필요하기 때문 |
| 시간 | `timestamptz`, UTC 저장 |
| enum | `varchar(32)` 이하 + `CHECK (col IN (...))`. PostgreSQL native enum은 변경이 번거로워 쓰지 않는다 |
| 감사 컬럼 | `created_at`(필수), 변경되는 테이블만 `updated_at` |
| S3 위치 | **키만 저장**하고 버킷 이름은 환경변수 `APP_S3_BUCKET`(architecture.md 7.1, Lambda의 `S3_MEDIA_BUCKET`과 같은 값)으로 관리. 데이터 버킷은 `golf-media-{accountId}` 하나(s3-keys.md 1절) |

## ERD

```mermaid
erDiagram
    APP_USER ||--o{ SWING_VIDEO : uploads
    SWING_VIDEO ||--o{ ANALYSIS_JOB : "analyzed by"
    ANALYSIS_JOB |o--o{ ANALYSIS_JOB : "baseline of"
    ANALYSIS_JOB ||--o| ANALYSIS_RESULT : produces

    APP_USER {
        uuid user_id PK
        varchar display_name
        varchar handedness
        timestamptz created_at
    }
    SWING_VIDEO {
        uuid video_id PK
        uuid user_id FK
        varchar s3_key UK
        varchar original_file_name
        varchar content_type
        bigint file_size_bytes
        varchar upload_status
        timestamptz uploaded_at
        timestamptz created_at
        timestamptz updated_at
    }
    ANALYSIS_JOB {
        uuid analysis_id PK
        uuid video_id FK
        varchar camera_view
        varchar club_type
        varchar handedness
        uuid baseline_analysis_id FK
        varchar status
        varchar failure_code
        varchar failure_message
        boolean failure_retryable
        varchar sqs_message_id
        timestamptz requested_at
        timestamptz published_at
        timestamptz completed_at
        bigint version
        timestamptz created_at
        timestamptz updated_at
    }
    ANALYSIS_RESULT {
        uuid analysis_id PK,FK
        varchar result_s3_key
        varchar detail_s3_key
        varchar result_schema_version
        varchar rules_version
        jsonb result_json
        timestamptz created_at
        timestamptz updated_at
    }
```

## 설계 결정

### 1. AnalysisJob을 SwingVideo와 분리, 분석 설정은 AnalysisJob에
- 영상 1 : 분석 N. 0.3.0에서는 비교 대상(프로 기준 스윙)이 없어졌지만, 같은 영상을 **다른 설정**(촬영 각도를 잘못 고른 경우의 재진단, 다른 클럽 범위, 다른 baseline과 비교)으로 다시 분석할 수 있어야 한다.
- 그래서 `camera_view`·`club_type`·`handedness`를 `swing_video`에서 **`analysis_job`으로 옮겼다**(0.2.x에서는 업로드 시 받음). 분석 결과는 이 세 값에 따라 적용 지표·기준 범위가 달라지므로(결정 004 D2) 결과와 같은 행에 있어야 추이·목록 필터가 단순하다.
- 분석 상태는 `analysis_job.status`에만 둔다. 업로드 진행 상태는 `swing_video.upload_status`(`AWAITING_UPLOAD`/`UPLOADED`)가 맡는다. 분석 레코드는 업로드 확인(`HeadObject`) **후에** 만들어지므로, "업로드 전·중"은 분석 상태가 아니라 영상 상태다.

### 2. 분석 상태의 의미 (결정 003 D5)

| 상태 | 의미 | 진입 시점 |
|---|---|---|
| `PENDING` | 분석 레코드를 만들었고 SQS 발행이 아직 끝나지 않음. 정상이면 수십 ms만 머문다 | `POST /videos/{videoId}/analyses`에서 행 생성·커밋 |
| `PROCESSING` | **백엔드가 SQS에 분석 요청을 발행함**(큐 대기 + Lambda 처리 중을 구분하지 않는다. Lambda의 처리 시작 알림 `status.json`은 없다) | `SendMessage` 성공 직후 `published_at`·`sqs_message_id`와 함께 갱신 |
| `COMPLETED` | `result.json` 이벤트를 반영함 | 결과 큐 소비 (이미 `FAILED`여도 `result.json`이 오면 이 상태로 바뀐다) |
| `FAILED` | `error.json` 이벤트를 반영했거나, 백엔드가 실패로 판정함(발행 실패, 타임아웃, 결과 파일 불량) | 결과 큐 소비 / 발행 실패 / 스위퍼 |

허용 전이: `PENDING → PROCESSING → COMPLETED|FAILED`, `PENDING → COMPLETED|FAILED`(발행 직후 갱신이 커밋되기 전에 결과가 도착한 경우·발행 실패), **`FAILED → COMPLETED`**(아래 규칙).

**결과 우선순위 규칙(s3-keys.md 2절·architecture.md와 같은 문장)**: **`result.json`(COMPLETED)이 항상 우선한다. 이미 `FAILED`여도 `result.json`이 오면 `COMPLETED`로 덮어쓴다. `COMPLETED`인 작업에 `error.json`이 와도 무시한다.**
- `FAILED`의 원인(`error.json`, `ANALYSIS_TIMEOUT`, `QUEUE_PUBLISH_FAILED`, `RESULT_INVALID`)과 관계없이 같다. `FAILED → COMPLETED`로 바꿀 때 `failure_code`·`failure_message`·`failure_retryable`을 NULL로 지운다(아래 CHECK 제약).
- 그 밖에는 종료 상태를 바꾸지 않는다: `COMPLETED`에 `result.json`이 다시 오면 무시(같은 analysisId 재실행은 같은 내용), `FAILED`에 `error.json`이 와도 무시(처음 기록한 실패 사유 유지).

### 3. 분석 결과: `result.json` 전체를 DB(JSONB)에, `detail.json`은 S3 참조, 비정규화 컬럼 없음
- AI 계약에서 결과가 파일로 나뉜다: `results/{analysisId}/result.json`(진단 요약·지표별 판정 `checks[]`·경고·선택 `baselineComparison`, 수십 KB 이하), `results/{analysisId}/detail.json`(프레임별 데이터, `result.json.detailRef.key`가 가리킴), `results/{analysisId}/pose.json`(사용자 포즈 시퀀스, 나중에 baseline으로 쓰임).
- **`result.json`은 통째로 `analysis_result.result_json`(JSONB)에 저장**한다. 결과 조회 API는 이 JSON을 **그대로** 응답의 `result`로 내보낸다(S3를 다시 읽지 않음).
- **`detail.json`은 DB에 넣지 않고 키(`detail_s3_key`)만** 저장한다. 프론트에는 presigned GET URL을 주고 브라우저가 S3에서 직접 받는다(EC2 메모리·전송량 절약).
- **결과 구조에 의존하지 않는다.** 진단 내용의 구조는 AI 소유 계약(`analysis-result.schema.json` 0.4.x, `contracts/rules/swing-metrics.catalog.json` 0.2.x)이고, JSONB라 구조가 바뀌어도 마이그레이션이 필요 없다. 백엔드가 해석하는 필드는 다음뿐이다.
  | 필드 | 쓰임 |
  |---|---|
  | `schemaVersion` | 지원 범위 검사(현재 `0.4.x` + 전환기 `0.3.x`, 아래 "결과 반영" 5), `result_schema_version` 저장 |
  | `analysisId`, `status` | 파일-분석 일치, `COMPLETED` 확인 |
  | `detailRef.key` | `detail_s3_key` 저장·presigned URL |
  | `summary` | 목록 API에서 일부만 **골라 담아** 전달: `overallScore`, `overallUnavailableReason`, `overallUnavailableMessage`, `verdictCounts`, `phaseScores[].phaseId/label/score/unavailableReason`(API `AnalysisListSummary`, AI 요청 BE-005-5). 값은 계산·검증하지 않는다. 결과 조회 API는 `summary` 전체(`phaseScores[].deductions`, `topImprovements` 포함)를 그대로 전달 |
  | `checks[].metricId` | 지표 추이 API의 SQL 필터(아래 4)에서만 씀. 나머지 `checks[]` 필드(`value`, `unit`, `verdict`, `confidence` 등)는 그대로 전달. AI 0.3.1부터 한 결과 안에서 유일 |
  | `pipeline.rulesVersion` | 반영 시 `analysis_result.rules_version`에 저장. 목록·추이 응답의 `rulesVersion`·`rulesLine`(major.minor)과 `rulesLine` 필터, 목록 `scoreScheme` 결정에 씀(설계 결정 8) |
- **비정규화 컬럼(종합 점수·판정 개수 등)은 두지 않는다.** 0.2.x의 `overall_score` 컬럼도 삭제했다. (0.4.0의 `rules_version`은 진단 값이 아니라 결과 메타데이터라 `result_schema_version`처럼 컬럼으로 둔다 — 설계 결정 8)
  - 이유: (1) 사용자 1명·분석 수백 건 규모라 목록 20행마다 `result_json -> 'summary'`를 꺼내는 비용은 무시할 만하다. (2) 004 전환으로 AI의 요약 구조(종합 점수가 있을지, 판정 등급 이름이 무엇일지)가 아직 확정되지 않았고, 컬럼을 두면 그 구조가 바뀔 때마다 DB 마이그레이션과 재반영이 필요하다. (3) 현재 이 값들로 정렬·필터하는 API가 없다.
  - 재도입 조건: 요약 값으로 **정렬·필터**하는 API가 생기거나 분석 수가 수천 건을 넘어 목록이 느려지면, 그때 AI 스키마에서 확정된 필드만 nullable 컬럼으로 추가하고 반영 시 함께 채운다(기존 행은 `result_json`에서 일괄 갱신).
  - 0.4.0 재검토(결정 005, AI 요청 BE-005-4): 종합 점수가 정수(nullable)로 확정됐지만 **점수로 정렬·필터하는 API는 여전히 없으므로** `overall_score` 컬럼은 다시 두지 않는다. 재도입한다면 `overall_score smallint NULL CHECK (overall_score BETWEEN 0 AND 100)`로, **규칙 0.2.x 이상 결과에만 채우고**(0.1.x의 통과율은 넣지 않음) 정렬·비교는 항상 `rules_version`의 major.minor가 같은 행끼리만 한다.
- S3 `results/`는 수명주기로 지우지 않으므로(s3-keys.md 6절) S3가 원본(source of truth)이고 DB는 복사본이다. 필요하면 S3에서 재반영할 수 있다.

### 4. 지표 추이는 JSONB 조회로 (별도 테이블 없음)
- `GET /metrics/{metricId}/history`는 `analysis_result.result_json`에서 `checks[]` 중 `metricId`가 같은 항목을 꺼낸다. 지표 값을 행으로 펼친 테이블(`analysis_metric_value` 등)은 1인용 규모에 과설계이고, AI의 `checks[]` 항목 구조에 DB가 묶이게 되므로 두지 않는다.
- 쿼리 개요(PostgreSQL 16):
  ```sql
  SELECT j.analysis_id, j.video_id, j.camera_view, j.club_type, j.requested_at, j.completed_at,
         r.result_schema_version,
         r.rules_version,                                                     -- = result_json #>> '{pipeline,rulesVersion}' (반영 시 복사)
         jsonb_path_query_first(r.result_json, '$.checks[*] ? (@.metricId == $m)', jsonb_build_object('m', :metricId)) AS check_item   -- checks[] 항목 하나(metricId 유일)
  FROM analysis_job j JOIN analysis_result r USING (analysis_id)
  WHERE j.status = 'COMPLETED'
    AND (:cameraView IS NULL OR j.camera_view = :cameraView)
    AND (:clubType IS NULL OR j.club_type = :clubType)
    AND (:rulesLine IS NULL OR r.rules_version LIKE :rulesLine || '.%')    -- rulesLine 필터(설계 결정 8)
    AND jsonb_path_exists(r.result_json, '$.checks[*] ? (@.metricId == $m)', jsonb_build_object('m', :metricId))
  ORDER BY j.completed_at DESC
  LIMIT :limit;   -- 응답은 애플리케이션에서 오름차순으로 뒤집는다
  ```
- JSON 경로는 AI 결과 0.3.x·0.4.x 공통 필드 이름이다: `$.checks[*].metricId`(지표 ID), `$.pipeline.rulesVersion`. 꺼낸 `check_item`(`metricId`, `value`, `unit`, `verdict`, `confidence` 등)은 그대로 API `MetricHistoryItem.check`로 나간다. `checks[].metricId`는 한 결과 안에서 유일하므로(AI 0.3.1) `jsonb_path_query_first`로 충분하다.
- 인덱스: 현재 규모에서는 순차 스캔으로 충분해 두지 않는다. 느려지면 `CREATE INDEX ... ON analysis_result USING gin (result_json jsonb_path_ops)`를 추가한다(`@?` 연산자로 쿼리 변경).

### 5. baseline(이전 내 분석과 비교, 결정 004 D4)
- `analysis_job.baseline_analysis_id`는 같은 테이블을 가리키는 자기 참조 FK(nullable). baseline 포즈 시퀀스의 위치는 규칙으로 정해지므로(`results/{baseline_analysis_id}/pose.json`) 키 컬럼을 따로 두지 않는다.
- 요청 시 검증(API `POST /videos/{videoId}/analyses`): 같은 사용자(영상 조인), `status = COMPLETED`, `camera_view` 일치, `analysis_result.result_schema_version`이 `0.3.0` 이상(0.3 이후 Lambda가 만든 결과만 `pose.json`이 보장됨, AI 요청 BE-004-2), S3 `HeadObject`로 `pose.json` 존재. **DB 제약으로 강제하지 않는다**(요청 시점 조건이라 이후 상태와 무관). 요청 시 `COMPLETED`였던 baseline은 이후 바뀌지 않는다(COMPLETED는 종료 상태).
- baseline은 두 층에서 확인한다: 백엔드가 분석 요청 시 422(BASELINE_NOT_FOUND·BASELINE_NOT_COMPLETED·BASELINE_VIEW_MISMATCH·BASELINE_POSE_UNAVAILABLE)로 사전 검증하고, 통과한 뒤에도 Lambda 실행 시점에 baseline pose.json을 읽지 못하거나 형식·촬영 각도가 맞지 않으면 분석을 실패시키지 않고 비교만 건너뛰어 result.json 경고(BASELINE_*)로 알린다.
- `ON DELETE SET NULL`: 현재 삭제 기능은 없지만, 나중에 분석을 지우더라도 그것을 baseline으로 쓴 분석의 결과(이미 계산된 `baselineComparison`)는 남긴다.

### 6. 사용자 테이블은 유지하되 최소화
- 사용자는 1명(Flyway 시드로 1행 삽입, `user_id`는 고정 UUID). 로그인 없음.
- 그래도 테이블을 두는 이유: S3 키 `uploads/{userId}/...`에 필요하고, 나중에 다중 사용자로 확장할 때 FK 구조를 바꾸지 않아도 된다.

### 7. 동시성·중복
- `analysis_job.version`으로 JPA 낙관적 락(`@Version`). 결과 반영·발행 후 갱신·타임아웃 스위퍼가 동시에 같은 행을 바꾸는 경우를 막는다. 충돌하면 결과 큐 메시지는 삭제하지 않고 다음 수신에서 다시 처리한다.
- 발행 후 `PENDING → PROCESSING` 갱신은 조건부(`WHERE status = 'PENDING'`)로 한다. 결과가 먼저 반영돼 종료 상태가 됐으면 아무것도 바꾸지 않는다.
- 진행 중인 동일 분석 중복 생성 방지: 부분 유니크 인덱스(아래). "동일"은 같은 영상 + 같은 설정(`camera_view`, `club_type`, `handedness`, `baseline_analysis_id`(NULL 포함))이다.

### 8. 점수 비교 범위: `rules_version` (결정 005, AI 요청 BE-005-4·5·6)
- 규칙 0.1.x(결과 0.3.x)의 `summary.overallScore`는 **규칙 통과율**(실수), 규칙 0.2.x(결과 0.4.x)는 **구간 가중 점수**(정수)라 공식이 다르다. 같은 축에서 비교·정렬하면 안 된다.
- `analysis_result.rules_version`(= `pipeline.rulesVersion`)을 컬럼으로 저장하고, API의 `rulesLine`은 그 major.minor다(애플리케이션에서 계산, 컬럼으로 두지 않음).
  - 목록·추이의 `rulesLine` 필터는 `rules_version LIKE :rulesLine || '.%'`(`:rulesLine`은 API에서 `^\d+\.\d+$`로 검사한 뒤 바인딩).
  - 목록 요약의 `scoreScheme`: rulesLine `0.1` → `LEGACY_PASS_RATE`(`overallScore`를 null로, `phaseScores`를 빈 배열로 내보냄), `0.2` → `PHASE_WEIGHTED`(`result_json -> 'summary'`에서 골라 담음). 모르는 rulesLine이 생기면 코드에 매핑을 추가한다(그전까지는 점수 없이 `LEGACY_PASS_RATE`와 같이 처리).
  - 점수 정렬 API는 두지 않는다(목록은 `requested_at DESC` 고정).
- 목록 쿼리 개요:
  ```sql
  SELECT j.*, r.result_schema_version, r.rules_version,
         r.result_json -> 'summary' -> 'overallScore'             AS overall_score,      -- PHASE_WEIGHTED일 때만 응답에 씀
         r.result_json -> 'summary' -> 'overallUnavailableReason' AS overall_reason,
         r.result_json -> 'summary' -> 'overallUnavailableMessage' AS overall_message,
         r.result_json -> 'summary' -> 'verdictCounts'            AS verdict_counts,
         r.result_json -> 'summary' -> 'phaseScores'              AS phase_scores        -- 애플리케이션에서 phaseId·label·score·unavailableReason만 남김
  FROM analysis_job j LEFT JOIN analysis_result r USING (analysis_id)
  WHERE (:status IS NULL OR j.status = :status)
    AND (:cameraView IS NULL OR j.camera_view = :cameraView)
    AND (:clubType IS NULL OR j.club_type = :clubType)
    AND (:rulesLine IS NULL OR r.rules_version LIKE :rulesLine || '.%')
  ORDER BY j.requested_at DESC
  LIMIT :size OFFSET :page * :size;
  ```
  `phaseScores[].deductions`·`topImprovements`·`checks`는 읽지 않으므로 목록 응답은 항목당 약 0.8KB다(`summary` 전체는 약 4KB, `result_json` 전체는 약 11KB).
- 이미 저장된 `rules_version`이 0.1.x인 행은 그대로 둔다. `result_json`의 `checks[].value`·`range`로 0.2.0 점수를 다시 계산할 수 있지만(AI 설계상 재현 가능) 1차에서는 하지 않는다.

## 테이블 정의

### app_user

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| user_id | uuid | PK | 사용자 ID. 시드 1행 |
| display_name | varchar(50) | NOT NULL | 표시 이름 |
| handedness | varchar(8) | NOT NULL, DEFAULT 'RIGHT', CHECK IN ('RIGHT','LEFT') | 기본 타석 방향. 분석 요청에 `handedness`가 없을 때 `analysis_job.handedness`의 기본값 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |

### swing_video

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| video_id | uuid | PK | `videoId` |
| user_id | uuid | NOT NULL, FK → app_user | |
| s3_key | varchar(512) | NOT NULL, UNIQUE | `uploads/{userId}/{videoId}.{mp4\|mov}` (확장자는 `content_type`으로 결정) |
| original_file_name | varchar(255) | NOT NULL | 표시용. S3 키에는 쓰지 않는다 |
| content_type | varchar(64) | NOT NULL, CHECK IN ('video/mp4','video/quicktime') | |
| file_size_bytes | bigint | NOT NULL, CHECK (file_size_bytes BETWEEN 1 AND 209715200) | presigned PUT의 `Content-Length`로 서명한 값(결정 003 D3). 업로드 확인 시 HeadObject `ContentLength`와 비교 |
| upload_status | varchar(16) | NOT NULL, CHECK IN ('AWAITING_UPLOAD','UPLOADED') | |
| uploaded_at | timestamptz | NULL | 업로드 확인 시각 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | presigned URL 발급 시각 |
| updated_at | timestamptz | NOT NULL, DEFAULT now() | |

- 0.3.0: `camera_view`·`club_type`·`handedness`를 삭제하고 `analysis_job`으로 옮겼다(설계 결정 1).
- `INDEX (user_id, created_at DESC)`
- `AWAITING_UPLOAD`로 24시간 넘게 남은 행은 정리 배치(`@Scheduled`, 하루 1회)가 삭제한다. S3에 올라갔지만 확인되지 않은 객체는 `uploads/` 30일 수명주기에 맡긴다.
- 원본 영상은 S3 수명주기로 **생성 30일 후 삭제**된다(s3-keys.md 6절). DB 행은 남기고, 결과 조회 시 `HeadObject`로 확인해 `videoAvailable`을 계산한다(별도 컬럼 없음). 삭제된 영상으로 새 분석을 요청하면 `409 UPLOAD_NOT_FOUND`. 이미 끝난 분석의 `pose.json`은 `results/`에 남으므로 baseline으로는 계속 쓸 수 있다.

### analysis_job

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| analysis_id | uuid | PK | `analysisId`. SQS 메시지·S3 결과 prefix에 그대로 쓰임 |
| video_id | uuid | NOT NULL, FK → swing_video ON DELETE CASCADE | |
| camera_view | varchar(16) | NOT NULL, CHECK IN ('FACE_ON','DOWN_THE_LINE') | 분석 요청 값. 메시지 `cameraView`. 적용 지표 집합을 정한다 |
| club_type | varchar(8) | NOT NULL, CHECK IN ('DRIVER','IRON','WEDGE') | 분석 요청 값. 메시지 `clubType` |
| handedness | varchar(8) | NOT NULL, CHECK IN ('RIGHT','LEFT') | 분석 요청 값, 없으면 `app_user.handedness`. 메시지 `handedness.user` |
| baseline_analysis_id | uuid | NULL, FK → analysis_job(analysis_id) ON DELETE SET NULL, CHECK (baseline_analysis_id <> analysis_id) | (선택) 비교 기준 이전 분석. 메시지 `baseline.analysisId`(설계 결정 5) |
| status | varchar(16) | NOT NULL, CHECK IN ('PENDING','PROCESSING','COMPLETED','FAILED') | 의미는 설계 결정 2 |
| failure_code | varchar(64) | NULL | FAILED 사유 코드. `error.json`의 `errorCode`(AI 소유 `analysis-error.schema.json` `$defs/errorCode`) 또는 백엔드 전용 코드 `ANALYSIS_TIMEOUT`, `QUEUE_PUBLISH_FAILED`, `RESULT_INVALID`. AI가 코드를 바꿔도 마이그레이션이 필요 없도록 CHECK를 두지 않는다 |
| failure_message | varchar(500) | NULL | 사용자 표시용 한국어 메시지(`error.json`의 `message` 그대로 — AI 스키마가 500자 이내로 보장. 초과분은 방어적으로 잘라 저장) |
| failure_retryable | boolean | NULL | 같은 영상으로 다시 요청하면 성공 가능성이 있는지(`error.json`의 최상위 `retryable`). 백엔드 코드: `ANALYSIS_TIMEOUT`·`QUEUE_PUBLISH_FAILED` = true, `RESULT_INVALID` = false |
| sqs_message_id | varchar(128) | NULL | SQS 발행 응답의 MessageId(추적용) |
| requested_at | timestamptz | NOT NULL | 생성 시각. SQS 메시지 `requestedAt`과 같은 값 |
| published_at | timestamptz | NULL | SQS 발행 성공 시각 = `PROCESSING` 진입 시각. 타임아웃 스위퍼 기준 |
| completed_at | timestamptz | NULL | COMPLETED/FAILED 진입 시각 |
| version | bigint | NOT NULL, DEFAULT 0 | 낙관적 락 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |
| updated_at | timestamptz | NOT NULL, DEFAULT now() | |

- `CHECK ((status = 'FAILED') = (failure_code IS NOT NULL))`
- `CHECK ((status = 'FAILED') = (failure_retryable IS NOT NULL))`
- `published_at`에는 CHECK를 두지 않는다. `PENDING → COMPLETED|FAILED` 경로(발행 후 갱신보다 결과가 먼저 반영된 경우, 발행 실패)에서는 NULL로 남을 수 있다.
- `INDEX (requested_at DESC)` — 내 분석 목록(사용자 1명이라 user 조건은 video 조인으로 충분). `camera_view`·`club_type` 필터는 행 수가 적어 인덱스 없이 처리
- `INDEX (status) WHERE status IN ('PENDING','PROCESSING')` — 타임아웃 스위퍼가 진행 중인 작업만 조회
- `INDEX (baseline_analysis_id) WHERE baseline_analysis_id IS NOT NULL` — FK 대상 행 삭제 시 `SET NULL` 처리용
- 진행 중 동일 분석 중복 방지(부분 유니크 인덱스, PostgreSQL 15+ `NULLS NOT DISTINCT`로 baseline 없음끼리도 같은 값 취급):
  ```sql
  CREATE UNIQUE INDEX ux_analysis_job_in_progress
    ON analysis_job (video_id, camera_view, club_type, handedness, baseline_analysis_id) NULLS NOT DISTINCT
    WHERE status IN ('PENDING', 'PROCESSING');
  ```

### analysis_result

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| analysis_id | uuid | PK, FK → analysis_job ON DELETE CASCADE | 1:1. COMPLETED일 때만 행이 존재 |
| result_s3_key | varchar(512) | NOT NULL | `results/{analysisId}/result.json` |
| detail_s3_key | varchar(512) | NOT NULL | `result.json`의 `detailRef.key` (보통 `results/{analysisId}/detail.json`). `results/{analysisId}/`로 시작하지 않으면 `RESULT_INVALID` |
| result_schema_version | varchar(16) | NOT NULL | `result.json`의 `schemaVersion`(0.4.x, 과거 0.3.x) |
| rules_version | varchar(16) | NOT NULL, CHECK (rules_version ~ '^[0-9]+\.[0-9]+\.[0-9]+$') | `result.json`의 `pipeline.rulesVersion`(= 카탈로그 `catalogVersion`). 점수 비교 범위(`rulesLine` = major.minor)용(설계 결정 8) |
| result_json | jsonb | NOT NULL | `result.json` 원문 전체(0.4.0 예시 약 11KB). 결과 조회 API의 `result`, 목록의 `summary`(일부만), 추이의 `check`가 여기서 나온다. 256KB를 넘으면 거부하지 않고 경고 로그만 남긴다 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |
| updated_at | timestamptz | NOT NULL, DEFAULT now() | `COMPLETED`는 덮어쓰지 않으므로 현재 갱신 경로 없음(S3에서 수동 재반영할 때만) |

- 0.3.0: `overall_score` 삭제(설계 결정 3). 0.4.0: `rules_version` 추가(설계 결정 8), `overall_score`는 다시 두지 않음.
- `INDEX`는 두지 않는다(`rules_version` 필터는 수백 행 순차 스캔으로 충분).
- JPA 매핑: `@JdbcTypeCode(SqlTypes.JSON) JsonNode resultJson` (Hibernate 6). 백엔드는 설계 결정 3 표의 필드만 해석한다.

## 결과 반영 (결정 003 D1·D2)

### 구성
- **`ResultEventConsumer`**: 결과 큐 `golf-analysis-result-events`(환경변수 `APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL`)를 `ReceiveMessage(WaitTimeSeconds=20, MaxNumberOfMessages=10)` 루프로 **롱 폴링**한다. 전용 스레드 1개(가상 스레드 또는 `SmartLifecycle`), 애플리케이션 종료 시 현재 배치를 끝내고 멈춘다. 큐 가시성 타임아웃은 60초(architecture.md 6.2)이므로 메시지 1개 처리는 수 초 안에 끝나야 한다.
- **`AnalysisResultIngestionService`**: DB 갱신은 이 서비스로만 한다. 소비자·스위퍼·발행부가 모두 이것을 부른다.

```java
public interface AnalysisResultIngestionService {
    // PENDING -> PROCESSING (SQS 발행 직후). status가 PENDING이 아니면 아무것도 안 함
    void markPublished(UUID analysisId, String sqsMessageId, Instant publishedAt);
    // result.json 반영 -> COMPLETED. COMPLETED면 무시, FAILED면 COMPLETED로 덮어씀(failure_* NULL)
    void applyResult(UUID analysisId, ResultDocument result);
    // error.json(errorCode, message, retryable) 반영 또는 백엔드 판정 -> FAILED. 종료 상태(COMPLETED/FAILED)면 무시
    void markFailed(UUID analysisId, String errorCode, String message, boolean retryable);
}
```

### 메시지 1개 처리 순서
1. 본문에 `Records`가 없으면(`s3:TestEvent` 등) 로그만 남기고 **삭제**.
2. 각 `Records[]`에 대해 `s3.object.key`를 URL 디코딩하고 `^results/{uuid}/(result|error)\.json$`로 파싱. 맞지 않으면 경고 로그 후 건너뜀. `s3.bucket.name`이 `APP_S3_BUCKET`과 다르면 건너뜀.
3. `analysisId`가 DB에 없으면 경고 로그 후 건너뜀(삭제된 분석 등).
4. 우선순위 규칙(설계 결정 2)에 따라 반영할 필요가 없으면 **S3를 읽지 않고** 건너뜀: 작업이 `COMPLETED`이면(파일 종류 무관), 또는 `FAILED`인데 파일이 `error.json`이면. `FAILED`인데 `result.json`이면 계속 진행한다(멱등: 같은 이벤트 2회, Lambda 재실행으로 같은 키 덮어쓰기).
5. S3 `GetObject`로 파일을 읽는다(둘 다 수십 KB 이하라 전체를 읽는다).
   - `result.json`: `analysisId` 일치, `schemaVersion`이 지원 범위(1.0 이후 major, 0.x 동안 major.minor — **현재 `0.4.x`, 전환기 동안 `0.3.x`도 수용**)에 있음, `status == COMPLETED`, `detailRef.key` 존재, `pipeline.rulesVersion`이 `x.y.z` 문자열(→ `rules_version`) → `applyResult`. 검증 실패 → `markFailed(RESULT_INVALID, retryable=false)`.
     진단 내용(`summary`, `checks[]`, `baselineComparison` 등)은 **검증하지 않고** 그대로 저장한다(AI 스키마 책임). 단 `checks`가 있으면 배열인지, `summary`가 있으면 객체인지, 0.4.x면 `summary.phaseScores`가 배열인지만 확인해 목록·추이 API가 깨지지 않게 한다(아니면 `RESULT_INVALID`).
     **배포 순서(결정 005, AI 요청 BE-005-3)**: 0.4.x를 받는 백엔드를 **먼저** 배포하고 그다음 Lambda 0.4를 배포한다(반대면 0.4 결과가 `RESULT_INVALID`). 전환기 `0.3.x` 수용은 Lambda 0.4 배포 후 분석 요청 큐가 빈 뒤(재시도 최악 90분) 다음 백엔드 버전에서 뺀다. 이미 저장된 0.3.x 행은 계속 읽는다.
   - `error.json`(형식: AI 소유 `analysis-error.schema.json`): `analysisId` 일치, `status == FAILED`, 최상위 필드 `errorCode`·`message`·`retryable`을 읽어 → `markFailed(errorCode, message, retryable)`. `occurredAt`·`attempt`·`detail` 등 나머지 필드는 로그에만 남긴다. 파싱 실패·필수 필드 누락 → `markFailed(RESULT_INVALID, retryable=false)`.
   - `result.json`인데 `status != COMPLETED`는 계약에 없으므로 `RESULT_INVALID`로 처리한다.
   - 버전이 지원 범위 밖(예: 0.2.x 프로 비교 결과, 아직 모르는 0.5.x)이면 저장하지 않고 `RESULT_INVALID`로 FAILED 처리한다. 원본은 S3 `results/`에 남으므로 백엔드를 고친 뒤 재반영할 수 있다.
6. **DB 커밋 후** `DeleteMessage`. 순서가 반대면 장애 시 결과가 유실된다.
7. 일시 오류(S3 5xx·스로틀, DB 연결 실패, 낙관적 락 충돌)는 메시지를 지우지 않는다 → 가시성 타임아웃(60초) 뒤 재수신, 5회 실패 시 결과 큐 DLQ(알람 `golf-result-events-dlq-not-empty`). S3 `NoSuchKey`(이벤트 후 객체 삭제)는 영구 오류로 보고 경고 로그 후 삭제한다.

중복 결과 정책: **`result.json`(COMPLETED)이 항상 우선. 이미 FAILED여도 result.json이 오면 COMPLETED로 덮어쓴다. COMPLETED인 작업에 error.json이 와도 무시.** 그 밖의 중복(`COMPLETED`에 `result.json` 재도착, `FAILED`에 `error.json` 재도착)은 무시한다(설계 결정 2).

### 타임아웃 스위퍼 (`@Scheduled(fixedDelay = 60s)`)
이벤트 유실·Lambda 크래시(DLQ행)는 결과 파일이 생기지 않으므로 아무 신호도 오지 않는다. 그래서 스위퍼가 정리한다.

| 대상 | 조건 | 처리 |
|---|---|---|
| `PROCESSING` | `published_at + APP_ANALYSIS_TIMEOUT`(ISO-8601 Duration, 기본 **`PT120M`** = 120분) 경과 | `markFailed(ANALYSIS_TIMEOUT, "분석 시간이 초과되었습니다…", retryable=true)` |
| `PENDING` | `requested_at + 10분` 경과(발행 직전 프로세스 종료 등) | `markFailed(QUEUE_PUBLISH_FAILED, …, retryable=true)` |

- 120분 근거: 분석 요청 큐 가시성 타임아웃 1800초 × `maxReceiveCount` 3 = 최악 90분 뒤 DLQ로 간다(architecture.md 6.1·6.4). 그 전에 FAILED로 바꾸면 정상 재시도 중인 작업을 잘못 실패시킨다. 큐 설정이 바뀌면 `APP_ANALYSIS_TIMEOUT ≥ 가시성 타임아웃 × maxReceiveCount + 여유`로 맞춘다.
- 스위퍼가 FAILED로 바꾼 뒤 늦게 `result.json`이 오면 우선순위 규칙(설계 결정 2)으로 `COMPLETED`가 된다. 늦게 온 `error.json`은 무시된다.
- EC2 1대 기준. 다중 인스턴스가 되면 ShedLock 등이 필요하다(현재 범위 밖).

### 로컬 개발·테스트
- 결과 큐에 S3 이벤트 형식 JSON을 직접 넣어 검증한다. 샘플(`result.json` 생성, `error.json` 생성, `s3:TestEvent`)은 `backend/src/test/resources/sqs/`에 둔다. LocalStack S3 → SQS 알림은 선택.
- `result.json` 샘플은 AI의 `analysis-result.example.json`(0.4.x)을 복사해 쓴다. 전환기 수용 테스트용으로 0.3.x 샘플(규칙 0.1.x, `scoreScheme = LEGACY_PASS_RATE`)도 하나 둔다. 백엔드 테스트는 진단 필드 값에 단정(assert)하지 않고 "그대로 전달되는지"만 확인한다.

## MySQL을 택할 경우 차이 (한 줄 요약)

`uuid`→`BINARY(16)`(또는 `CHAR(36)`), `jsonb`→`JSON`, `timestamptz`→`DATETIME(3)`(UTC 고정), **부분 인덱스·`NULLS NOT DISTINCT`·`jsonb_path_*` 미지원**이라 진행 중 중복 방지는 애플리케이션 검사(+`SELECT ... FOR UPDATE`), 지표 추이는 `JSON_TABLE`로 대체해야 한다. (결정 002·클라우드 요청 B5에 따라 PostgreSQL로 확정)

## 보류된 설계: 프로 골퍼·기준 스윙 (결정 004 D3, 1차 범위 밖)

0.2.x에는 프로 비교를 위해 `pro_golfer`(프로 목록: 이름·국가·손잡이·표시 순서)와 `reference_swing`(프로별 기준 포즈 시퀀스: `pro_golfer_id` FK, `camera_view`, `club_type`, `handedness`, `pose_s3_key` = `references/{proGolferId}/{referenceSwingId}/pose.json`, 선택 `source_video_s3_key` = `.../source.{ext}`, `fps`·`frame_count`·`duration_sec`, `active`, 활성 행 기준 `(pro_golfer_id, camera_view, club_type)` 부분 유니크) 두 테이블을 두고, `analysis_job.reference_swing_id`(NOT NULL FK)로 비교 대상을 가리켰다. ID는 AI 기준 시퀀스 배치가 만든 값을 시드 SQL로 넣었고, 분석 요청 시 기준 스윙과 영상의 `cameraView` 일치를 검사(`422 VIDEO_REFERENCE_MISMATCH`)했다. 재도입할 때는 두 테이블을 그대로 되살리되 `analysis_job.reference_swing_id`는 **nullable**(baseline과 같은 선택 비교 대상)로 추가하고, 분석 요청 메시지에는 `baseline`과 같은 모양의 선택 `reference{referenceSwingId, bucket, key}`를, 결과 조회에는 기준 영상 presigned URL을 다시 넣는다. 영상 원본 확보·사용 권리가 해결되어야 한다(결정 004 배경). 0.2.1 전체 정의는 이 파일의 변경 이력 0.2.1 시점 버전을 참고한다.

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1.0 | 2026-12-01 | 초안 |
| 0.2.0 | 2026-12-21 | 결정 003 반영. 결과 반영을 SQS 결과 큐 롱 폴링으로 확정(S3 주기 폴링 전제 제거), 멱등 규칙·`ANALYSIS_TIMEOUT` 덮어쓰기 예외·스위퍼(PROCESSING 120분 / PENDING 10분) 명시. `analysis_job`: `started_at` → `published_at`(PROCESSING = SQS 발행), `failure_retryable` 추가, `failure_message` 1000자. `analysis_result`: `summary` → `result_json`(result.json 전체), `detail_s3_key`·`updated_at` 추가. `reference_swing`: `video_s3_key` → `source_video_s3_key`(source.{ext}), `duration_ms` → `duration_sec`, `handedness` 추가, 유일성을 활성 행 부분 인덱스로. `swing_video`: `handedness` 추가, 크기 상한 209715200. 버킷 환경변수 `APP_S3_BUCKET` → `S3_MEDIA_BUCKET` |
| 0.2.1 | 2026-12-21 | **0.2.1 정합성 조정**(오케스트레이터). `error.json` 해석을 AI `analysis-error.schema.json` 최상위 필드(`errorCode`, `message`, `retryable`, `occurredAt`)로 고정, 0.1.0 중첩 `error` 호환 제거. 멱등 규칙을 "`result.json`(COMPLETED) 항상 우선, FAILED여도 덮어씀, COMPLETED에 온 `error.json` 무시"로 교체(`ANALYSIS_TIMEOUT` 단독 예외 삭제, `FAILED → COMPLETED` 전이 추가). 환경변수를 architecture.md 7.1 이름으로(`APP_S3_BUCKET`, `APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL`, `APP_ANALYSIS_TIMEOUT`=`PT120M`). `failure_message` varchar(500)(AI 스키마 상한과 일치). 결과 버전 검사를 0.x major.minor 규칙으로 |
| 0.3.0 | 2026-12-24 | **결정 004 반영.** `pro_golfer`·`reference_swing` 테이블과 `analysis_job.reference_swing_id` 삭제(→ "보류된 설계" 절). `camera_view`·`club_type`·`handedness`를 `swing_video`에서 `analysis_job`으로 이동(같은 영상을 다른 설정으로 재진단). `analysis_job.baseline_analysis_id`(자기 참조 FK, nullable, `ON DELETE SET NULL`) 추가와 baseline 검증 규칙(설계 결정 5). 진행 중 중복 방지 유니크 인덱스를 `(video_id, camera_view, club_type, handedness, baseline_analysis_id) NULLS NOT DISTINCT`로 변경. `analysis_result.overall_score` 삭제, 비정규화 컬럼을 두지 않는 근거·재도입 조건 명시(설계 결정 3). 지표 추이를 JSONB 조회로(설계 결정 4). 결과 버전 지원 범위 `0.3.x`, 백엔드가 해석하는 결과 필드 목록 갱신(`summary`는 전달만, `checks[].metricId`는 추이 필터만). ID 생성 예외(AI 배치 생성 ID) 삭제 |
| 0.3.1 | 2026-12-24 | **0.3.1 정합성 조정**(오케스트레이터). baseline 검증에 `result_schema_version` 0.3.0 이상 조건 추가(0.3 이후 Lambda 결과 = `pose.json` 보장), 백엔드 422 사전 검증 + Lambda `BASELINE_*` 경고 두 층 동작 문장 추가(설계 결정 5). 추이 쿼리에 `pipeline.rulesVersion` 추출 추가, JSON 경로가 AI 결과 0.3.x 실제 필드(`checks[].metricId`, `pipeline.rulesVersion`)임을 명시, `checks[].metricId` 유일성(AI 0.3.1) 반영(설계 결정 3·4). 진단 규칙 원본을 `contracts/rules/swing-metrics.catalog.json`으로 |
| 0.4.0 | 2026-12-28 | **결정 005 반영**(AI 결과 0.4.0·규칙 0.2.0, AI 요청 BE-005-3·4·5·6·7). 결과 반영 지원 범위 `0.4.x` + 전환기 `0.3.x`, 배포 순서(백엔드 → Lambda) 명시, 0.4.x는 `summary.phaseScores` 배열 확인. `analysis_result.rules_version`(NOT NULL, `pipeline.rulesVersion`) 추가 — 점수 비교 범위 `rulesLine`(major.minor) 필터·목록 `scoreScheme`(설계 결정 8). `overall_score`는 정렬·필터 API가 없어 재도입하지 않음(재도입 시 정수 nullable, 규칙 0.2.x 이상만, 같은 rulesLine끼리만 비교). 목록은 `summary`에서 종합·구간 점수 요약만 골라 담음(설계 결정 3·8). 추이 쿼리에 `rules_version`·`rulesLine` 필터. baseline 검증의 `0.3.0` 이상 조건은 유지(0.4.x 포함) |
