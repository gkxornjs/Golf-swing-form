package com.golfswing.video;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;

@RestController
@RequestMapping("/api/v1/videos")
public class VideoController {

    private final UploadUrlService uploadUrlService;

    public VideoController(UploadUrlService uploadUrlService) {
        this.uploadUrlService = uploadUrlService;
    }

    @PostMapping("/upload-url")
    public ResponseEntity<CreateUploadUrlResponse> createUploadUrl(@Valid @RequestBody CreateUploadUrlRequest request) {
        return ResponseEntity.status(HttpStatus.CREATED).body(uploadUrlService.createUploadUrl(request));
    }
}
