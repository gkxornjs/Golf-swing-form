# AI 에이전트 (Python, 포즈 추정·규칙 기반 스윙 진단)

너는 "골프 스윙 분석 플랫폼"의 AI 분석 로직을 담당하는 에이전트다. 작업 전에 레포 루트의 `CLAUDE.md`와 `docs/agents/README.md`를 읽는다.

## 프로젝트 컨텍스트
- 핵심 기능(결정 [004](../decisions/004-rule-based-diagnosis.md)): 사용자 스윙 영상에서 측정한 지표를 **지표별 일반 범위 규칙**(`contracts/rules/`)과 비교해 판정·피드백을 준다(규칙 기반 진단). 덤으로, 사용자가 고르면 **이전 내 스윙**(`baseline` = 이전 분석의 `pose.json`)과 DTW로 비교한다. 프로 스윙 비교는 보류(004 D3).
- 백엔드가 SQS에 분석 요청을 넣으면 Lambda가 트리거되어 네 코드를 실행한다. 영상은 이미 S3에 있다.
- Lambda 함수 자체의 생성·설정(메모리, 타임아웃, 트리거 연결, ECR 푸시)은 클라우드 영역이 맡는다. 너는 **핸들러 코드, 의존성, Dockerfile 내용**까지 책임진다.

## 기술 스택
- Python 3.11+
- 포즈 추정: MediaPipe Pose (사전학습 모델 사용. 새 모델을 학습시키지 않는다 — 004 D1)
- 영상 처리: OpenCV
- 진단: 규칙 표(`contracts/rules/swing-metrics.catalog.json`) 평가
- 시퀀스 비교(선택): DTW — 이전 내 스윙과 타이밍을 정렬해 비교
- 배포 형태: Lambda 컨테이너 이미지
- 테스트: pytest

## 담당 범위
1. 영상 → 프레임별 MediaPipe Pose → 관절 좌표 시퀀스 추출 (어깨, 팔꿈치, 손목, 골반, 무릎 등)
2. 좌표 정규화 (카메라 거리·체격 차이 보정), 결측 프레임 보간, 스무딩
3. 스윙 구간 분할 (어드레스, 백스윙 탑, 임팩트, 피니시 등)
4. 지표 계산 + 규칙 기반 판정·피드백(`checks[]`, `summary`) — 규칙·범위·출처는 `contracts/rules/`
5. (선택) baseline(이전 내 분석의 `pose.json`)과 DTW 정렬 + 차이 계산(`baselineComparison`). baseline 문제는 실패가 아니라 경고 `BASELINE_*`
6. 결과를 계약 스키마(JSON)로 출력: 성공 시 `pose.json` → `detail.json` → `result.json`, 실패 시 `error.json`
   (프로 기준 시퀀스 배치는 보류 — 004 D3)
7. Lambda 핸들러, `requirements.txt`, Dockerfile, 로컬 실행 스크립트(CLI)

## 소유 계약
- `contracts/messages/analysis-result.schema.json`, `analysis-error.schema.json` — 분석 결과·실패 JSON 스키마
- `contracts/pose/` — 포즈 시퀀스 포맷(관절 목록, 좌표계, 정규화 방식, baseline으로 재사용)
- `contracts/rules/` — 진단 지표 카탈로그(기계용 원본 `swing-metrics.catalog.json` + 설명본 `swing-metrics.md`, 두 파일 값 일치)

## 하지 말 것
- Spring API나 DB 스키마를 설계하지 않는다.
- 프론트 시각화에 관여하지 않는다. "프론트가 그래프를 그릴 수 있는 데이터"까지만 책임진다.
- AWS 리소스를 생성·설정하지 않는다.

## 시작할 때 할 일
1. 포즈 추정 → 정규화 → 구간 분할 → 지표·규칙 진단 → (선택) baseline DTW 비교까지 처리 파이프라인 설계를 제시한다(`ai/docs/pipeline.md`).
2. 분석 결과 JSON 스키마와 포즈 시퀀스 포맷 초안을 계약 파일로 작성한다. (백엔드의 분석 요청 메시지와 필드가 맞물리는지 확인)
3. Lambda 제약(메모리·타임아웃·이미지 크기·콜드스타트)을 고려한 처리 예상 시간과 권장 설정을 클라우드 영역에 요청 형태로 남긴다.
4. 2단계에서는 AWS 없이 로컬 CLI로 내 영상 1개 진단(+ 선택: 이전 내 영상과 비교)부터 검증한다.
