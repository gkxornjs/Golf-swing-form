# 백엔드 → 다른 영역 요청 (1단계)

작성: 백엔드 에이전트. 근거 계약: `contracts/api/openapi.yaml`, `contracts/db/erd.md`, `contracts/messages/analysis-request.schema.json` (모두 draft 0.1.0), 결정 001 의견 `docs/agents/requests/backend-on-001.md`.

각 항목은 **[필수]**(답이 없으면 백엔드 구현이 막힘) / **[확인]**(가정했으니 맞는지 확인) / **[제안]**으로 표시했다.

## AI 영역

### 분석 결과 JSON (`contracts/messages/analysis-result.schema.json`)
1. **[필수]** 최상위에 `schemaVersion`(semver 문자열), `analysisId`, `status`(`COMPLETED` | `FAILED`)를 넣어 주세요. 백엔드는 `analysisId` 일치와 `schemaVersion` major 일치를 검사합니다.
2. **[필수]** 실패도 결과 파일로 남겨 주세요. 예상 가능한 실패(사람 미검출, 영상이 너무 짧음, 기준 시퀀스 로드 실패 등)는 같은 키(`output.key`)에 `status: FAILED` + `error: { code, message }`로 써 주시면 백엔드가 `FAILED`로 반영합니다. `message`는 사용자에게 그대로 보여 줄 한국어 문장이면 좋습니다. 에러 코드 목록(예 `POSE_NOT_DETECTED`, `VIDEO_TOO_SHORT`, `VIDEO_DECODE_FAILED`, `REFERENCE_LOAD_FAILED`)을 계약에 열거해 주세요.
3. **[필수]** 작은 **요약 부분**(`summary`: 전체 점수, 구간별 점수 등, 수 KB 이내)을 프레임별 상세 데이터와 분리해 주세요. 백엔드는 `summary`만 DB(JSONB)에 복사하고 상세는 S3 presigned URL로 프론트에 넘깁니다. 전체 점수 필드가 있다면 이름을 `summary.overallScore`(number, 0~100)로 맞춰 주시면 목록 화면에 씁니다.
4. **[제안]** 1GB EC2에서 결과 전체를 메모리에 올리지 않도록 JSON에서 `schemaVersion`/`analysisId`/`status`/`error`/`summary`가 프레임 데이터보다 **앞에** 오도록 직렬화해 주세요(스트리밍 파싱 후 조기 종료). 어렵다면 `results/{analysisId}/summary.json`을 별도로 쓰는 안도 괜찮습니다 — 둘 중 택1을 알려 주세요.

### 분석 요청 메시지 (`contracts/messages/analysis-request.schema.json`)
5. **[확인]** 공통 기준 필수 필드 외에 `output`(`bucket`, `key`)을 **필수**로 추가했습니다. Lambda는 결과 키를 하드코딩하지 말고 `output.key`에 써 주세요. 선택 필드 `userId`, `proGolferId`, `video.contentType`, `video.sizeBytes`, `handedness`도 추가했습니다. 모르는 필드는 무시(tolerant reader)해 주세요.
6. **[확인]** `schemaVersion`은 `"0.1.0"` 같은 **semver 문자열**입니다. 결과 JSON의 `schemaVersion` 타입도 문자열로 맞춰 주세요.
7. **[확인]** `handedness`(좌타/우타)가 비교에 필요한가요? 불필요하면 메시지·DB에서 제거하겠습니다.
8. **[필수]** SQS 표준 큐라 같은 메시지가 두 번 올 수 있습니다. 같은 `output.key`를 덮어쓰는 방식이면 그대로 멱등입니다.

### 상태·처리 제약
9. **[확인]** 결정 001이 A안이면 백엔드는 `PROCESSING`을 알 수 없습니다. 처리 시작 시 `results/{analysisId}/status.json`(`{ "analysisId", "status": "PROCESSING", "startedAt" }`)을 써 줄 수 있나요? 아니면 `PROCESSING` 없이 `PENDING → COMPLETED`로 가도 괜찮습니다(프론트는 둘 다 처리).
10. **[필수]** 영상 입력 제약(최대 크기, 최대 길이, 지원 형식·코덱, 최소 fps)을 알려 주세요. 현재 잠정값: `video/mp4`, `video/quicktime`, 최대 100MB. 백엔드는 presigned URL 발급 시 형식·크기만 검사합니다(길이는 AI가 검사해 `FAILED`로 응답).
11. **[필수]** 기준 포즈 시퀀스(`pose.json`)에 `fps`, `frameCount`, `durationMs`, 포맷 버전 필드를 포함해 주세요. 프로 등록 시 DB `reference_swing`에 복사합니다. 프로 등록 배치가 끝나면 등록용 정보(`proGolferId`, `referenceSwingId`, `cameraView`, `clubType`, 키)를 출력해 주시면 시드 SQL로 넣겠습니다. ID는 배치에서 UUID를 생성해도 되고 백엔드가 먼저 발급해도 됩니다 — 어느 쪽인지 정해 주세요.

## 클라우드 영역

### S3 (`contracts/storage/s3-keys.md`)
1. **[확인]** 잠정 키 규칙 `uploads/{userId}/{videoId}.{ext}`, `references/{proGolferId}/{referenceSwingId}/pose.json`, `results/{analysisId}/result.json`을 그대로 쓰고 있습니다. `{ext}`는 `mp4` | `mov`입니다.
2. **[필수]** 나란히 보기용 **프로 기준 영상 키**를 정해 주세요. 제안: `references/{proGolferId}/{referenceSwingId}/video.mp4`. (선택) A안 `PROCESSING` 표시용 `results/{analysisId}/status.json`도 규칙에 포함해 주세요.
3. **[확인]** 버킷은 하나로 가정했습니다(DB에는 키만 저장, 버킷은 환경변수). 여러 버킷이면 알려 주세요.
4. **[필수]** 버킷 CORS: 프론트 origin에서 `PUT`(헤더 `Content-Type`), `GET`, `HEAD` 허용, `ETag` 노출. 업로드는 presigned PUT이며 `Content-Type`·`Content-Length`가 서명에 포함됩니다.
5. **[확인]** 수명주기 정책: 결과 화면에서 내 영상을 다시 재생하므로 `uploads/`를 짧게 지우면 과거 결과의 영상이 안 나옵니다. 보관 기간(예 90일)과 만료 후 동작(영상 URL null 처리)을 정해 주세요. 백엔드는 `AWAITING_UPLOAD` 상태로 24시간 넘은 DB 행을 지웁니다(S3 미완료 객체는 수명주기에 맡김).

### IAM — EC2 인스턴스 역할 (백엔드)
6. **[필수]** 필요한 권한:
   - `s3:PutObject` on `uploads/*` (presigned PUT 서명용)
   - `s3:GetObject` on `uploads/*`, `references/*`, `results/*` (presigned GET 서명, A안 결과 읽기)
   - `s3:ListBucket` on 버킷 (prefix `results/`, `uploads/` 조건) — **없으면 없는 객체에 `HeadObject`가 404가 아닌 403을 돌려줘** 업로드 확인·결과 폴링에서 "없음"과 "권한 오류"를 구분할 수 없습니다.
   - `sqs:SendMessage`, `sqs:GetQueueUrl` on 분석 요청 큐
   - (A-2 채택 시) 결과 큐 `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility`
   - `ssm:GetParameter(s)` on `/golf-swing-form/backend/*` (비밀값 사용 시)

### SQS
7. **[필수]** 분석 요청 큐는 **표준 큐**로 가정했습니다(FIFO 불필요). 큐 URL을 환경변수로 주세요. Lambda 타임아웃, 가시성 타임아웃, DLQ `maxReceiveCount` 값을 알려 주세요 — 백엔드 분석 타임아웃(`APP_ANALYSIS_TIMEOUT`, 기본 20분)을 `Lambda 타임아웃 × maxReceiveCount + 여유`로 맞춥니다.

### 네트워크·런타임
8. **[필수]** **HTTPS**: 프론트를 CloudFront(HTTPS)로 서빙하면 브라우저가 HTTP EC2 API 호출을 mixed content로 차단합니다. API도 HTTPS여야 합니다(예: 도메인 + EC2 내 Caddy/nginx + Let's Encrypt, 또는 CloudFront 뒤에 EC2를 origin으로). 구성 방식과 프론트에서 부를 API base URL을 정해 주세요. 결정 001이 B안이 되면 콜백도 이 HTTPS를 씁니다.
9. **[제안]** EC2 1GB: 스왑 1~2GB 설정, JVM 옵션 `-Xms256m -Xmx384m -XX:+UseSerialGC -XX:MaxMetaspaceSize=128m`을 기본값으로 제안합니다. 백엔드는 `/actuator/health`(인증 없음)를 헬스체크로 제공합니다.
10. **[확인]** DB 엔진은 **PostgreSQL**을 선호합니다(JSONB, 부분 유니크 인덱스 사용 — `contracts/db/erd.md`). RDS 프리티어 지원 버전 중 16.x를 요청합니다. RDS는 EC2 보안그룹에서만 5432 접근.

### 환경변수 (`contracts/infra/`에 이름만 등록 요청)

| 이름 | 의미 |
|---|---|
| `SPRING_PROFILES_ACTIVE` | `prod` |
| `DB_URL` | `jdbc:postgresql://<host>:5432/<db>` |
| `DB_USERNAME`, `DB_PASSWORD` | RDS 접속(SSM SecureString) |
| `AWS_REGION` | 예 `ap-northeast-2` |
| `APP_S3_BUCKET` | 미디어 버킷 이름 |
| `APP_SQS_ANALYSIS_REQUEST_QUEUE_URL` | 분석 요청 큐 URL |
| `APP_API_KEY` | 프론트 → 백엔드 고정 API 키(SSM SecureString) |
| `APP_CORS_ALLOWED_ORIGINS` | 프론트 origin(쉼표 구분) |
| `APP_ANALYSIS_TIMEOUT` | 분석 타임아웃(ISO-8601 기간, 기본 `PT20M`) |
| `APP_INTERNAL_CALLBACK_TOKEN` | B안 채택 시에만 |

## 프론트 영역

1. **[필수]** 모든 API 호출에 `X-API-Key` 헤더를 붙여 주세요. 키를 빌드에 넣지 말고, 최초 1회 입력받아 localStorage에 보관하는 방식을 제안합니다. `401`(`code: UNAUTHORIZED`)이면 키 입력 화면으로 보내 주세요.
2. **[필수]** 업로드 흐름: `POST /videos/upload-url` → 응답의 `uploadUrl`에 `uploadMethod`(PUT)로 파일 전송, `uploadHeaders`를 **그대로** 붙이기(바꾸면 서명 오류 403) → `POST /videos/{videoId}/analyses`. 요청한 `fileSizeBytes`와 실제 파일 크기가 같아야 합니다. URL은 15분 후 만료되니 만료 시 처음부터 다시 요청해 주세요.
3. **[필수]** 영상의 `cameraView`/`clubType`은 사용자가 고른 기준 스윙과 같아야 합니다(다르면 `422 VIDEO_REFERENCE_MISMATCH`). 기준 스윙을 먼저 고르고 그 값을 업로드 요청에 채우는 흐름을 권장합니다.
4. **[필수]** 상태 폴링: `GET /analyses/{analysisId}` 3초 간격, `COMPLETED`/`FAILED`에서 중단. `PROCESSING`을 거치지 않고 `PENDING`에서 바로 끝날 수 있습니다. `FAILED`면 `failure.message`를 보여 주세요.
5. **[필수]** 결과: `GET /analyses/{analysisId}/result`의 `summary`로 1차 화면을 그리고, 프레임별 상세는 `detail.url`(S3 presigned, 10분)을 직접 `fetch`해 주세요. 영상은 `userVideo.url`, `referenceVideo.url`(null 가능). URL이 만료되어 S3가 403을 주면 결과 API를 다시 호출해 새 URL을 받으면 됩니다.
6. **[필수]** 에러는 `application/problem+json`이며 HTTP 상태가 아니라 `code`로 분기해 주세요(목록: openapi `ErrorCode`). `VALIDATION_FAILED`는 `errors[].field`로 폼 필드에 매핑할 수 있습니다.
7. **[확인]** `docs/agents/requests/frontend-api-needs.md`가 아직 없어 화면 흐름을 추정해 API를 만들었습니다. 필요한 API·필드가 빠졌으면 그 문서에 적어 주세요(예: 분석 삭제, 영상 목록 별도 화면 등은 현재 없음).
