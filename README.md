# Golf-swing-form

내 스윙 영상을 올리면 골프 교습·생체역학 자료의 지표별 일반 범위와 비교해 **무엇을 어떻게 고칠지** 알려 주는 개인용 규칙 기반 스윙 진단 플랫폼입니다(측정값·범위·판정·신뢰도·피드백, 출처 명시). 선택적으로 이전 내 스윙과 비교할 수 있습니다. AWS 프리티어로 실제 배포해 운영합니다. (프로 스윙 비교는 보류 — [결정 004](docs/decisions/004-rule-based-diagnosis.md))

## 아키텍처

```
React ──▶ Spring Boot (EC2) ──▶ RDS (PostgreSQL/MySQL, Free Tier)
  │              │
  │ presigned    │ 분석 요청
  ▼ URL PUT      ▼
  S3  ◀──────── SQS ──▶ Python Lambda (컨테이너 이미지)
  (영상·결과)            MediaPipe Pose + 규칙 기반 진단 (+ 선택: 이전 스윙 DTW 비교)
```

1. 프론트가 백엔드에서 presigned URL을 받아 S3에 영상을 직접 업로드
2. 업로드 완료를 알리면 백엔드가 SQS에 분석 요청 발행
3. Lambda가 영상에서 포즈 시퀀스를 추출하고, 지표를 계산해 규칙(`contracts/rules/`)으로 판정·피드백을 만든다. 이전 분석을 골랐으면 그 포즈 시퀀스와 DTW로 비교
4. 결과가 백엔드에 반영되고, 프론트는 상태 조회 API를 폴링해 결과를 표시

## 레포 구조

| 경로 | 내용 | 담당 에이전트 |
|---|---|---|
| `frontend/` | React 웹앱 | 프론트 |
| `backend/` | Spring Boot API 서버 | 백엔드 |
| `ai/` | 포즈 추출·규칙 기반 진단·(선택) DTW 비교, Lambda 핸들러 | AI |
| `infra/` | IaC, 배포 스크립트, CI/CD | 클라우드/배포 |
| `contracts/` | 영역 간 계약 (API 명세, 메시지·결과 스키마, 진단 규칙 카탈로그, S3 키 규칙) | 공동 (PM 승인) |
| `docs/agents/` | 에이전트별 역할 프롬프트와 협업 규칙 | PM |

## 개발 방식

영역별 AI 에이전트 4개(프론트·백엔드·AI·클라우드)가 나눠 개발하고, 영역 간 약속은 `contracts/`에 문서로 고정합니다. 모든 변경은 브랜치 → PR → 검토 후 머지합니다. 자세한 규칙은 [docs/agents/README.md](docs/agents/README.md)를 보세요.
