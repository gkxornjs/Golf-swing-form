# frontend

React + TypeScript 웹앱 "스윙 노트". 담당: 프론트 에이전트 ([docs/agents/frontend.md](../docs/agents/frontend.md))

계약 기준: `contracts/api/openapi.yaml` **0.4.0**, `contracts/messages/analysis-result.schema.json` **0.4.0**, `contracts/rules/swing-metrics.catalog.json` **0.2.0**, 결정 003~005.

## 실행

Node 22 이상, npm.

```bash
cd frontend
npm install
npm run dev        # 목업 모드: 백엔드 없이 MSW가 계약 예시로 API를 흉내 냄 (http://localhost:5173)
npm run dev:api    # 실제 백엔드: /api 를 VITE_API_PROXY_TARGET(기본 http://localhost:8080)으로 프록시
npm run build      # 운영 빌드 → dist/ (목업 코드·MSW 워커·목업 영상은 빠짐)
npm run build:mock && npm run preview   # 목업 모드 빌드를 preview 서버로 확인할 때
npm run lint
npm test
```

| 모드 | 명령 | API | API 키 |
|---|---|---|---|
| 목업 | `npm run dev` | MSW (서비스 워커) | 자동(`mock-key`) |
| 로컬 백엔드 | `npm run dev:api` | Vite 프록시 `/api` → 백엔드 | `.env.local`의 `VITE_API_KEY` 또는 화면 입력 |
| 운영 | `npm run build` | 같은 출처 `/api/v1` (CloudFront `/api/*` → EC2) | 화면에서 최초 1회 입력 |

### 목업 모드에서 상황 재현
업로드할 파일 이름으로 시나리오를 고른다(`src/mocks/handlers.ts` `scenarioFor`).

| 파일 이름에 포함 | 결과 |
|---|---|
| (없음) | 약 7초 뒤 `COMPLETED` |
| `long` 또는 `fail` | 4초 뒤 `FAILED` `VIDEO_TOO_LONG`(retryable=false → "다시 찍어서 올리기") |
| `retry` | `FAILED` `INTERNAL_ERROR`(retryable=true → "같은 영상으로 다시 분석") |
| `late` | 4초 뒤 `FAILED`, 20초 뒤 `COMPLETED`(FAILED → COMPLETED 전환) |

시드 데이터: OpenAPI `GET /analyses` 예시 3건(0.4 완료, 0.3.x 이전 방식, DTL 실패) + 추이 확인용 이전 FACE_ON 분석 2건(그중 12/26 건은 원본 영상 삭제 상태). 상태는 localStorage에 남는다. 설정 화면의 "목업 데이터 처음으로"로 초기화.

## 환경변수 (`.env.example`)

| 이름 | 기본 | 설명 |
|---|---|---|
| `VITE_API_BASE_URL` | `/api/v1` | API base. 운영은 CloudFront 같은 출처 |
| `VITE_API_PROXY_TARGET` | `http://localhost:8080` | `dev:api` 프록시 대상 |
| `VITE_API_KEY` | — | **개발 서버(`dev:api`)에서만** 쓰는 편의값. 운영 빌드에서는 읽지 않는다 |

`.env.local`은 커밋하지 않는다(루트 `.gitignore`).

### 인증 결정
- 빌드 결과물은 공개되므로 키를 번들에 넣지 않는다(OpenAPI 공통 규칙, 백엔드 요청 F-1). 사용자가 최초 1회 입력해 **localStorage**(`swing-note.settings`)에 둔다. 1인용 앱이라 이 정도로 충분하다고 판단했다.
- 모든 요청에 `X-API-Key`. `401 UNAUTHORIZED`면 저장된 키를 지우고 키 입력 화면으로 돌아간다. `X-Origin-Verify`는 보내지 않는다(CloudFront가 붙임).
- S3 presigned URL(업로드 PUT, `detail.json`, 영상)에는 키를 붙이지 않는다.

## API 타입 생성

손으로 쓴 API 타입은 없다. 모두 계약에서 생성한다.

```bash
npm run gen:api    # 계약이 바뀌면 실행
npm run check:api  # 생성물이 계약과 같은지 검사(CI용, 다르면 exit 1)
```

| 원본 | 생성물 | 도구 | 용도 |
|---|---|---|---|
| `../contracts/api/openapi.yaml` | `src/api/generated/openapi.ts` | openapi-typescript | 모든 API 요청·응답(`openapi-fetch` 타입 안전 클라이언트) |
| `../contracts/messages/analysis-result.schema.json` | `src/api/generated/analysis-result.ts` | json-schema-to-typescript | `detail.json`(`$defs/analysisDetail`)과 `baselineComparison` — OpenAPI 사본에는 느슨한 object로만 있어서 AI 스키마에서 직접 생성 |

**생성물은 커밋한다.** 이유: 프론트만 빌드하는 환경(예: `frontend/`만 복사하는 CI·Docker)에서도 빌드가 되고, 계약 변경이 PR diff에 타입 변화로 드러난다. 대신 `check:api`로 어긋남을 잡는다. `src/api/types.ts`는 생성 타입에 이름만 붙인 별칭이다.

## 구조

```
src/
  api/            generated/(계약에서 생성), types.ts(별칭), client.ts(openapi-fetch + 오류 변환), queries.ts(TanStack Query 훅)
  app/            App, routes(지연 로딩), Layout(상단/하단 내비, 테마), useTheme
  pages/          화면 단위 (Upload, Analysis, AnalysesList, Trends, Metrics, Settings)
  components/     Verdict(판정 기호·점수 표기), RangeBar, States, progress/, result/(ScoreCard, PhasePanel, RuleDetail, SwingViewer, SeriesChart, BaselineSection, LegacyResult)
  lib/            video(업로드 전 검사·S3 PUT), polling, failures(실패 코드별 안내), format, labels, score, overlay(캔버스 그리기)
  stores/         settings (zustand + persist: API 키, 테마)
  mocks/          MSW 핸들러, 계약 예시 로더, 결과 변형, 합성 detail.json
  styles/         tokens.css(디자인 토큰), app.css
scripts/          gen-types.mjs, make-mock-video.mjs
public/           favicon, mockServiceWorker.js·mock/swing.webm(목업 전용, 운영 빌드에서 제거)
```

- 서버 상태: TanStack Query. 가벼운 클라이언트 상태(키·테마): zustand.
- 오류: HTTP 상태가 아니라 problem+json **`code`**로 분기(`ApiError.code`). 서버가 아예 안 닿으면 `NETWORK`, CloudFront 502/503/504 HTML이면 `SERVER_UNAVAILABLE`("서버가 꺼져 있거나…", 클라우드 F7).

## 화면과 계약 대응

| 화면 | 경로 | 호출 | 계약 포인트 |
|---|---|---|---|
| 분석 요청(업로드) | `/` | `POST /videos/upload-url` → S3 `PUT` → `POST /videos/{videoId}/analyses`, (비교) `GET /analyses?status=COMPLETED&cameraView=` | 업로드 전 형식·200MiB·15초 검사(길이를 못 읽으면 경고만), `uploadHeaders` 그대로 + 파일 본문(Content-Length = `contentLength`), 진행률, 403이면 링크 만료 안내. 분석 요청이 실패해도 `videoId`를 기억해 재업로드 없이 다시 요청. `BASELINE_*` 422는 서버 메시지 + "비교 없이 분석 요청". baseline 후보는 같은 각도, 같은 클럽 우선(F-3) |
| 진행 상태 | `/analyses/:id` (미완료) | `GET /analyses/{id}` 폴링 | 3초, 5분 넘으면 15초 간격 + 지연 안내, `COMPLETED`/`FAILED`에서 중단. 실패: 코드별 한글 안내 + 서버 `message`, `retryable`로 "다시 분석"/"다시 촬영" 분기, 모르는 코드는 `message`만. FAILED→COMPLETED: "상태 다시 확인" 또는 재진입 시 서버 상태를 따름 |
| 진단 결과 | `/analyses/:id` (완료) | `GET /analyses/{id}/result`, `detail.url`(S3 직접), `GET /metrics` | 005 순서: 종합 점수(+"규칙 기반 점수", null이면 `overallUnavailableMessage`) → 구간 카드 7개(`phaseScores`, null이면 `unavailableMessage`) → 구간 패널의 규칙별 점수·`phaseDeduction`·판정 → 규칙 상세(값, 범위 막대, 피드백, 신뢰도, 출처). 상위 개선 포인트(`topImprovements`)에서 해당 구간·규칙으로 이동. 영상 + 캔버스 스켈레톤(`landmarks`·`skeletonEdges`, visibility < 0.5는 흐리게/점선), 이벤트 점프, `checkOverlays`, 지표 시간 곡선(recharts). `videoAvailable=false`면 스켈레톤만. baseline이 있으면 비교 표 + 이전 자세 겹쳐 보기. `warnings[].message` 그대로 표시. 0.3.x 결과는 점수 숨기고 "이전 방식" |
| 내 분석 목록 | `/analyses` | `GET /analyses` | 종합 점수 + 7칸 구간 점수 띠, 촬영 각도·클럽 필터, `scoreScheme≠PHASE_WEIGHTED`면 "이전 방식", 실패 사유 |
| 지표 추이 | `/trends` | `GET /metrics/{id}/history?cameraView&clubType&rulesLine` | 같은 각도·같은 `rulesLine`만(기본 = 카탈로그 버전 줄), 측정값/규칙 점수 전환, 판정 기호 점, 범위가 모두 같을 때만 범위 띠 |
| 지표 설명 | `/metrics` | `GET /metrics` | 판정 문구·설명, 구간 7개(설명·비중·미측정 사유), 지표별 클럽 범위·근거·2D 한계·출처 링크 |
| 설정 | `/settings` | — | API 키 확인·삭제, 화면 모드, (목업) 데이터 초기화 |

### 표시 원칙
- **판정 문구는 하드코딩하지 않는다**: 결과의 `verdictLabel` → 카탈로그 `verdictLabels` → (둘 다 없을 때만) 같은 문구의 대체값. 구간·지표 이름·피드백·사유 문구도 데이터에서.
- **색만으로 판정을 구분하지 않는다**: 골프 스코어카드 표기를 빌렸다. 양호 = 원, 확인해 볼 점 = 네모, 개선 포인트 = 겹네모, 참고 = 점선 원, 측정 불가 = 사선. 항상 한글 문구와 함께.
- **점수 색 = 판정 의미**: 규칙 점수 정의(swing-metrics.md 2.5.1)의 구간을 구간·종합 점수에도 그대로 쓴다. 100 양호 / 60–99 확인해 볼 점 / 0–59 개선 포인트(`lib/score.ts`).
- 단위: 각도 `5.5°`(2D 각도), 몸통 길이 배수 `−7.3 %`(몸통 길이 대비, "약 −3.6 cm, 몸통 50 cm 가정" 병기), 템포 `3.1 : 1`.
- "규칙 기반 점수이며 실력 점수가 아님", 카탈로그 `notice`(체형·클럽에 따라 다른 일반 범위), 2D 추정 한계, 촬영 각도 간 비교 금지를 결과 화면에 표시.

### 디자인
- 개념: 인쇄된 골프 스코어카드·야디지북. 회녹색 카드지 바탕, 슬레이트 잉크, 브랜드 색은 페어웨이 녹색 하나, 깃발 노랑은 "지금 보는 것"(선택 구간, 재생 위치, 현재 이벤트)에만.
- 토큰: `src/styles/tokens.css`(색·글꼴·간격·모서리), 다크 모드는 시스템 설정 + 수동 전환(`data-theme`).
- 글꼴: IBM Plex Sans KR(본문), Barlow Condensed(숫자, 스코어카드 숫자 느낌). `@fontsource`로 번들.
- 모바일 우선(하단 탭 바, 44px 터치 영역, 세이프 에어리어), 960px 이상에서 결과 화면 2단.
- 키보드 포커스 표시, `prefers-reduced-motion` 존중, 차트에는 같은 내용의 표·텍스트를 함께 둔다.

## 테스트

`npm test` (vitest + Testing Library + MSW node 서버, 목업과 같은 핸들러 사용)

| 파일 | 내용 |
|---|---|
| `lib/score.test.ts` | 점수 구간, 결과 버전 판별, 값 표기 |
| `lib/video.test.ts` | 업로드 전 검사(15초 경계, 200MiB, 형식, 길이 못 읽음, 확장자로 Content-Type 추론) |
| `lib/polling.test.ts` | 폴링 간격 규칙(3초 → 5분 후 15초 → 종료) |
| `api/client.test.ts` | `X-API-Key`, problem `code` 분기, 504 HTML, 네트워크 오류, 401 → 키 재입력 |
| `components/result/ScoreCard.test.tsx` | 종합 점수·null 사유, 구간 7칸, 판정 문구가 카탈로그에서 옴 |
| `components/result/ResultView.test.tsx` | 개선 포인트 구간이 열림, 규칙 점수·감점, 측정 불가 구간 사유, INFO 점수 제외, 이전 방식 결과, 영상 삭제 안내 |
| `components/progress/Polling.test.tsx` | PROCESSING → COMPLETED, FAILED에서 폴링 중단, retryable 분기, FAILED → COMPLETED, 404 |
| `pages/UploadPage.test.tsx` | 15초 초과 차단, presign → PUT(서명 헤더) → 분석 요청 → 진행 화면, baseline 422 후 비교 없이 재요청 |

## 목업 영상 다시 만들기
`npm run mock:video` (ffmpeg 필요). `src/mocks/synthPose.ts`의 합성 스윙으로 `public/mock/swing.webm`(약 50KB)을 그린다. 이벤트 프레임과 이벤트 시점 값이 `analysis-result.example.json`과 같아 오버레이·곡선·규칙 카드가 서로 맞는다. 루트 `.gitignore`가 `*.mp4`를 막아 webm으로 둔다.
