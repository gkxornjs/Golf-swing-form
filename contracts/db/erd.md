```
status: draft
owner: backend
version: 0.1.0
```

# DB 스키마 (ERD)

- 기준 엔진: **PostgreSQL 16** (RDS 프리티어 `db.t3.micro`/`db.t4g.micro`, 20GB)
- 마이그레이션: Flyway (`backend/src/main/resources/db/migration/V1__init.sql`) — 이 문서와 DDL이 다르면 DDL을 고친다.
- JPA: `ddl-auto=validate`, enum은 `@Enumerated(EnumType.STRING)` + DB `CHECK` 제약, 시간은 `Instant` ↔ `timestamptz`, `hibernate.jdbc.time_zone=UTC`
- 이 DB는 **백엔드만 읽고 쓴다.** AI(Lambda)·프론트는 DB에 직접 접근하지 않는다(결정 001이 C안이 되지 않는 한).

## 공통 규칙

| 항목 | 규칙 |
|---|---|
| PK | `uuid`. 컬럼명은 `<엔터티>_id` (예 `analysis_id`, `video_id`) — JSON 필드명(`analysisId`, `videoId`)과 1:1 대응 |
| ID 생성 | **애플리케이션에서 UUID v4 생성** (`UUID.randomUUID()`). S3 키·SQS 메시지에 ID가 DB 저장 전부터 필요하기 때문 |
| 시간 | `timestamptz`, UTC 저장 |
| enum | `varchar(32)` + `CHECK (col IN (...))`. PostgreSQL native enum은 변경이 번거로워 쓰지 않는다 |
| 감사 컬럼 | `created_at`(필수), 변경되는 테이블만 `updated_at` |
| S3 위치 | **키만 저장**하고 버킷 이름은 환경변수(`APP_S3_BUCKET`)로 관리. 버킷이 하나라는 가정(클라우드 계약 확정 시 재확인) |

## ERD

```mermaid
erDiagram
    APP_USER ||--o{ SWING_VIDEO : uploads
    PRO_GOLFER ||--o{ REFERENCE_SWING : has
    SWING_VIDEO ||--o{ ANALYSIS_JOB : "analyzed by"
    REFERENCE_SWING ||--o{ ANALYSIS_JOB : "compared with"
    ANALYSIS_JOB ||--o| ANALYSIS_RESULT : produces

    APP_USER {
        uuid user_id PK
        varchar display_name
        varchar handedness
        timestamptz created_at
    }
    PRO_GOLFER {
        uuid pro_golfer_id PK
        varchar name
        varchar name_ko
        varchar country
        varchar handedness
        text description
        varchar profile_image_s3_key
        int display_order
        timestamptz created_at
        timestamptz updated_at
    }
    REFERENCE_SWING {
        uuid reference_swing_id PK
        uuid pro_golfer_id FK
        varchar camera_view
        varchar club_type
        varchar pose_s3_key
        varchar video_s3_key
        numeric fps
        int frame_count
        int duration_ms
        varchar pose_schema_version
        varchar source_note
        boolean active
        timestamptz created_at
        timestamptz updated_at
    }
    SWING_VIDEO {
        uuid video_id PK
        uuid user_id FK
        varchar s3_key UK
        varchar original_file_name
        varchar content_type
        bigint file_size_bytes
        varchar camera_view
        varchar club_type
        varchar upload_status
        timestamptz uploaded_at
        timestamptz created_at
        timestamptz updated_at
    }
    ANALYSIS_JOB {
        uuid analysis_id PK
        uuid video_id FK
        uuid reference_swing_id FK
        varchar status
        varchar failure_code
        varchar failure_message
        varchar sqs_message_id
        timestamptz requested_at
        timestamptz started_at
        timestamptz completed_at
        bigint version
        timestamptz created_at
        timestamptz updated_at
    }
    ANALYSIS_RESULT {
        uuid analysis_id PK,FK
        varchar result_s3_key
        varchar result_schema_version
        numeric overall_score
        jsonb summary
        timestamptz created_at
    }
```

## 설계 결정

### 1. AnalysisJob을 SwingVideo와 분리
- 같은 영상을 다른 기준 스윙(다른 프로, 같은 프로의 다른 스윙)과 다시 비교할 수 있어야 한다 → 영상 1 : 분석 N.
- 분석 상태(`PENDING`/`PROCESSING`/`COMPLETED`/`FAILED`)는 `analysis_job.status`에만 둔다. `swing_video`는 업로드 상태(`AWAITING_UPLOAD`/`UPLOADED`)만 가진다.

### 2. 분석 결과 상세는 S3 참조, DB에는 요약만 (JSONB)
- **상세(프레임별 관절 좌표·각도, DTW 정렬 경로 등)는 DB에 넣지 않고 `results/{analysisId}/result.json`을 S3 키로 참조**한다.
- **요약**(전체 점수, 구간별 점수 등 수 KB 이하)만 `analysis_result.summary`(JSONB)에 복사한다.
- 근거:
  - 크기: 프레임 수(60fps × 3~5초 ≈ 200~300프레임) × 관절 수 × (좌표+각도) × 사용자/프로 2벌이면 수백 KB~수 MB. 이를 JPA로 읽어 JSON으로 다시 쓰면 1GB EC2(JVM 힙 ~384MB)에서 메모리·GC 부담이 크다. presigned GET URL로 브라우저가 S3에서 직접 받게 하면 EC2를 거치지 않는다.
  - 결과 반영 방식(결정 001) 중 A안·B안 모두 Lambda가 `result.json`을 S3에 쓰는 것이 자연스러워, S3가 원본(source of truth)이 되고 DB는 인덱스 역할만 한다.
  - RDS 20GB, S3 5GB(프리티어) 중 대용량 데이터는 S3가 더 적합하고 수명주기 정책으로 정리도 쉽다.
  - 상세 구조는 AI 소유 계약이므로 DB 스키마가 AI 결과 포맷 변경에 끌려가지 않는다(요약은 JSONB라 구조 변경에도 마이그레이션 불필요).
- 대가: 결과 화면은 API 1회 + S3 GET 1회. S3 버킷 CORS에 GET 허용 필요(클라우드 요청).

### 3. 사용자 테이블은 유지하되 최소화
- 사용자는 1명(Flyway 시드로 1행 삽입, `user_id`는 고정 UUID). 로그인 없음.
- 그래도 테이블을 두는 이유: S3 키 `uploads/{userId}/...`에 필요하고, 나중에 다중 사용자로 확장할 때 FK 구조를 바꾸지 않아도 된다.

### 4. 동시성·중복
- `analysis_job.version`으로 JPA 낙관적 락(`@Version`). 결과 반영과 타임아웃 스위퍼가 동시에 같은 행을 바꾸는 경우를 막는다.
- 상태 전이는 `PENDING → PROCESSING → COMPLETED|FAILED`, `PENDING → COMPLETED|FAILED`만 허용. 종료 상태(`COMPLETED`/`FAILED`)에서는 바꾸지 않는다(결과 중복 수신 시 멱등 처리 근거).
- 진행 중인 동일 분석 중복 생성 방지: 부분 유니크 인덱스(아래).

## 테이블 정의

### app_user

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| user_id | uuid | PK | 사용자 ID. 시드 1행 |
| display_name | varchar(50) | NOT NULL | 표시 이름 |
| handedness | varchar(8) | NOT NULL, DEFAULT 'RIGHT', CHECK IN ('RIGHT','LEFT') | 타석 방향. 분석 시 좌우 반전 판단용(AI가 필요 여부 확인 중) |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |

### pro_golfer

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| pro_golfer_id | uuid | PK | `proGolferId` |
| name | varchar(100) | NOT NULL | 영문 이름 |
| name_ko | varchar(100) | NULL | 한글 이름 |
| country | varchar(3) | NULL | 국가 코드(예 KOR) |
| handedness | varchar(8) | NOT NULL, DEFAULT 'RIGHT', CHECK IN ('RIGHT','LEFT') | |
| description | text | NULL | 소개 |
| profile_image_s3_key | varchar(512) | NULL | 프로필 이미지 S3 키(선택) |
| display_order | int | NOT NULL, DEFAULT 0 | 목록 정렬 순서 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |
| updated_at | timestamptz | NOT NULL, DEFAULT now() | |

데이터 입력: 프로·기준 스윙은 관리 API 없이 **Flyway 시드 SQL**(`V2__seed_pro_golfers.sql` 등) 또는 AI 배치 스크립트 실행 후 PM이 SQL로 등록한다(1인 운영이라 관리자 화면은 만들지 않음).

### reference_swing

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| reference_swing_id | uuid | PK | `referenceSwingId` |
| pro_golfer_id | uuid | NOT NULL, FK → pro_golfer ON DELETE RESTRICT | |
| camera_view | varchar(16) | NOT NULL, CHECK IN ('FACE_ON','DOWN_THE_LINE') | `cameraView` |
| club_type | varchar(8) | NOT NULL, CHECK IN ('DRIVER','IRON','WEDGE') | `clubType` |
| pose_s3_key | varchar(512) | NOT NULL | 기준 포즈 시퀀스. `references/{proGolferId}/{referenceSwingId}/pose.json` |
| video_s3_key | varchar(512) | NULL | 기준 영상(나란히 보기용). 키 규칙은 클라우드에 요청 중 |
| fps | numeric(6,2) | NULL | 기준 시퀀스 메타데이터(pose.json에서 복사, 표시용) |
| frame_count | int | NULL | |
| duration_ms | int | NULL | |
| pose_schema_version | varchar(16) | NULL | pose.json 포맷 버전(AI 계약) |
| source_note | varchar(255) | NULL | 영상 출처 메모 |
| active | boolean | NOT NULL, DEFAULT true | false면 목록·분석 요청에서 제외 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |
| updated_at | timestamptz | NOT NULL, DEFAULT now() | |

- `UNIQUE (pro_golfer_id, camera_view, club_type)` — 한 프로의 같은 각도·클럽 기준 스윙은 1개(기준 스윙을 교체할 때는 새 행을 만들지 않고 해당 행의 키·메타데이터를 갱신). 여러 개가 필요해지면 제약을 풀고 `label` 컬럼을 추가한다.
- `INDEX (pro_golfer_id)`는 위 유니크 인덱스가 겸한다.

### swing_video

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| video_id | uuid | PK | `videoId` |
| user_id | uuid | NOT NULL, FK → app_user | |
| s3_key | varchar(512) | NOT NULL, UNIQUE | `uploads/{userId}/{videoId}.{ext}` |
| original_file_name | varchar(255) | NOT NULL | 표시용 |
| content_type | varchar(64) | NOT NULL, CHECK IN ('video/mp4','video/quicktime') | |
| file_size_bytes | bigint | NOT NULL, CHECK > 0 | 업로드 확인 시 HeadObject 크기와 비교 |
| camera_view | varchar(16) | NOT NULL, CHECK IN ('FACE_ON','DOWN_THE_LINE') | 사용자가 선택 |
| club_type | varchar(8) | NOT NULL, CHECK IN ('DRIVER','IRON','WEDGE') | 사용자가 선택 |
| upload_status | varchar(16) | NOT NULL, CHECK IN ('AWAITING_UPLOAD','UPLOADED') | |
| uploaded_at | timestamptz | NULL | 업로드 확인 시각 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | presigned URL 발급 시각 |
| updated_at | timestamptz | NOT NULL, DEFAULT now() | |

- `INDEX (user_id, created_at DESC)`
- `AWAITING_UPLOAD`로 24시간 넘게 남은 행은 정리 배치(`@Scheduled`, 하루 1회)가 삭제한다.

### analysis_job

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| analysis_id | uuid | PK | `analysisId`. SQS 메시지·S3 결과 키에 그대로 쓰임 |
| video_id | uuid | NOT NULL, FK → swing_video ON DELETE CASCADE | |
| reference_swing_id | uuid | NOT NULL, FK → reference_swing ON DELETE RESTRICT | |
| status | varchar(16) | NOT NULL, CHECK IN ('PENDING','PROCESSING','COMPLETED','FAILED') | |
| failure_code | varchar(64) | NULL | FAILED일 때 사유 코드(AI 코드 또는 `ANALYSIS_TIMEOUT`, `QUEUE_PUBLISH_FAILED`, `RESULT_INVALID`) |
| failure_message | varchar(500) | NULL | 사용자 표시용 메시지 |
| sqs_message_id | varchar(128) | NULL | SQS 발행 응답의 MessageId(추적용) |
| requested_at | timestamptz | NOT NULL | 생성 시각. SQS 메시지 `requestedAt`과 같은 값 |
| started_at | timestamptz | NULL | PROCESSING 진입 시각(관측 가능한 경우만) |
| completed_at | timestamptz | NULL | COMPLETED/FAILED 진입 시각 |
| version | bigint | NOT NULL, DEFAULT 0 | 낙관적 락 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |
| updated_at | timestamptz | NOT NULL, DEFAULT now() | |

- `CHECK ((status = 'FAILED') = (failure_code IS NOT NULL))`
- `INDEX (requested_at DESC)` — 내 분석 목록(사용자 1명이라 user 조건은 video 조인으로 충분)
- `INDEX (status) WHERE status IN ('PENDING','PROCESSING')` — 결과 폴링/타임아웃 스위퍼가 진행 중인 작업만 조회
- `UNIQUE (video_id, reference_swing_id) WHERE status IN ('PENDING','PROCESSING')` — 진행 중 동일 분석 중복 방지(부분 유니크 인덱스)

### analysis_result

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| analysis_id | uuid | PK, FK → analysis_job ON DELETE CASCADE | 1:1. COMPLETED일 때만 행이 존재 |
| result_s3_key | varchar(512) | NOT NULL | `results/{analysisId}/result.json` |
| result_schema_version | varchar(16) | NOT NULL | 결과 JSON의 `schemaVersion` |
| overall_score | numeric(5,2) | NULL | 목록 정렬·표시용으로 요약에서 추출(AI 결과에 있으면) |
| summary | jsonb | NOT NULL | 결과 JSON의 요약 부분 원본. 권장 상한 16KB. 초과해도 거부하지 않고 경고 로그만 남긴다 |
| created_at | timestamptz | NOT NULL, DEFAULT now() | |

- JPA 매핑: `@JdbcTypeCode(SqlTypes.JSON) Map<String, Object> summary` (Hibernate 6). 백엔드는 `summary` 내부를 해석하지 않고 `overallScore`만 추출한다.

## 결과 반영 추상화 (결정 001과 무관하게 유지)

결과 반영 경로(S3 폴링·S3 이벤트·콜백·RDS 직접)가 무엇이든 DB 갱신은 아래 서비스 메서드 하나로만 한다.

```java
public interface AnalysisResultIngestionService {
    // PENDING -> PROCESSING. 이미 PROCESSING 이상이면 무시(멱등)
    void markProcessing(UUID analysisId, Instant startedAt);
    // 결과 JSON(S3 키 + 파싱된 요약)을 반영 -> COMPLETED. 종료 상태면 무시(멱등)
    void applyResult(UUID analysisId, AnalysisResultEnvelope envelope);
    // -> FAILED. 종료 상태면 무시(멱등)
    void markFailed(UUID analysisId, String failureCode, String failureMessage);
}
```

## MySQL을 택할 경우 차이 (한 줄 요약)

`uuid`→`BINARY(16)`(또는 `CHAR(36)`), `jsonb`→`JSON`, `timestamptz`→`DATETIME(3)`(UTC 고정), **부분 인덱스 미지원**이라 진행 중 중복 방지는 애플리케이션 검사(+`SELECT ... FOR UPDATE`)로 대체해야 한다.
