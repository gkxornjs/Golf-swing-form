```
status: draft
owner: ai
version: 0.3.1
```

# 포즈 시퀀스 포맷 (`pose.json`)

영상 1개에서 추출한 프레임별 관절 좌표 시퀀스 형식이다. 분석 Lambda가 **성공한 분석마다 사용자 시퀀스를 저장**하고, 이 파일이 이후 분석에서 **이전 내 스윙 비교의 기준(baseline)** 이 된다(결정 [004](../../docs/decisions/004-rule-based-diagnosis.md) D4).

| 용도 | S3 키 | 작성 | 읽기 |
|---|---|---|---|
| 사용자 시퀀스 (**성공 시 항상**) | 요청 메시지 `output.prefix` + `pose.json` (= `results/{analysisId}/pose.json`) | 분석 Lambda | 분석 Lambda(다음 분석의 baseline), 재분석·디버깅. 백엔드는 키만 안다 |
| baseline (이전 분석의 사용자 시퀀스) | 요청 메시지 `baseline.key` = `results/{baselineAnalysisId}/pose.json` | (위 행의 파일 그대로) | 분석 Lambda — 요청에 `baseline`이 있을 때만 |
| ~~프로 기준 시퀀스·영상~~ (보류) | `references/{proGolferId}/{referenceSwingId}/pose.json`, `source.{ext}` | — | 결정 004 D3로 **1차 범위에서 보류**. 형식(`kind: REFERENCE`)과 9절 배치 출력은 재도입 대비로만 남긴다 |

- **저장 보장**: 0.3.0 Lambda는 분석이 성공하면 `pose.json` → `detail.json` → `result.json` 순서로 쓴다. 따라서 `result.json`이 있는(백엔드가 `COMPLETED`로 반영한) 분석은 `pose.json`이 있다. 실패(`error.json`)한 분석은 `pose.json`을 쓰지 않는다. `result.json`의 `poseRef.key`에 위치가 실린다.
- `results/`는 수명주기 삭제가 없다(`s3-keys.md` 6절). 사용자가 분석을 삭제하면 `pose.json`도 함께 지워지고, 그 분석은 더는 baseline으로 쓸 수 없다(Lambda는 `BASELINE_NOT_FOUND` 경고를 남기고 진단만 한다).
- 0.3.0 이전(0.2.x Lambda)에 완료된 분석에는 `pose.json`이 없을 수 있다. 백엔드는 결과 `schemaVersion`이 0.3.0 이상인 분석만 baseline으로 허용하고 `HeadObject`로 존재도 확인한다(아니면 API `422 BASELINE_POSE_UNAVAILABLE`). 그 뒤 Lambda 시점에 읽지 못하면 `BASELINE_NOT_FOUND` 경고로 처리된다.

S3 버킷·키 규칙의 최종 소유는 클라우드 영역(`contracts/storage/s3-keys.md` 0.3.0)이다(`results/{analysisId}/pose.json` 정식 키 행, 쓰기 순서 pose → detail → result).
처리 과정의 근거는 [`ai/docs/pipeline.md`](../../ai/docs/pipeline.md)를 본다.

백엔드가 알아야 하는 것은 **키 위치뿐**이다. 내용은 AI 영역 내부에서만 해석한다. baseline으로 쓸 분석을 고를 때는 백엔드 DB의 분석 메타데이터(`cameraView`, `clubType`)가 같은 것을 권장한다(촬영 각도가 다르면 비교를 건너뛴다).

---

## 1. 관절 목록 (고정 순서)

MediaPipe Pose Landmarker의 33개 랜드마크 중 13개만 사용한다. 파일 안의 모든 프레임별 배열은 **아래 순서(jointIndex 0~12)** 를 따른다. 좌우는 **사람 기준(해부학적)** 이다.

| jointIndex | 이름 | MediaPipe 인덱스 |
|---|---|---|
| 0 | `NOSE` | 0 |
| 1 | `LEFT_SHOULDER` | 11 |
| 2 | `RIGHT_SHOULDER` | 12 |
| 3 | `LEFT_ELBOW` | 13 |
| 4 | `RIGHT_ELBOW` | 14 |
| 5 | `LEFT_WRIST` | 15 |
| 6 | `RIGHT_WRIST` | 16 |
| 7 | `LEFT_HIP` | 23 |
| 8 | `RIGHT_HIP` | 24 |
| 9 | `LEFT_KNEE` | 25 |
| 10 | `RIGHT_KNEE` | 26 |
| 11 | `LEFT_ANKLE` | 27 |
| 12 | `RIGHT_ANKLE` | 28 |

### 스켈레톤 연결선 (jointIndex 쌍)
프론트 오버레이도 이 목록을 쓴다(분석 결과 상세에도 같은 값이 실린다).

```
[1,2], [1,3], [3,5], [2,4], [4,6],      어깨선, 왼팔, 오른팔
[1,7], [2,8], [7,8],                    몸통, 골반선
[7,9], [9,11], [8,10], [10,12]          왼다리, 오른다리
```
(`NOSE`는 점으로만 그린다.)

관절 목록이나 순서를 바꾸면 **major 버전**을 올린다(이전 분석의 `pose.json`을 baseline으로 쓸 수 없게 되므로).

## 2. 좌표계

### 2.1 `image` — 이미지 정규화 좌표 (정규화 전)
- MediaPipe `pose_landmarks`의 x, y 그대로(보간·스무딩 후). 원점 = 영상 **왼쪽 위**, x는 오른쪽, y는 **아래쪽**이 양수, 범위 대략 [0, 1](화면 밖 관절은 범위를 벗어날 수 있음).
- x는 영상 폭, y는 영상 높이로 나눈 값이다. **종횡비가 다르므로 이 좌표로 각도를 직접 계산하면 안 된다.** 픽셀 = `(x·width, y·height)`.
- width/height는 **회전 메타데이터 적용 후**(화면에 보이는 방향) 값이다.
- 용도: 원본 영상 위 스켈레톤 오버레이.

### 2.2 `body` — 몸 기준 정규화 좌표 (정규화 후)
- 원점 = **해당 프레임의 골반 중심**(`LEFT_HIP`·`RIGHT_HIP` 픽셀 좌표의 중점).
- 스케일 = **몸통 길이 S**(어깨 중점–골반 중점 픽셀 거리의 어드레스 구간 중앙값). 영상 전체에 상수 하나. 즉 단위는 "몸통 길이".
- 축: x는 이미지 오른쪽 +, **y는 위쪽 +** (이미지 y를 뒤집음).
- 식: `bx = (px − pelvisPx) / S`, `by = −(py − pelvisPy) / S`
- 미러링·타깃 방향 맞춤은 **하지 않은 상태**로 저장한다(baseline 비교 단계에서 처리).
- 용도: 체격·카메라 거리 차이를 제거한 비교, DTW.

### 2.3 결측과 신뢰도
- `visibility`: MediaPipe가 준 원래 값(0~1, 소수 2자리). 사람이 검출되지 않은 프레임은 0.
- `visibility < 0.5`면 결측으로 본다. 연속 5프레임 이하 결측은 선형 보간된 좌표가 들어가고, 그보다 긴 결측은 `null`이다.
- 보간된 값인지는 `visibility < 0.5`이면서 좌표가 `null`이 아닌 것으로 판단한다(별도 플래그 없음).

## 3. 시간축

- `video.sourceFps`: 원본 컨테이너 fps. `video.fps`: 샘플링 후 fps(≤ 약 30). `video.frameStride`: 원본 몇 프레임마다 1개를 썼는지.
- **프레임 인덱스는 샘플링 후 기준, 0부터.** 이 문서와 분석 결과의 모든 `frame` 값은 이 인덱스다.
- `frames.timeSec[i]`: 프레임 i의 원본 영상 내 시각(초). 가변 프레임레이트 대비로 실제 디코더 타임스탬프를 쓴다. 영상 재생 위치 동기화는 이 값으로 한다.

## 4. 구간 경계 (`phases`)

| 이벤트 | 의미 |
|---|---|
| `ADDRESS` | 테이크어웨이 시작 직전 정지 자세 |
| `TAKEAWAY_END` | 손이 어드레스→탑 높이의 40%를 지나는 시점 |
| `TOP` | 백스윙 탑(손이 가장 높은 지점) |
| `IMPACT` | 손이 어드레스 위치로 돌아온 시점(클럽 미추적, 근사) |
| `FINISH` | 팔로스루 후 손이 멈춘 시점 |

- `phases.events`: 이벤트 → 프레임 인덱스. 항상 `ADDRESS < TAKEAWAY_END < TOP < IMPACT ≤ FINISH`.
- 구간: `TAKEAWAY`[ADDRESS, TAKEAWAY_END], `BACKSWING`[TAKEAWAY_END, TOP], `DOWNSWING`[TOP, IMPACT], `FOLLOW_THROUGH`[IMPACT, FINISH] (양 끝 포함).
- `phases.source`: `AUTO`(휴리스틱) 또는 `MANUAL`(사람이 확인·수정). 분석 Lambda가 쓰는 사용자 시퀀스는 항상 `AUTO`. `MANUAL`은 보류된 프로 기준 시퀀스용.

## 5. 필드 정의

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `schemaVersion` | string | O | 이 포맷의 버전. 현재 `"0.3.1"`(0.3.x는 같은 형식, 0.2.0과도 필드 동일) |
| `kind` | `USER` \| `REFERENCE` | O | 분석 Lambda는 항상 `USER`. `REFERENCE`는 보류(재도입 대비) |
| `proGolferId` | UUID | REFERENCE일 때 O | (보류 004) |
| `referenceSwingId` | UUID | REFERENCE일 때 O | (보류 004) |
| `analysisId` | UUID | USER일 때 O | |
| `cameraView` | `FACE_ON` \| `DOWN_THE_LINE` | O | 요청 값. baseline으로 쓸 때 현재 요청과 다르면 비교를 건너뜀(`BASELINE_VIEW_MISMATCH` 경고) |
| `clubType` | `DRIVER` \| `IRON` \| `WEDGE` | O | |
| `handedness` | `RIGHT` \| `LEFT` | O | 골퍼 손잡이. 요청에 값이 없으면 `RIGHT`. baseline과 다르면 좌우 반전해 비교 |
| `createdAt` | ISO-8601 UTC | O | |
| `source` | object | X | 기준 시퀀스의 원본 영상 출처 메모 (`description`, `url`). 사람이 읽는 메모용 |
| `sourceVideo` | object | X | (0.2.0 추가, REFERENCE 전용 — 보류 004) 같은 폴더에 업로드한 기준 영상: `key`(`references/{proGolferId}/{referenceSwingId}/source.{ext}`), `contentType`(`video/mp4` \| `video/quicktime`). 영상을 올리지 않았으면 생략. 영상 사용 권리는 PM이 확인한다 |
| `extractor` | object | O | `pipelineVersion`, `mediapipeVersion`, `model`(`pose_landmarker_full` 등). 현재와 baseline의 `model`이 다르면 경고(`BASELINE_MODEL_MISMATCH`) |
| `video` | object | O | `width`, `height`(회전 적용 후 px), `sourceFps`, `fps`, `frameStride`, `frameCount`, `durationSec`(**초, 소수** — 결정 003 D5. 백엔드가 ms가 필요하면 `round(durationSec·1000)`으로 변환) |
| `joints` | string[13] | O | 1절의 이름 순서 그대로(자기 기술용·검증용) |
| `normalization` | object | O | `origin: "PELVIS_CENTER"`, `scaleTorsoLengthPx`(S), `scaleSource: "ADDRESS_MEDIAN"`, `yAxis: "UP"` |
| `phases` | object | O | `source`, `events`(4절) |
| `quality` | object | O | `detectedFrameRatio`(사람 검출 프레임 비율), `interpolatedRatio`(보간된 관절-프레임 비율) |
| `frames` | object | O | 아래 표. 모든 배열 길이 = `video.frameCount` |

`frames` (열 방향 배열, 크기 절약용):

| 필드 | 형태 | 설명 |
|---|---|---|
| `timeSec` | number[F] | 프레임 시각(초, 소수 3자리) |
| `detected` | boolean[F] | 해당 프레임에서 사람이 검출되었는지 |
| `image` | ([x, y] \| null)[F][13] | 2.1 좌표, 소수 4자리 |
| `body` | ([x, y] \| null)[F][13] | 2.2 좌표, 소수 3자리 |
| `visibility` | number[F][13] | 0~1, 소수 2자리 |

## 6. 예시 (사용자 시퀀스, 프레임 3개만 표시)

`results/5b2e7c1a-9d3f-4f6e-8a1b-2c4d6e8f0a12/pose.json`

```json
{
  "schemaVersion": "0.3.1",
  "kind": "USER",
  "analysisId": "5b2e7c1a-9d3f-4f6e-8a1b-2c4d6e8f0a12",
  "cameraView": "FACE_ON",
  "clubType": "IRON",
  "handedness": "RIGHT",
  "createdAt": "2026-12-24T05:43:38Z",
  "extractor": {
    "pipelineVersion": "0.3.0",
    "mediapipeVersion": "1.2.3",
    "model": "pose_landmarker_full"
  },
  "video": {
    "width": 1080,
    "height": 1920,
    "sourceFps": 59.94,
    "fps": 29.97,
    "frameStride": 2,
    "frameCount": 3,
    "durationSec": 0.1
  },
  "joints": [
    "NOSE", "LEFT_SHOULDER", "RIGHT_SHOULDER", "LEFT_ELBOW", "RIGHT_ELBOW",
    "LEFT_WRIST", "RIGHT_WRIST", "LEFT_HIP", "RIGHT_HIP",
    "LEFT_KNEE", "RIGHT_KNEE", "LEFT_ANKLE", "RIGHT_ANKLE"
  ],
  "normalization": {
    "origin": "PELVIS_CENTER",
    "scaleTorsoLengthPx": 412.6,
    "scaleSource": "ADDRESS_MEDIAN",
    "yAxis": "UP"
  },
  "phases": {
    "source": "AUTO",
    "events": { "ADDRESS": 0, "TAKEAWAY_END": 1, "TOP": 1, "IMPACT": 2, "FINISH": 2 }
  },
  "quality": { "detectedFrameRatio": 1.0, "interpolatedRatio": 0.0 },
  "frames": {
    "timeSec": [0.0, 0.033, 0.067],
    "detected": [true, true, true],
    "image": [
      [[0.5021,0.2810],[0.5873,0.3561],[0.4210,0.3549],[0.5702,0.4602],[0.4405,0.4590],[0.5180,0.5320],[0.4950,0.5335],[0.5562,0.5701],[0.4600,0.5695],[0.5651,0.7102],[0.4502,0.7110],[0.5803,0.8455],[0.4320,0.8460]],
      [[0.5030,0.2812],[0.5880,0.3570],[0.4205,0.3540],[0.5690,0.4600],[0.4380,0.4560],[0.5100,0.5300],[0.4870,0.5290],[0.5565,0.5702],[0.4598,0.5694],[0.5652,0.7101],[0.4501,0.7111],[0.5803,0.8455],[0.4320,0.8460]],
      [[0.5041,0.2815],[0.5886,0.3578],[0.4199,0.3532],[0.5662,0.4590],[0.4340,0.4510],[0.4980,0.5240],[0.4750,0.5220],[0.5568,0.5703],[0.4596,0.5693],[0.5653,0.7100],[0.4500,0.7112],[0.5803,0.8455],[0.4319,0.8460]]
    ],
    "body": [
      [[-0.012,0.692],[0.211,0.488],[-0.224,0.491],[0.172,0.205],[-0.170,0.208],[0.037,0.010],[-0.023,0.006],[0.125,-0.003],[-0.125,0.003],[0.148,-0.382],[-0.153,-0.384],[0.188,-0.748],[-0.200,-0.750]],
      [[-0.010,0.691],[0.213,0.486],[-0.225,0.494],[0.169,0.205],[-0.177,0.216],[0.016,0.016],[-0.044,0.019],[0.126,-0.003],[-0.125,0.003],[0.149,-0.382],[-0.153,-0.384],[0.189,-0.748],[-0.200,-0.750]],
      [[-0.008,0.691],[0.215,0.484],[-0.227,0.496],[0.162,0.208],[-0.187,0.230],[-0.015,0.032],[-0.075,0.037],[0.127,-0.004],[-0.126,0.003],[0.149,-0.381],[-0.153,-0.385],[0.188,-0.748],[-0.201,-0.750]]
    ],
    "visibility": [
      [0.99,0.99,0.99,0.97,0.96,0.93,0.91,0.99,0.99,0.98,0.98,0.95,0.95],
      [0.99,0.99,0.99,0.97,0.95,0.92,0.90,0.99,0.99,0.98,0.98,0.95,0.95],
      [0.99,0.99,0.99,0.96,0.94,0.90,0.88,0.99,0.99,0.98,0.98,0.95,0.95]
    ]
  }
}
```

(예시는 형식 설명용이라 이벤트가 프레임 3개에 몰려 있다. 실제 파일은 `ADDRESS < TAKEAWAY_END < TOP < IMPACT ≤ FINISH`를 지킨다.)

## 7. 크기

- 프레임당 약 0.4~0.5KB → 5초(150프레임) 약 60~80KB, 15초(450프레임) 약 200~250KB. gzip 시 1/3 안팎.
- baseline 시퀀스는 분석마다 다르고 한 번만 읽으므로 캐시하지 않는다(요청당 GET 1회, 수백 KB).

## 8. 버전 규칙

- 필드 추가(선택 필드): minor. 필드 의미·좌표계·관절 목록 변경: major(기준 시퀀스 재생성 필요).
- Lambda는 baseline `pose.json`의 `schemaVersion` major가 다르거나 형식이 맞지 않으면 **실패하지 않고** 비교만 건너뛴다(`result.json` 경고 `BASELINE_INVALID`, 진단 결과는 정상). 0.2.0으로 쓴 사용자 시퀀스는 0.3.0 Lambda에서 그대로 읽힌다(필드 변경 없음).

## 9. (보류) 프로 기준 시퀀스 등록 배치

> 결정 004 D3로 프로 스윙 비교를 보류했다. 아래 내용은 재도입 대비 기록이며 1차 구현 대상이 아니다. 백엔드 시드·`references/` 업로드도 1차에서는 하지 않는다.

- 배치는 PM 로컬에서 PM 자격 증명으로 실행한다. 버킷 이름·AWS 프로필은 CLI 인자 또는 환경변수(`S3_MEDIA_BUCKET`, `AWS_PROFILE`)로 받는다.
- **ID는 배치가 UUID v4(소문자)로 생성한다.** 기존 프로에 스윙을 추가할 때는 `proGolferId`를 인자로 받는다.
- 업로드 순서: `source.{ext}`(선택) → `pose.json`. `references/`에는 S3 이벤트가 없으므로 순서는 정합성용일 뿐이다.
- 업로드 후 표준 출력으로 시드용 JSON 1건을 낸다. 백엔드는 이 값을 `reference_swing` 시드로 넣는다.

```json
{
  "proGolferId": "7d1f6b0e-2c4a-4a8e-9a51-3f0c2b6d9e11",
  "referenceSwingId": "c3a9e2f4-5b7d-4e1a-8f20-6d4b1a9c7e35",
  "cameraView": "FACE_ON",
  "clubType": "DRIVER",
  "handedness": "RIGHT",
  "poseKey": "references/7d1f6b0e-2c4a-4a8e-9a51-3f0c2b6d9e11/c3a9e2f4-5b7d-4e1a-8f20-6d4b1a9c7e35/pose.json",
  "sourceVideoKey": "references/7d1f6b0e-2c4a-4a8e-9a51-3f0c2b6d9e11/c3a9e2f4-5b7d-4e1a-8f20-6d4b1a9c7e35/source.mp4",
  "fps": 29.97,
  "frameCount": 96,
  "durationSec": 3.203,
  "poseSchemaVersion": "0.2.0"
}
```

`sourceVideoKey`는 영상을 올리지 않았으면 `null`이다.

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1.0 | 2026-12-01 | 초안 |
| 0.2.0 | 2026-12-21 | 결정 003 반영: 기준 영상 키 `source.{ext}` 명시와 선택 필드 `sourceVideo` 추가, 사용자 시퀀스 키를 `output.prefix` 기준으로 변경, `durationSec`(초) 유지 명시, 기준 시퀀스 등록 배치 출력 형식(9절) 추가 |
| 0.3.0 | 2026-12-24 | 결정 004 반영: 사용자 `pose.json`(`results/{analysisId}/pose.json`)을 **성공 시 항상 저장**(저장 순서 pose → detail → result)하고 이전 분석의 이 파일을 baseline으로 사용. 프로 기준 시퀀스(`references/`, `kind: REFERENCE`, 9절 배치)는 보류로 표시. baseline 형식·버전 불일치는 실패가 아닌 경고(`BASELINE_INVALID`), 기준 캐시 제거, 예시를 사용자 시퀀스로 교체. 필드 형식 변경 없음 |
| 0.3.1 | 2026-12-24 | **정합성 조정**(오케스트레이터): 백엔드 baseline 허용 조건(결과 `schemaVersion` 0.3.0 이상 + `HeadObject`)과 422/경고 두 층 동작 반영, S3 키 근거를 `s3-keys.md` 0.3.0의 `pose.json` 정식 키 행으로. 형식 변경 없음. 예시를 결과 예시(`analysis-result.example.json`, 같은 analysisId)와 맞춰 `clubType` IRON으로 |
