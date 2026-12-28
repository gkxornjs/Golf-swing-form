package com.golfswing.common;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.dao.DataIntegrityViolationException;

import com.golfswing.support.IntegrationTestSupport;
import com.golfswing.user.CurrentUser;

/** V1__init.sql matches erd.md: seed user, partial unique index (NULLS NOT DISTINCT), CHECK constraints. */
class SchemaMigrationTest extends IntegrationTestSupport {

    @Test
    void seedUserExists() {
        assertThat(jdbc.queryForObject("SELECT handedness FROM app_user WHERE user_id = ?", String.class,
                CurrentUser.SEED_USER_ID)).isEqualTo("RIGHT");
    }

    @Test
    void inProgressUniqueness_treatsNoBaselineAsEqual() {
        UUID video = insertVideo();
        insertJob(video, "PENDING", null);
        assertThatThrownBy(() -> insertJob(video, "PROCESSING", null)).isInstanceOf(DataIntegrityViolationException.class);
        // terminal rows are outside the partial index; another baseline is another setting
        UUID completed = insertJob(video, "COMPLETED", null);
        assertThat(insertJob(video, "PROCESSING", completed)).isNotNull();
    }

    @Test
    void failedRowsNeedFailureFields() {
        UUID video = insertVideo();
        assertThatThrownBy(() -> jdbc.update("""
                INSERT INTO analysis_job (analysis_id, video_id, camera_view, club_type, handedness, status, requested_at)
                VALUES (?, ?, 'FACE_ON', 'IRON', 'RIGHT', 'FAILED', now())""", UUID.randomUUID(), video))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void rulesVersionMustBeSemver() {
        UUID video = insertVideo();
        UUID job = insertJob(video, "COMPLETED", null);
        assertThatThrownBy(() -> jdbc.update("""
                INSERT INTO analysis_result (analysis_id, result_s3_key, detail_s3_key, result_schema_version, rules_version, result_json)
                VALUES (?, 'k', 'd', '0.4.0', '0.2', '{}'::jsonb)""", job))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    private UUID insertVideo() {
        UUID id = UUID.randomUUID();
        jdbc.update("""
                INSERT INTO swing_video (video_id, user_id, s3_key, original_file_name, content_type, file_size_bytes, upload_status)
                VALUES (?, ?, ?, 'a.mp4', 'video/mp4', 10, 'UPLOADED')""",
                id, CurrentUser.SEED_USER_ID, "uploads/" + CurrentUser.SEED_USER_ID + "/" + id + ".mp4");
        return id;
    }

    private UUID insertJob(UUID video, String status, UUID baseline) {
        UUID id = UUID.randomUUID();
        jdbc.update("""
                INSERT INTO analysis_job (analysis_id, video_id, camera_view, club_type, handedness, baseline_analysis_id,
                                          status, requested_at)
                VALUES (?, ?, 'FACE_ON', 'IRON', 'RIGHT', ?, ?, now())""", id, video, baseline, status);
        return id;
    }
}
