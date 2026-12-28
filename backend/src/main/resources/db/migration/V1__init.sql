-- Schema for contracts/db/erd.md 0.4.0 (PostgreSQL 16+).
-- Until the first production deploy this file is rewritten to match erd.md; afterwards only new versions are added.

CREATE TABLE app_user (
    user_id      uuid        PRIMARY KEY,
    display_name varchar(50) NOT NULL,
    handedness   varchar(8)  NOT NULL DEFAULT 'RIGHT',
    created_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_app_user_handedness CHECK (handedness IN ('RIGHT', 'LEFT'))
);

CREATE TABLE swing_video (
    video_id           uuid         PRIMARY KEY,
    user_id            uuid         NOT NULL REFERENCES app_user (user_id),
    s3_key             varchar(512) NOT NULL,
    original_file_name varchar(255) NOT NULL,
    content_type       varchar(64)  NOT NULL,
    file_size_bytes    bigint       NOT NULL,
    upload_status      varchar(16)  NOT NULL,
    uploaded_at        timestamptz  NULL,
    created_at         timestamptz  NOT NULL DEFAULT now(),
    updated_at         timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT uq_swing_video_s3_key UNIQUE (s3_key),
    CONSTRAINT ck_swing_video_content_type CHECK (content_type IN ('video/mp4', 'video/quicktime')),
    CONSTRAINT ck_swing_video_file_size CHECK (file_size_bytes BETWEEN 1 AND 209715200),
    CONSTRAINT ck_swing_video_upload_status CHECK (upload_status IN ('AWAITING_UPLOAD', 'UPLOADED'))
);

CREATE INDEX ix_swing_video_user_created ON swing_video (user_id, created_at DESC);

CREATE TABLE analysis_job (
    analysis_id          uuid         PRIMARY KEY,
    video_id             uuid         NOT NULL REFERENCES swing_video (video_id) ON DELETE CASCADE,
    camera_view          varchar(16)  NOT NULL,
    club_type            varchar(8)   NOT NULL,
    handedness           varchar(8)   NOT NULL,
    baseline_analysis_id uuid         NULL REFERENCES analysis_job (analysis_id) ON DELETE SET NULL,
    status               varchar(16)  NOT NULL,
    failure_code         varchar(64)  NULL,
    failure_message      varchar(500) NULL,
    failure_retryable    boolean      NULL,
    sqs_message_id       varchar(128) NULL,
    requested_at         timestamptz  NOT NULL,
    published_at         timestamptz  NULL,
    completed_at         timestamptz  NULL,
    version              bigint       NOT NULL DEFAULT 0,
    created_at           timestamptz  NOT NULL DEFAULT now(),
    updated_at           timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT ck_analysis_job_camera_view CHECK (camera_view IN ('FACE_ON', 'DOWN_THE_LINE')),
    CONSTRAINT ck_analysis_job_club_type CHECK (club_type IN ('DRIVER', 'IRON', 'WEDGE')),
    CONSTRAINT ck_analysis_job_handedness CHECK (handedness IN ('RIGHT', 'LEFT')),
    CONSTRAINT ck_analysis_job_baseline_not_self CHECK (baseline_analysis_id <> analysis_id),
    CONSTRAINT ck_analysis_job_status CHECK (status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')),
    CONSTRAINT ck_analysis_job_failure_code CHECK ((status = 'FAILED') = (failure_code IS NOT NULL)),
    CONSTRAINT ck_analysis_job_failure_retryable CHECK ((status = 'FAILED') = (failure_retryable IS NOT NULL))
);

CREATE INDEX ix_analysis_job_requested_at ON analysis_job (requested_at DESC);

CREATE INDEX ix_analysis_job_in_progress_status ON analysis_job (status)
    WHERE status IN ('PENDING', 'PROCESSING');

CREATE INDEX ix_analysis_job_baseline ON analysis_job (baseline_analysis_id)
    WHERE baseline_analysis_id IS NOT NULL;

-- At most one in-progress analysis per (video, settings). NULLS NOT DISTINCT: "no baseline" counts as one value.
CREATE UNIQUE INDEX ux_analysis_job_in_progress
    ON analysis_job (video_id, camera_view, club_type, handedness, baseline_analysis_id) NULLS NOT DISTINCT
    WHERE status IN ('PENDING', 'PROCESSING');

CREATE TABLE analysis_result (
    analysis_id           uuid         PRIMARY KEY REFERENCES analysis_job (analysis_id) ON DELETE CASCADE,
    result_s3_key         varchar(512) NOT NULL,
    detail_s3_key         varchar(512) NOT NULL,
    result_schema_version varchar(16)  NOT NULL,
    rules_version         varchar(16)  NOT NULL,
    result_json           jsonb        NOT NULL,
    created_at            timestamptz  NOT NULL DEFAULT now(),
    updated_at            timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT ck_analysis_result_rules_version CHECK (rules_version ~ '^[0-9]+\.[0-9]+\.[0-9]+$')
);

-- Single seeded user (erd.md design decision 6). The id is fixed and referenced by the application.
INSERT INTO app_user (user_id, display_name, handedness)
VALUES ('00000000-0000-4000-8000-000000000001', 'me', 'RIGHT');
