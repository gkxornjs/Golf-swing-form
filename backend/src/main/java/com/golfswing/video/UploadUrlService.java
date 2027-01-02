package com.golfswing.video;

import java.text.NumberFormat;
import java.time.Clock;
import java.time.temporal.ChronoUnit;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.golfswing.common.config.AppProperties;
import com.golfswing.common.error.ApiException;
import com.golfswing.common.error.ErrorCode;
import com.golfswing.infra.storage.ObjectStorage;
import com.golfswing.infra.storage.PresignedUrl;
import com.golfswing.infra.storage.S3Keys;
import com.golfswing.user.CurrentUser;

/** POST /videos/upload-url (openapi.yaml createUploadUrl, s3-keys.md 4). */
@Service
public class UploadUrlService {

    private final SwingVideoRepository videos;
    private final ObjectStorage storage;
    private final CurrentUser currentUser;
    private final AppProperties props;
    private final Clock clock;

    public UploadUrlService(SwingVideoRepository videos, ObjectStorage storage, CurrentUser currentUser,
                            AppProperties props, Clock clock) {
        this.videos = videos;
        this.storage = storage;
        this.currentUser = currentUser;
        this.props = props;
        this.clock = clock;
    }

    @Transactional
    public CreateUploadUrlResponse createUploadUrl(CreateUploadUrlRequest request) {
        if (S3Keys.extensionFor(request.contentType()).isEmpty()) {
            throw ApiException.field(ErrorCode.UNSUPPORTED_CONTENT_TYPE, ErrorCode.UNSUPPORTED_CONTENT_TYPE.defaultMessage(),
                    "contentType", "video/mp4 또는 video/quicktime이어야 합니다.");
        }
        long max = props.uploadMaxBytes();
        if (request.contentLength() > max) {
            String maxText = NumberFormat.getIntegerInstance(Locale.US).format(max);
            throw ApiException.field(ErrorCode.FILE_TOO_LARGE,
                    "영상 파일은 200MiB(" + maxText + "바이트) 이하여야 합니다.",
                    "contentLength", max + " 이하여야 합니다.");
        }

        UUID userId = currentUser.id();
        UUID videoId = UUID.randomUUID();
        String key = S3Keys.upload(userId, videoId, request.contentType());
        videos.save(SwingVideo.awaitingUpload(videoId, userId, key, request.fileName(), request.contentType(),
                request.contentLength(), clock.instant().truncatedTo(ChronoUnit.MILLIS)));

        PresignedUrl url = storage.presignPut(key, request.contentType(), request.contentLength(),
                props.s3().presignPutTtl());
        return new CreateUploadUrlResponse(videoId, url.url(), "PUT", Map.of("Content-Type", request.contentType()),
                request.contentLength(), url.expiresAt());
    }
}
