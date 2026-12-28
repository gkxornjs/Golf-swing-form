package com.golfswing.infra;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.UUID;

import org.junit.jupiter.api.Test;

import com.golfswing.infra.storage.S3Keys;
import com.golfswing.infra.storage.S3Keys.ResultFileKind;

/** Key formats fixed by contracts/storage/s3-keys.md 2. */
class S3KeysTest {

    private static final UUID USER = UUID.fromString("9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d");
    private static final UUID VIDEO = UUID.fromString("3d9a0b1c-4e5f-4a6b-8c7d-9e0f1a2b3c4d");
    private static final UUID ANALYSIS = UUID.fromString("7e1f2a3b-5c6d-4e7f-8a9b-0c1d2e3f4a5b");

    @Test
    void uploadKeyUsesExtensionFromContentType() {
        assertThat(S3Keys.upload(USER, VIDEO, "video/mp4"))
                .isEqualTo("uploads/9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d/3d9a0b1c-4e5f-4a6b-8c7d-9e0f1a2b3c4d.mp4");
        assertThat(S3Keys.upload(USER, VIDEO, "video/quicktime")).endsWith(".mov");
        assertThatThrownBy(() -> S3Keys.upload(USER, VIDEO, "video/avi")).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void resultKeys() {
        assertThat(S3Keys.resultPrefix(ANALYSIS)).isEqualTo("results/7e1f2a3b-5c6d-4e7f-8a9b-0c1d2e3f4a5b/");
        assertThat(S3Keys.poseJson(ANALYSIS)).isEqualTo("results/7e1f2a3b-5c6d-4e7f-8a9b-0c1d2e3f4a5b/pose.json");
        assertThat(S3Keys.detailJson(ANALYSIS)).endsWith("/detail.json");
    }

    @Test
    void parsesOnlyResultAndErrorEventKeys() {
        assertThat(S3Keys.parseResultEventKey("results/" + ANALYSIS + "/result.json"))
                .hasValueSatisfying(k -> {
                    assertThat(k.analysisId()).isEqualTo(ANALYSIS);
                    assertThat(k.kind()).isEqualTo(ResultFileKind.RESULT);
                });
        assertThat(S3Keys.parseResultEventKey("results/" + ANALYSIS + "/error.json"))
                .hasValueSatisfying(k -> assertThat(k.kind()).isEqualTo(ResultFileKind.ERROR));
        assertThat(S3Keys.parseResultEventKey("results/" + ANALYSIS + "/detail.json")).isEmpty();
        assertThat(S3Keys.parseResultEventKey("results/" + ANALYSIS.toString().toUpperCase() + "/result.json")).isEmpty();
        assertThat(S3Keys.parseResultEventKey("uploads/" + ANALYSIS + "/result.json")).isEmpty();
    }
}
