```
status: draft
owner: ai
version: 0.1.1
```

# 스윙 진단 지표 카탈로그 (규칙 기반 진단)

결정 [004](../../docs/decisions/004-rule-based-diagnosis.md)(규칙 기반 스윙 진단)의 계약 문서다. 사용자 스윙에서 측정한 값을 **지표별 일반 범위**와 비교해 판정·피드백을 만드는 규칙을 정의한다.

- 이 문서가 정하는 것: 지표 목록(`metricId`), 측정 방법, 일반 범위(판정 경계), 측정 신뢰도, 근거 강도, 판정 규칙, 피드백 문구, 출처.
- **기계용 원본은 [`swing-metrics.catalog.json`](swing-metrics.catalog.json)**(형식: [`swing-metrics.catalog.schema.json`](swing-metrics.catalog.schema.json))이다. 이 문서는 사람이 읽는 설명본이며, 두 파일의 지표 목록·뷰·시점·단위·범위·신뢰도·근거 강도·피드백 문구·출처는 같아야 한다(교차 점검 스크립트로 확인). 값을 바꿀 때는 JSON과 이 문서를 같은 PR에서 함께 고치고 버전을 맞춘다(`catalogVersion` = 이 문서의 version = 결과 `pipeline.rulesVersion`). 백엔드 `GET /api/v1/metrics`는 JSON을 그대로 응답한다.
- 결과 형식은 [`analysis-result.schema.json`](../messages/analysis-result.schema.json) 0.3.x의 `checks[]`가 이 문서를 따른다(`pipeline.rulesVersion` = 이 문서의 version).
- 포즈 좌표·관절 정의는 [`contracts/pose/pose-sequence.md`](../pose/pose-sequence.md), 시계열 지표(`seriesId`) 계산은 [`ai/docs/pipeline.md`](../../ai/docs/pipeline.md) 6절.
- **범위는 "정답"이 아니라 "투어·숙련 골퍼에서 흔히 관찰되는 범위"다.** 체형·클럽·스타일에 따라 범위 밖이어도 좋은 스윙일 수 있다(004 D1). 결과 화면에 이 점을 표시한다.

---

## 1. 공통 정의

### 1.1 용어와 좌표
- **리드**: 타깃 쪽(오른손 골퍼의 왼쪽), **트레일**: 반대쪽. 손잡이는 요청의 `handedness.user`(없으면 RIGHT 가정).
- 각도는 **픽셀 좌표(종횡비 보정)에서 계산한 2D 투영 각도**(도). 실제 3D 관절 각도가 아니다.
- 변위는 **몸통 길이 S**(어깨 중점–골반 중점 거리, 어드레스 구간 중앙값, `pose-sequence.md` 2.2) 배수. 단위 `TORSO_LENGTH`.
- 이벤트(`ADDRESS`, `TOP`, `IMPACT`, `FINISH`)는 `pipeline.md` 5절 휴리스틱으로 찾은 근사 시점이다. 이벤트 시점의 값은 **이벤트 ±1프레임 평균**.
- 부호: 각 지표 정의에 적는다. "타깃 방향 +"는 영상에서 자동 추정한 타깃 방향 기준(`pipeline.md` 4절).

### 1.2 인치 → 몸통 길이 환산 (가정)
출처 자료는 대부분 인치(in)·cm 단위다. 이 문서는 **S ≈ 50 cm(≈ 20 in)** 로 가정해 **1 in ≈ 0.05 S, 1 cm ≈ 0.02 S**로 환산한다.
- 이 값은 성인 신장 160~185 cm에서 어깨 높이와 고관절 높이 차이를 대략 잡은 **AI 추정값이며 웹 출처로 확인하지 못했다.** 체격에 따라 S는 대략 40~60 cm(±20%)로 달라질 수 있다.
- 그래서 변위 지표는 CAUTION 띠를 넓게 잡았다. 이후 사용자 키를 선택 입력으로 받으면 cm로 직접 판정할 수 있다(열린 문제 8절).

### 1.3 측정 신뢰도 (`confidence`)
2D 단일 카메라 + MediaPipe로 이 값을 얼마나 믿을 수 있는지. 지표·촬영 각도별 기본값을 아래 표에 두고, 2.4의 조건에서 낮춘다.

| 값 | 의미 | 판정 |
|---|---|---|
| `HIGH` | 2D 투영이 실제 동작을 잘 대변. 관절 검출 안정 | 판정 |
| `MEDIUM` | 경향은 유효, 절대값은 수 도·수 cm 오차 가능 | 판정 |
| `LOW` | 투영 왜곡·가림이 커서 값 자체를 믿기 어려움 | **판정하지 않고 `INFO`** |

### 1.4 근거 강도 (`evidenceLevel`)
기준 범위가 얼마나 단단한 자료에 기대는지. 측정 신뢰도와 별개다.

| 값 | 기준 | 판정 제한 |
|---|---|---|
| `A` | 투어 선수 다수의 측정 분포(평균·표준편차·사분위 등)가 공개된 자료 | 없음 |
| `B` | 연구 평균 1개, 소표본 연구, 또는 범위만 있고 측정 방법이 불명확한 자료 | 없음(범위를 넓게 잡음) |
| `C` | 정성 자료(교습 개념)만 있거나, 측정 대상이 다른 근사 지표 | **`NEEDS_WORK`를 내지 않는다**(최대 `CAUTION`) |

---

## 2. 판정 규칙

### 2.1 판정값 (`verdict`)

| 값 | 화면 표현(권장) | 조건 |
|---|---|---|
| `GOOD` | 일반 범위 | `good.min ≤ value ≤ good.max` |
| `CAUTION` | 확인 필요 | GOOD 밖이고 `caution.min ≤ value ≤ caution.max` |
| `NEEDS_WORK` | 개선 필요 | CAUTION 범위 밖 |
| `INFO` | 참고값 | 측정 신뢰도 `LOW`(2.4 적용 후) 또는 범위가 정의되지 않은 지표. 값과 참고 범위만 보여주고 판정하지 않는다 |
| `UNAVAILABLE` | 측정 불가 | 필요한 관절이 결측(null)이거나 이벤트를 찾지 못함 |

- 범위 경계값은 안쪽(GOOD 쪽)에 포함한다. `caution`은 `good`을 포함하는 더 넓은 구간이다.
- 근거 강도 `C`이면 `NEEDS_WORK`를 `CAUTION`으로 낮춘다(1.4).
- `deviation`: GOOD 범위보다 작으면 `BELOW`, 크면 `ABOVE`, 안이면 `null`. 피드백 문구는 이 값으로 고른다(INFO도 범위가 있으면 계산).

> 이름 제안: 사용자에게 "틀림"으로 읽히지 않도록 화면 문구는 `GOOD`=“일반 범위”, `CAUTION`=“확인해 볼 점”, `NEEDS_WORK`=“개선 포인트”를 권장한다(계약 값은 영문 enum 유지).

### 2.2 클럽별 범위
- `DRIVER`와 `IRON`을 따로 둔 지표가 있다. **`WEDGE`는 `IRON` 범위를 쓴다**(웨지 전용 자료를 찾지 못함).
- 클럽 구분이 없는 지표는 표에 "공통"으로 적는다.

### 2.3 이벤트 오차와 경고에 따른 조정
| 조건 | 조정 |
|---|---|
| 지표에 필요한 관절의 `visibility`가 이벤트 ±1프레임 중 하나라도 0.5 미만(보간값) | 해당 지표 신뢰도 한 단계 낮춤 (HIGH→MEDIUM→LOW) |
| 필요한 관절 좌표가 null | `UNAVAILABLE` |
| 경고 `IMPACT_UNCERTAIN` | `IMPACT` 시점 지표와 `TEMPO_RATIO` 신뢰도 한 단계 낮춤 |
| 경고 `ADDRESS_NOT_STABLE` | `ADDRESS` 시점 지표와 어드레스 기준 변위 지표 신뢰도 한 단계 낮춤 |
| 경고 `FINISH_NOT_CAPTURED` | `FINISH` 시점 지표 `UNAVAILABLE` |
| 경고 `FPS_METADATA_SUSPECT` | `TEMPO_RATIO` → `INFO` |

### 2.4 상위 개선 포인트 (`summary.topImprovements`, 0~3개)
1. 후보: verdict가 `NEEDS_WORK` 또는 `CAUTION`인 check (`INFO`, `UNAVAILABLE` 제외).
2. 정렬: `NEEDS_WORK` 먼저 → 같은 판정 안에서는 `가중치 × 이탈도` 내림차순.
   - 이탈도 = GOOD 경계에서 벗어난 양 / (GOOD 경계와 CAUTION 경계 사이 폭). 예: 1.0이면 CAUTION 경계에 닿음.
   - 가중치는 2.5의 `w`.
3. 최대 3개. 후보가 없으면 빈 배열(“눈에 띄는 개선 포인트 없음”).

### 2.5 종합 점수 (`summary.overallScore`, 선택)
**제안: 내되 “규칙 통과율”로 표시하고 실력 점수로 쓰지 않는다.** PM이 화면 노출 여부를 정한다(스키마에서는 선택 필드, 계산 불가 시 `null`).

```
대상: verdict ∈ {GOOD, CAUTION, NEEDS_WORK}인 check
w = w_conf × w_evid      w_conf: HIGH 1.0, MEDIUM 0.7      w_evid: A 1.0, B 0.8, C 0.5
s = GOOD 1.0, CAUTION 0.5, NEEDS_WORK 0.0
overallScore = round(100 × Σ(w·s) / Σw)        대상이 4개 미만이면 null
```
한계:
- 촬영 각도마다 지표 세트가 달라 **FACE_ON 점수와 DOWN_THE_LINE 점수는 비교할 수 없다.**
- 같은 스윙도 이벤트·랜드마크 오차로 판정이 경계에서 바뀌면 점수가 수 점~십여 점 움직인다(측정 노이즈 바닥 미측정, 8절).
- 범위 안 = 좋은 스윙이 아니다. 몇 개 지표의 통과율일 뿐이며 볼 결과(거리·방향)와의 관계는 검증하지 않았다.
- 버전(`rulesVersion`)의 major.minor가 다르면 판정·점수를 비교하지 않는다. patch만 다르면(예: 0.1.0 ↔ 0.1.1) 판정 규칙·범위·문구는 같고 문서·형식만 바뀐 것이다.

---

## 3. 지표 요약

| metricId | 이름 | 뷰 | 시점 | 단위 | 기본 신뢰도 | 근거 | 클럽별 범위 |
|---|---|---|---|---|---|---|---|
| `TEMPO_RATIO` | 템포(백스윙:다운스윙) | 공통 | ADDRESS→TOP / TOP→IMPACT | `RATIO` | MEDIUM | A | O |
| `SHOULDER_TILT_ADDRESS` | 어드레스 어깨 기울기 | FACE_ON | ADDRESS | `DEGREE` | MEDIUM | B | O |
| `HEAD_SWAY_TOP` | 백스윙 머리 좌우 이동 | FACE_ON | ADDRESS→TOP | `TORSO_LENGTH` | HIGH | B | 공통 |
| `HEAD_LIFT_TOP` | 백스윙 머리 상하 이동 | 공통 | ADDRESS→TOP | `TORSO_LENGTH` | HIGH | B | 공통 |
| `PELVIS_SWAY_TOP` | 탑 골반 좌우 이동(스웨이) | FACE_ON | ADDRESS→TOP | `TORSO_LENGTH` | MEDIUM | A | O |
| `PELVIS_SHIFT_IMPACT` | 임팩트 골반 타깃 쪽 이동(체중 이동 근사) | FACE_ON | ADDRESS→IMPACT | `TORSO_LENGTH` | MEDIUM | A | O |
| `SPINE_TILT_IMPACT` | 임팩트 상체 기울기(축 기울기) | FACE_ON | IMPACT | `DEGREE` | MEDIUM | A | O |
| `FINISH_BALANCE` | 피니시 골반 위치(리드 발 쪽, 체중 근사) | FACE_ON | FINISH | `RATIO` | MEDIUM | C | 공통 |
| `LEAD_ARM_TOP` | 탑 리드 팔 각도 | FACE_ON | TOP | `DEGREE` | **LOW → INFO** | C | — |
| `SPINE_FORWARD_BEND_ADDRESS` | 어드레스 척추 전경각 | DOWN_THE_LINE | ADDRESS | `DEGREE` | MEDIUM | B | 공통 |
| `TRAIL_KNEE_EXTENSION_TOP` | 백스윙 트레일 무릎 펴짐 | DOWN_THE_LINE | ADDRESS→TOP | `DEGREE` | MEDIUM | A | O |
| `PELVIS_THRUST_IMPACT` | 임팩트 골반 볼 쪽 이동(얼리 익스텐션) | DOWN_THE_LINE | ADDRESS→IMPACT | `TORSO_LENGTH` | MEDIUM | B | 공통 |
| `FORWARD_BEND_CHANGE_IMPACT` | 척추각 유지(임팩트−어드레스) | DOWN_THE_LINE | ADDRESS→IMPACT | `DEGREE` | **LOW → INFO** | C | 공통 |

- FACE_ON: 판정 8개 + 참고 1개. DOWN_THE_LINE: 판정 5개 + 참고 1개(`TEMPO_RATIO`, `HEAD_LIFT_TOP`은 두 뷰 공통).
- 해당 뷰에서 측정하지 않는 지표는 결과 `checks[]`에 **넣지 않는다.**
- 이 표의 기본 신뢰도에 2.3 조정을 적용한 값이 결과의 `confidence`다.

---

## 4. FACE_ON + 공통 지표

### 4.1 `TEMPO_RATIO` — 템포(백스윙:다운스윙 시간비)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | 공통 / ADDRESS→TOP(백스윙), TOP→IMPACT(다운스윙) |
| 계산 | `(t[TOP] − t[ADDRESS]) / (t[IMPACT] − t[TOP])`, `t` = `frames.timeSec` |
| 단위 | `RATIO` |
| 범위 | DRIVER: GOOD 2.7~5.1 / CAUTION 2.3~5.5 · IRON: GOOD 2.9~4.7 / CAUTION 2.5~5.1 |
| 범위 근거 | Sportsbox AI 3D 투어 DB(남녀 각 100명, 드라이버·미드 아이언): 평균 3.7~3.9:1, 투어 범위(평균±1SD) 남자 드라이버 2.7~5.1, 남자 미드 아이언 2.9~4.7, 여자 드라이버 3.0~4.8, 여자 미드 아이언 3.0~4.4 [SBX-TEMPO]. 성별을 모르므로 남녀 범위의 합집합. CAUTION 띠(±0.4)는 이벤트 오차(±2프레임 → 비율 ±0.3, `pipeline.md` 8절)를 감안한 AI 판단 |
| 신뢰도 | MEDIUM — 30fps에서 다운스윙(투어 약 0.25초)은 7~8프레임뿐이라 1~2프레임 오차가 비율에 크게 반영됨. 클럽 미추적이라 IMPACT는 손 위치 근사 |
| 2D 한계 | 시간 지표라 투영 영향 없음. 이벤트 정의가 출처(클럽 움직임 기준)와 다름(손 기준). 슬로모션 영상 fps 메타데이터 오류 시 무효(2.3) |
| 피드백 BELOW | 백스윙이 다운스윙에 비해 짧습니다(서두르는 백스윙). 탑에서 잠깐 멈춘다는 느낌으로 백스윙을 끝까지 완성한 뒤 내려와 보세요. |
| 피드백 ABOVE | 백스윙에 비해 다운스윙이 느립니다. 백스윙 크기는 그대로 두고, 메트로놈 앱으로 '백스윙 3박-다운스윙 1박' 리듬을 연습해 보세요. |
| 피드백 GOOD | 백스윙과 다운스윙의 시간 비율이 투어 선수 범위 안입니다. |
| 출처 | SBX-TEMPO, GROBER-2006(배경: 템포가 샷 길이에 덜 민감하다는 모델) |

메모: 흔히 말하는 "3:1"(Tour Tempo, 프레임 계수)은 Sportsbox 3D 자료에서 평균 3.7~3.9로 나타났다 [SBX-TEMPO]. 3:1을 정답으로 두지 않는다.

### 4.2 `SHOULDER_TILT_ADDRESS` — 어드레스 어깨 기울기
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | FACE_ON / ADDRESS |
| 계산 | 리드 어깨→트레일 어깨 선이 수평과 이루는 각, **트레일 어깨가 낮으면 +**. 시계열 `SHOULDER_TILT`(리드 어깨가 낮으면 +)의 부호를 뒤집은 값: `−SHOULDER_TILT[ADDRESS]` |
| 단위 | `DEGREE` |
| 범위 | DRIVER: GOOD 6~16 / CAUTION 2~20 · IRON: GOOD 4~13 / CAUTION 0~18 |
| 범위 근거 | GOLFTEC 모션 데이터: 투어 선수는 셋업에서 어깨가 오른쪽(오른손 골퍼의 트레일 쪽)으로 약 8° 기울어 있고, 슬라이스 아마추어 예시는 약 0° [GOLFTEC-TILT]. 평균 1개뿐이라 분포를 모르므로 ±5° 내외로 넓게 잡음(AI 판단). 드라이버 범위를 +2° 옮긴 것은 AI 판단이다: 축 기울기가 클수록(리드 쪽이 높을수록) 탄도가 높아진다는 정성 설명 [TITLEIST-AXIS]과, 임팩트 축 기울기가 드라이버에서 아이언보다 평균 약 4° 크다는 자료 [GEARS-TILT]를 근거로 했다. 어드레스 드라이버 수치 자료는 찾지 못했다 |
| 신뢰도 | MEDIUM — 정지 자세라 어깨 검출은 안정적. 단 **카메라가 기울어 있으면(삼각대 수평 오차) 그 각도가 그대로 더해진다** |
| 2D 한계 | FACE_ON은 정면 평면을 보므로 어깨선 기울기를 잘 담는다. 상체를 숙인 상태라 어깨선 일부가 깊이 방향 성분을 가져 실제보다 작게 보일 수 있음 |
| 피드백 BELOW | 어드레스에서 어깨가 거의 수평이거나 리드 어깨가 더 낮습니다. 트레일 손이 아래에 있으니 트레일 어깨를 조금 낮춰 상체를 타깃 반대쪽으로 살짝 기울여 서 보세요. |
| 피드백 ABOVE | 어드레스에서 트레일 어깨가 많이 낮습니다. 볼 위치가 너무 앞쪽은 아닌지 확인하고 상체 기울기를 조금 줄여 보세요. |
| 피드백 GOOD | 어드레스 어깨 기울기가 일반 범위 안입니다. |
| 출처 | GOLFTEC-TILT, TITLEIST-AXIS, GEARS-TILT |

### 4.3 `HEAD_SWAY_TOP` — 백스윙 머리 좌우 이동
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | FACE_ON / ADDRESS→TOP |
| 계산 | 코(`NOSE`) x의 (TOP − ADDRESS) 픽셀 변위 × 타깃 방향 부호 / S. **타깃 방향 +**(타깃 반대쪽 이동은 −). 시계열 `HEAD_SWAY[TOP]` |
| 단위 | `TORSO_LENGTH` |
| 범위 | 공통: GOOD −0.17~+0.04 / CAUTION −0.21~+0.10 |
| 범위 근거 | Byrne & Kenny(2008, 6카메라 마커 모션캡처): 백스윙 탑 머리 좌우 이동이 핸디캡 5.5 미만 그룹 54.7±29.6 mm, 고핸디캡 그룹 123.7±17.2 mm [BYRNE-2008]. GOOD 하한 = 저핸디캡 평균+1SD(약 8.4 cm ≈ 0.17 S), NEEDS_WORK 경계 = 고핸디캡 평균−1SD(약 10.6 cm ≈ 0.21 S). 저핸디캡 그룹이 **4명**뿐이고 부호 정의가 논문에 명시되지 않아(타깃 반대쪽으로 가정) 근거 B. 타깃 쪽 이동 상한(+0.04/+0.10)은 TPI의 리버스 스파인·체중 역이동 개념 [TPI-CHAR]에 기댄 AI 판단 |
| 신뢰도 | HIGH — 코 랜드마크는 가장 안정적인 점이고, 좌우 변위는 정면 평면 성분이다 |
| 2D 한계 | 머리 회전(얼굴이 돌아감)만으로 코의 x가 약간 이동한다(수 cm). 골퍼가 카메라 쪽으로 다가가면 스케일 오차 |
| 피드백 BELOW | 백스윙에서 머리가 타깃 반대쪽으로 많이 밀렸습니다. 트레일 무릎이 바깥으로 밀리지 않게 버티고, 제자리에서 몸통을 돌린다는 느낌으로 올라가 보세요. |
| 피드백 ABOVE | 백스윙에서 머리가 타깃 쪽으로 움직였습니다(체중이 리드 쪽에 남는 경향). 백스윙 때 가슴이 트레일 다리 위로 오도록 회전해 보세요. |
| 피드백 GOOD | 백스윙 동안 머리 좌우 움직임이 일반 범위 안입니다. |
| 출처 | BYRNE-2008, TPI-CHAR |

### 4.4 `HEAD_LIFT_TOP` — 백스윙 머리 상하 이동 (FACE_ON · DOWN_THE_LINE 공통)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | 공통 / ADDRESS→TOP |
| 계산 | 코 y의 (TOP − ADDRESS) 픽셀 변위 / S, **위쪽 +**. 새 시계열 `HEAD_LIFT` |
| 단위 | `TORSO_LENGTH` |
| 범위 | 공통: GOOD −0.08~+0.08 / CAUTION −0.16~+0.16 |
| 범위 근거 | Byrne & Kenny(2008): 탑에서 머리 상하 이동이 저핸디캡 19.7±21.0 mm, 고핸디캡 117.8±37.6 mm [BYRNE-2008]. GOOD = 저핸디캡 평균+1SD(약 4 cm ≈ 0.08 S), NEEDS_WORK 경계 = 고핸디캡 평균−1SD(약 8 cm ≈ 0.16 S). 방향 부호는 논문에 없어 대칭으로 둠. Penn State 자료: 좋은 골퍼의 탑 시점 몸통 상하 이동 0~2 in 하강 [PSU-LIN]과도 어긋나지 않음 |
| 신뢰도 | HIGH (두 뷰 모두) — 상하 이동은 두 카메라 모두에서 이미지 평면 성분 |
| 2D 한계 | 고개를 숙이거나 드는 동작(목 굴곡)도 코의 y를 바꾼다. 몸 전체가 아니라 머리 위치 지표다 |
| 피드백 BELOW | 백스윙에서 머리가 내려갔습니다. 무릎을 더 굽히거나 상체를 더 숙이지 말고 어드레스 높이를 유지한 채 회전해 보세요. |
| 피드백 ABOVE | 백스윙에서 머리가 올라갔습니다(일어서는 동작). 어드레스의 상체 숙임과 무릎 굽힘을 유지한 채 회전해 보세요. |
| 피드백 GOOD | 백스윙 동안 머리 높이가 일반 범위 안에서 유지되었습니다. |
| 출처 | BYRNE-2008, PSU-LIN |

### 4.5 `PELVIS_SWAY_TOP` — 탑 골반 좌우 이동(스웨이)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | FACE_ON / ADDRESS→TOP |
| 계산 | 골반 중심(양 고관절 중점) x의 (TOP − ADDRESS) 변위 × 타깃 방향 부호 / S, **타깃 방향 +**. 시계열 `PELVIS_SWAY[TOP]` |
| 단위 | `TORSO_LENGTH` |
| 범위 | DRIVER: GOOD −0.09~+0.025 / CAUTION −0.14~+0.075 · IRON: GOOD −0.05~+0.05 / CAUTION −0.10~+0.10 |
| 범위 근거 | Sportsbox AI 3D 투어 DB(그룹별 100명): 탑 골반 좌우 이동 투어 범위(평균±1SD) 남자 드라이버 −1.7~+0.5 in, 남자 미드 아이언 −1.0~+1.0 in, 여자 드라이버 −1.8~−0.2 in, 여자 미드 아이언 −0.9~+0.5 in [SBX-SWAY] → 남녀 합집합을 0.05 S/in로 환산해 GOOD. Penn State 자료도 탑 골반 ±1 in [PSU-LIN]. CAUTION 띠(약 1 in)는 환산 오차(1.2절)와 고관절 랜드마크 오차를 감안한 AI 판단. TPI 정의: 스웨이 = 백스윙 중 하체가 타깃 반대쪽으로 과하게 이동 [TPI-CHAR] |
| 신뢰도 | MEDIUM — 고관절 랜드마크는 옷 위에서 추정되어 어깨보다 부정확. 골반이 회전해도 두 고관절의 중점은 대체로 유지됨 |
| 2D 한계 | 투어 선수도 백스윙 도중(최대 지점)에는 1~2 in 밀렸다가 탑에서 되돌아온다 [SBX-SWAY]. 이 지표는 **탑 시점만** 본다 |
| 피드백 BELOW | 백스윙 탑에서 골반이 타깃 반대쪽으로 밀렸습니다(스웨이). 트레일 발 안쪽에 체중을 버티며 골반을 옆으로 밀지 말고 돌려 보세요. |
| 피드백 ABOVE | 백스윙 탑에서 골반이 타깃 쪽으로 이동했습니다. 백스윙 때 체중이 트레일 쪽에 실리도록 골반을 제자리에서 돌려 보세요. |
| 피드백 GOOD | 백스윙 탑에서 골반 위치가 일반 범위 안입니다. |
| 출처 | SBX-SWAY, PSU-LIN, TPI-CHAR |

### 4.6 `PELVIS_SHIFT_IMPACT` — 임팩트 골반 타깃 쪽 이동 (체중 이동 **근사**)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | FACE_ON / ADDRESS→IMPACT |
| 계산 | `PELVIS_SWAY[IMPACT]`(타깃 방향 +) |
| 단위 | `TORSO_LENGTH` |
| 범위 | DRIVER: GOOD 0.125~0.30 / CAUTION 0.06~0.40 · IRON: GOOD 0.15~0.30 / CAUTION 0.075~0.40 |
| 범위 근거 | Sportsbox: 임팩트 골반 평균 +4.5 in(남자 드라이버), +4.8 in(남자 미드 아이언), 남자 드라이버 투어 범위 2.8~6.2 in [SBX-SWAY]. GEARS 투어 선수 61스윙: 아이언 평균 4.7 in(사분위 3.2~5.5, 최저 1.6), 드라이버 평균 3.5 in(사분위 2.4~4.1) [GEARS-TILT]. Penn State: 임팩트 2~6 in [PSU-LIN]. → GOOD 아이언 3~6 in, 드라이버 2.5~6 in. 하한 CAUTION 띠는 GEARS 최저값 부근, 상한 8 in는 AI 판단. TPI 정의: 행잉 백 = 다운스윙 중 타깃 쪽 체중 이동 없음, 슬라이드 = 다운스윙 중 하체가 타깃 쪽으로 과하게 이동 [TPI-CHAR] |
| 신뢰도 | MEDIUM — 4.5와 같은 이유 + 임팩트 전후 모션 블러 |
| 2D 한계 | **체중(압력 중심) 이동을 직접 재지 않는다.** 골반 위치로 추정한 근사값이다(004 D2). 압력판 연구에서는 임팩트에 체중이 뒷발 쪽에 남는 "리버스" 패턴도 프로~고핸디캡에 고루 나타나며 기술 오류가 아니라는 결과가 있다 [BALL-2006] |
| 피드백 BELOW | 임팩트에서 골반이 타깃 쪽으로 충분히 이동하지 않았습니다(체중이 뒤에 남는 경향). 다운스윙을 리드 발로 지면을 누르는 동작으로 시작해 보세요. |
| 피드백 ABOVE | 임팩트에서 골반이 타깃 쪽으로 많이 밀렸습니다(슬라이드 경향). 리드 다리를 버팀목처럼 세우고 골반을 밀기보다 돌려 보세요. |
| 피드백 GOOD | 임팩트에서 골반이 타깃 쪽으로 일반 범위만큼 이동했습니다. |
| 출처 | SBX-SWAY, GEARS-TILT, PSU-LIN, TPI-CHAR, BALL-2006 |

### 4.7 `SPINE_TILT_IMPACT` — 임팩트 상체 기울기(축 기울기)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | FACE_ON / IMPACT |
| 계산 | 골반 중점→어깨 중점 선이 수직에서 기운 각, **타깃 반대쪽(트레일 쪽) 기울기 +**. 시계열 `SPINE_SIDE_BEND[IMPACT]` |
| 단위 | `DEGREE` |
| 범위 | DRIVER: GOOD 11~25 / CAUTION 7~30 · IRON: GOOD 8~20 / CAUTION 4~25 |
| 범위 근거 | GEARS 투어 선수 61스윙, 정면에서 본 가상 척추 기울기(90° = 수직) 임팩트 값: 아이언 평균 103.9°(사분위 101.2~106.5, 최저 94.5, 최고 113.4, SD 4.4), 드라이버 평균 108.0°(사분위 104.0~111.1, 최저 101.4, 최고 118.4, SD 4.7) [GEARS-TILT] → 수직 대비 아이언 평균 13.9°, 드라이버 18.0°. GOOD ≈ 평균 ±1.3SD. CAUTION 하한은 아이언 = 투어 최저값(4.5°) 부근, 드라이버 = 투어 최저값(11.4°)보다 4° 여유를 둔 7°(2D 오차 감안, AI 판단). 상한은 투어 최고값 부근. Sportsbox도 임팩트에서 가슴 측면 기울기 30° 이상, 상·하체 Sway Gap 투어 범위 남자 미드 아이언 2.7~6.3 in·드라이버 5.2~8.2 in(상체가 골반보다 뒤) [SBX-GD][SBX-GAP] |
| 신뢰도 | MEDIUM — 임팩트에서 골반·가슴이 열려 있어(회전) 2D 투영에 회전 성분이 섞인다 |
| 2D 한계 | GEARS의 가상 척추와 이 지표(고관절 중점→어깨 중점)는 정의가 비슷하지만 같지 않다. 카메라 기울기 오차가 그대로 더해진다 |
| 피드백 BELOW | 임팩트에서 상체가 타깃 쪽으로 넘어가 있습니다(상체 기울기 부족). 머리를 볼 뒤에 두고 트레일 어깨가 아래로 내려오는 느낌으로 쳐 보세요. |
| 피드백 ABOVE | 임팩트에서 상체가 타깃 반대쪽으로 많이 기울었습니다. 체중을 리드 발로 옮기면서 가슴이 볼 위를 지나가게 해 보세요. |
| 피드백 GOOD | 임팩트 상체 기울기가 일반 범위 안입니다. |
| 출처 | GEARS-TILT, SBX-GD, SBX-GAP |

### 4.8 `FINISH_BALANCE` — 피니시 골반 위치 (체중 **근사**)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | FACE_ON / FINISH |
| 계산 | `(골반중심.x − 트레일발목.x) / (리드발목.x − 트레일발목.x)` (픽셀 x). 0 = 트레일 발목 위, 1 = 리드 발목 위, 1 초과 = 리드 발 바깥. 새 시계열 `PELVIS_STANCE_POSITION` |
| 단위 | `RATIO` |
| 범위 | 공통: GOOD 0.75~1.25 / CAUTION 0.55~1.40 |
| 범위 근거 | 압력판 연구(62명, 드라이버): 압력 중심이 앞발 쪽 몇 %인지 — 공 맞는 순간 Front Foot 스타일 81~82%, Reverse 스타일 53%, 팔로스루 중간 Front Foot 81%·Reverse 41%, 전체 평균 67% [BALL-2006]. TPI 정의: 행잉 백 = 다운스윙 중 타깃 쪽 체중 이동이 전혀 없음 [TPI-CHAR]. **압력 중심이 아니라 골반 위치를 쓰므로 근사이고, 피니시 시점 자료는 찾지 못해 경계는 AI 판단** → 근거 C(NEEDS_WORK 없음) |
| 신뢰도 | MEDIUM — 발목은 정지해 있어 안정적이나, FINISH 이벤트 검출이 이르면(팔로스루 도중) 값이 작게 나온다(부록 A 참고) |
| 2D 한계 | 피니시에서 골반이 열려(타깃을 향함) 고관절 중점이 정면 기준과 약간 다르게 투영된다 |
| 피드백 BELOW | 피니시에서 골반이 트레일 발 쪽에 남아 있습니다(체중이 뒤에 남음). 피니시에서 트레일 발끝만 땅에 대고 리드 발로 3초간 서 있는 연습을 해 보세요. |
| 피드백 ABOVE | 피니시에서 골반이 리드 발 바깥까지 밀렸습니다. 리드 다리 위에서 몸을 세워 균형 있게 마무리해 보세요. |
| 피드백 GOOD | 피니시에서 골반이 리드 발 쪽에 잘 올라가 있습니다. |
| 출처 | BALL-2006, TPI-CHAR |

### 4.9 `LEAD_ARM_TOP` — 탑 리드 팔 각도 (참고값, `INFO`)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | FACE_ON / TOP |
| 계산 | 리드 어깨–팔꿈치–손목 내각(180 = 쭉 폄). 시계열 `LEAD_ARM_ANGLE[TOP]` |
| 단위 | `DEGREE` |
| 범위 | **정의하지 않음**(판정 없음, `range` = null) |
| 범위 근거 | 숙련자일수록 리드 팔꿈치 굽힘이 적다는 정성 자료뿐이고 수치 분포를 찾지 못했다 [GOLFTEC-ARM]. TPI의 치킨 윙(임팩트 통과 중 리드 팔 무너짐)은 임팩트 이후 개념 [TPI-CHAR] |
| 신뢰도 | **LOW** — 탑에서 리드 팔이 가슴을 가로질러 카메라 쪽을 향해 단축 왜곡이 크다. 실측에서 사용자와 기준(프로) 영상 모두 약 128°로 나와(부록 A) 2D 값이 실제 굽힘을 대변하지 못함을 확인 |
| 2D 한계 | 위와 같음. DOWN_THE_LINE에서는 몸통에 가려 측정하지 않는다 |
| 피드백 BELOW (참고) | (참고) 탑에서 리드 팔이 많이 굽어 보입니다. 2D 영상 특성상 실제보다 굽어 보일 수 있으니 거울이나 측면 영상으로 확인해 보세요. |
| 피드백 ABOVE / GOOD | (해당 없음 — 범위 없음. `deviation` = null이면 GOOD 문구 대신 다음을 쓴다) 탑에서 리드 팔 각도는 2D 영상에서 왜곡이 커서 참고로만 보여 줍니다. |
| 출처 | GOLFTEC-ARM, TPI-CHAR |

INFO 지표에 `range`가 없으면 `deviation` = null이고 피드백은 위 "ABOVE / GOOD" 문구다. 2단계 이후 값이 160° 미만일 때만 BELOW 문구를 쓰도록 할지 검토한다(8절).

---

## 5. DOWN_THE_LINE 지표 (`TEMPO_RATIO`, `HEAD_LIFT_TOP`은 4절)

### 5.1 `SPINE_FORWARD_BEND_ADDRESS` — 어드레스 척추 전경각
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | DOWN_THE_LINE / ADDRESS |
| 계산 | 골반 중점→어깨 중점 선이 수직에서 볼 쪽으로 기운 각(볼 쪽 +). 시계열 `SPINE_FORWARD_BEND[ADDRESS]` |
| 단위 | `DEGREE` |
| 범위 | 공통: GOOD 30~45 / CAUTION 25~50 |
| 범위 근거 | 프로 11명, 5번 아이언, 3D 모션캡처: 어드레스 몸통 굴곡 41.5° [KIM-2018]. Sportsbox: 투어 선수 셋업 가슴 숙임(chest bend) 약 30° [SBX-GD]. 두 자료의 정의(몸통 vs 가슴 분절)가 다르고 분포가 없어 두 값을 포함하도록 넓게 잡음(AI 판단). TPI: S-포스처(허리 과신전)·C-포스처(등 굽음)는 자세 문제로 분류 [TPI-CHAR] — 이 지표로는 구분하지 못한다 |
| 신뢰도 | MEDIUM — 정지 자세, 측면에서 시상면을 보므로 투영 왜곡이 작다. 카메라 높이·기울기 오차가 직접 더해짐 |
| 2D 한계 | 등이 굽었는지(C-포스처)는 어깨·골반 두 점만으로 알 수 없다 |
| 피드백 BELOW | 어드레스에서 상체가 많이 서 있습니다. 엉덩이를 뒤로 빼며 고관절에서부터 숙여, 팔이 어깨 아래로 자연스럽게 떨어지게 해 보세요. |
| 피드백 ABOVE | 어드레스에서 상체가 많이 숙여졌습니다. 볼과의 거리를 확인하고 등이 둥글게 말리지 않도록 상체를 조금 세워 보세요. |
| 피드백 GOOD | 어드레스 상체 숙임이 일반 범위 안입니다. |
| 출처 | KIM-2018, SBX-GD, TPI-CHAR |

### 5.2 `TRAIL_KNEE_EXTENSION_TOP` — 백스윙 트레일 무릎 펴짐
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | DOWN_THE_LINE / ADDRESS→TOP |
| 계산 | `TRAIL_KNEE_FLEX[ADDRESS] − TRAIL_KNEE_FLEX[TOP]`. **펴지면 +**, 더 굽혀지면 − |
| 단위 | `DEGREE` |
| 범위 | DRIVER: GOOD −11~+12 / CAUTION −15~+20 · IRON: GOOD −5~+12 / CAUTION −10~+20 |
| 범위 근거 | GEARS 투어(전·현) 선수 61스윙, 어드레스→탑 트레일 무릎 변화: 아이언 평균 +4.8°(사분위 2.6~8.2, 최저 −4.9, 최고 +12.3, SD 4.4), 드라이버 평균 +3.9°(사분위 0.9~8.8, 최저 −10.9, 최고 +11.7, SD 5.8) [GEARS-KNEE] → GOOD = 투어 관찰 최저~최고. 펴짐 상한 CAUTION(+20)은 AI 판단. TPI: 자세 무너짐(Loss of Posture) = 셋업 각도의 큰 변화 [TPI-CHAR] |
| 신뢰도 | MEDIUM — 측면에서 무릎 굽힘(시상면)을 잘 본다. 탑에서 리드 다리와 겹칠 수 있음 |
| 2D 한계 | 허벅지가 골반과 함께 회전하면 2D 무릎 각도가 실제와 달라진다 |
| 피드백 BELOW | 백스윙에서 트레일 무릎이 더 굽혀졌습니다(주저앉는 동작). 어드레스의 무릎 각도를 유지하며 골반을 돌려 보세요. |
| 피드백 ABOVE | 백스윙에서 트레일 무릎이 많이 펴졌습니다(자세가 일어서는 경향). 트레일 무릎의 굽힘을 조금 남긴 채 골반을 돌려 보세요. |
| 피드백 GOOD | 백스윙 동안 트레일 무릎 각도 변화가 투어 선수 범위 안입니다. |
| 출처 | GEARS-KNEE, TPI-CHAR |

### 5.3 `PELVIS_THRUST_IMPACT` — 임팩트 골반 볼 쪽 이동(얼리 익스텐션)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | DOWN_THE_LINE / ADDRESS→IMPACT |
| 계산 | 골반 중심 x의 (IMPACT − ADDRESS) 변위 × 볼 방향 부호 / S, **볼 쪽 +**. 시계열 `PELVIS_THRUST[IMPACT]` |
| 단위 | `TORSO_LENGTH` |
| 범위 | 공통: GOOD −0.05~+0.10 / CAUTION −0.10~+0.20 |
| 범위 근거 | Penn State: 좋은 골퍼의 임팩트 골반 앞뒤 이동 0~2 in 볼 쪽, 탑 1 in 뒤~2 in 앞 [PSU-LIN] → GOOD 상한 2 in(0.10 S). TPI: 얼리 익스텐션 = 백스윙·다운스윙 중 골반이 볼 쪽으로 이동, TPI가 검사한 골퍼 9만여 명 중 67%에서 나타나고 투어 선수 100여 명 중 99%는 없다 [TPI-EE]. 측정 방법이 공개되지 않은 범위라 근거 B, CAUTION 상한(4 in)은 AI 판단 |
| 신뢰도 | MEDIUM — 측면에서 볼 방향 이동은 이미지 평면 성분. 고관절 랜드마크 오차 |
| 2D 한계 | 카메라가 손 라인이 아니라 발끝 라인 등 다른 위치에 있으면 시차로 값이 달라진다. 골반 회전 시 고관절 중점이 깊이 방향으로 겹쳐 흔들릴 수 있음 |
| 피드백 BELOW | 임팩트에서 골반이 볼 반대쪽(뒤)으로 많이 빠졌습니다. 어드레스 때 엉덩이 위치를 기준선으로 두고 그 근처를 유지해 보세요. |
| 피드백 ABOVE | 임팩트에서 골반이 볼 쪽으로 다가갔습니다(얼리 익스텐션). 엉덩이 뒤에 벽이 있다고 생각하고, 다운스윙 동안 엉덩이가 그 벽에 닿아 있게 해 보세요. |
| 피드백 GOOD | 임팩트까지 골반의 앞뒤 위치가 잘 유지되었습니다. |
| 출처 | PSU-LIN, TPI-EE, TPI-CHAR |

### 5.4 `FORWARD_BEND_CHANGE_IMPACT` — 척추각 유지 (참고값, `INFO`)
| 항목 | 내용 |
|---|---|
| 뷰 / 시점 | DOWN_THE_LINE / ADDRESS→IMPACT |
| 계산 | `SPINE_FORWARD_BEND[IMPACT] − SPINE_FORWARD_BEND[ADDRESS]`. − = 일어섬(자세 무너짐), + = 더 숙임 |
| 단위 | `DEGREE` |
| 범위(참고) | 공통: good −6~+6 / caution −12~+12 (판정에 쓰지 않음) |
| 범위 근거 | Sportsbox: 투어 선수의 가슴 숙임이 셋업과 임팩트 모두 약 30°(유지) [SBX-GD]. Penn State: 임팩트 몸통 앞뒤 0~3 in 볼 반대쪽 [PSU-LIN]. 경계는 AI 판단 → 근거 C |
| 신뢰도 | **LOW** — 임팩트에서 가슴이 약 30° 열리고 측면 기울기가 30° 이상 커지는데 [SBX-GD], 열린 몸통에서는 측면 기울기 일부가 측면 카메라에 "더 숙인 것"처럼 투영된다. 즉 **일어서는 동작이 가려질 수 있다.** 얼리 익스텐션 판정은 5.3을 쓴다 |
| 2D 한계 | 위와 같음 |
| 피드백 BELOW (참고) | (참고) 임팩트에서 상체가 어드레스보다 일어선 것으로 보입니다. '골반 볼 쪽 이동' 결과와 함께 확인해 보세요. |
| 피드백 ABOVE (참고) | (참고) 임팩트에서 상체가 어드레스보다 더 숙여진 것으로 보입니다. 2D 측면 영상에서는 몸통 회전 때문에 실제보다 크게 보일 수 있습니다. |
| 피드백 GOOD (참고) | (참고) 임팩트에서 상체 숙임이 어드레스와 비슷하게 유지된 것으로 보입니다. |
| 출처 | SBX-GD, PSU-LIN, TPI-CHAR |

---

## 6. 1차에서 제외하거나 보류한 지표

| 지표 | 이유 |
|---|---|
| 래그·릴리즈 타이밍(캐스팅), 샤프트 플레인 | 클럽 샤프트 검출 필요(004 D3) |
| 탑 리버스 스파인 각(TPI) | 정의는 명확하나 2D 정면 상체 기울기의 투어 수치를 찾지 못함. 2단계 이후 `SPINE_SIDE_BEND[TOP]` 분포를 측정해 추가 검토 |
| 어깨·골반 회전량(`SHOULDER_TURN_EST`, `HIP_TURN_EST`) | 정면 2D 폭 기반 추정은 0~90°에서 포화되고 부호가 없음(`pipeline.md` 6절). 시계열로만 제공 |
| 어드레스 무릎 굽힘 절대값 | 수치 분포를 찾지 못함. 변화량(5.2)만 사용 |
| FACE_ON 무릎 굽힘 | 굽힘이 깊이 방향이라 정면에서 측정 불가 |
| Sway Gap(상·하체 이동 차이) | 근거(Sportsbox 투어 범위)는 있으나 4.7 `SPINE_TILT_IMPACT`와 같은 현상을 본다. 중복 판정을 피하려고 제외, 출처는 4.7에 함께 적음 |
| 손 궤적·스윙 플레인 | 클럽 없이 손만으로는 기준 범위를 정의할 근거가 부족. 시각화용으로만 제공 |

## 7. 촬영 조건 (판정 전제)
- 삼각대 고정, **수평**(카메라 기울기는 기울기 지표에 그대로 더해짐), 전신이 화면 안.
- FACE_ON: 골퍼 정면, 손 높이~가슴 높이. DOWN_THE_LINE: 타깃 라인 뒤, 손 라인 위, 손 높이.
- 30fps 이상. 스윙 1회.

## 8. 열린 문제
1. **측정 노이즈 바닥**: 같은 사람·같은 스윙 반복 촬영 시 지표 변동폭을 재서 CAUTION 띠를 다시 정한다(`pipeline.md` 12절 4).
2. 환산 상수(1.2절): 사용자 키를 선택 입력으로 받으면 cm 판정으로 바꿀 수 있다(백엔드·프론트 요청 사항).
3. 카메라 기울기 보정: 어드레스에서 양 발목 선을 수평 기준으로 삼아 기울기를 빼는 방안 검토.
4. `FINISH` 이벤트가 팔로스루 도중으로 잡히는 경우가 있다(부록 A). `FINISH_BALANCE`는 이벤트 휴리스틱 보강 후 신뢰도를 다시 본다.
5. 여성·시니어·주니어 범위 분리 여부(Sportsbox는 성별 범위가 다름). 1차는 합집합.
6. 범위 근거 B·C 지표는 2단계 이후 실제 사용자 데이터 분포로 보정.

---

## 부록 A. 실측값 판정 예시 (규칙 현실성 점검)

입력: `ai/local-pipeline` 브랜치 로컬 CLI로 처리한 실제 영상 2개(FACE_ON, 아이언, 오른손). 사용자 영상(템포 3.1, 백스윙 1.03초 / 다운스윙 0.33초)과 기존 설계에서 기준으로 쓰던 프로 영상. 값은 결과 0.2.0의 키프레임 값을 이 문서의 정의(부호 포함)로 옮긴 것이고, `HEAD_LIFT_TOP`·`FINISH_BALANCE`는 사용자 `detail.json` 랜드마크로 새로 계산했다(프로 영상은 랜드마크가 없어 계산 불가).

| metricId | 사용자 값 | 판정 | 프로 영상 값 | 판정 | 비고 |
|---|---|---|---|---|---|
| `TEMPO_RATIO` | 3.1 | GOOD | 4.0 | GOOD | |
| `SHOULDER_TILT_ADDRESS` | 5.5° | GOOD | 6.7° | GOOD | |
| `HEAD_SWAY_TOP` | −0.113 S (약 5.7 cm 타깃 반대쪽) | GOOD | +0.029 S | GOOD | |
| `HEAD_LIFT_TOP` | +0.059 S (약 3 cm 위) | GOOD | — | UNAVAILABLE | |
| `PELVIS_SWAY_TOP` | −0.073 S (약 1.5 in 반대쪽) | **CAUTION** | +0.191 S | **NEEDS_WORK** | 프로 값 아래 참고 |
| `PELVIS_SHIFT_IMPACT` | +0.189 S (약 3.8 in) | GOOD | +0.383 S | CAUTION | |
| `SPINE_TILT_IMPACT` | 2.6° | **NEEDS_WORK** | 10.5° | GOOD | 사용자 상위 개선 포인트 1순위 |
| `FINISH_BALANCE` | 0.87 | GOOD | — | UNAVAILABLE | FINISH 이벤트가 임팩트 0.2초 뒤(6.80초)로 이르게 잡힘. 0.4초 뒤(7.13초) 이후는 1.00 |
| `LEAD_ARM_TOP` | 127.6° | INFO | 127.5° | INFO | 둘 다 같은 값 → 2D 단축 왜곡으로 판단, LOW 근거 |

- 사용자: GOOD 6 · CAUTION 1 · NEEDS_WORK 1 · INFO 1, 종합 점수(2.5절) **80**, 상위 개선 포인트 `SPINE_TILT_IMPACT` → `PELVIS_SWAY_TOP`.
- 프로 영상: GOOD 4 · CAUTION 1 · NEEDS_WORK 1 · INFO 1 · UNAVAILABLE 2, 점수 75.

해석:
- 사용자 판정은 기존 프로 비교 결과(임팩트 상체 기울기 −7.9°, 탑 골반 이동 차이가 가장 큼)와 같은 방향을 가리킨다. 규칙이 비교 없이도 같은 개선점을 찾는다.
- 프로 영상의 `PELVIS_SWAY_TOP`(+0.19 S ≈ 탑에서 약 3.8 in 타깃 쪽)은 투어 범위(최대 +1 in)를 크게 벗어난다. 화면 녹화 영상은 **방송 카메라가 움직이고(팬·줌) 원근 왜곡이 있어** 어드레스 기준 변위 지표가 무효일 수 있다(004 배경과 같은 이유). 고정 삼각대 촬영 전제(7절)가 필요하다는 근거로 본다. 이 한 건만으로 범위를 넓히지 않는다.
- `FINISH_BALANCE`는 이벤트 검출 시점에 민감하다(8절 4).

## 부록 B. 출처 목록

| id | 출처 | 종류 | 이 문서에서 쓴 내용 |
|---|---|---|---|
| SBX-TEMPO | MyGolfSpy, “‘The Ideal Tempo Is 3 to 1’: Myth or Fact? Here’s What Tour Players Do” (2026-12, Sportsbox AI 3D Tour Database 인용) — https://mygolfspy.com/news-opinion/the-ideal-tempo-is-3-to-1-myth-or-fact-heres-what-tour-players-do/ | 분석 업체 투어 DB | 템포 평균·투어 범위, 백스윙 약 1초·다운스윙 약 0.25초 |
| SBX-SWAY | MyGolfSpy, “‘Don’t Sway Off the Ball.’ Myth Or Fact? Here’s What Tour Players Do” (Sportsbox AI) — https://mygolfspy.com/news-opinion/dont-sway-off-the-ball-myth-or-fact-heres-what-tour-players-do/ | 분석 업체 투어 DB | 탑·임팩트 골반 좌우 이동 평균·투어 범위 |
| SBX-GAP | MyGolfSpy, “‘Your Driver And Iron Swings Are The Same’: Myth Or Fact?” (Sportsbox AI) — https://mygolfspy.com/news-opinion/your-driver-and-iron-swings-are-the-same-myth-or-fact-heres-what-tour-players-do/ | 분석 업체 투어 DB | 임팩트 Sway Gap 투어 범위(클럽·성별) |
| SBX-GD | Golf Digest, “Useful golf swing facts (Sportsbox AI graph)” — https://www.golfdigest.com/story/useful-golf-swingfacts-sportsbox-ai-graph | 교습 매체(분석 업체 자료) | 가슴 숙임 셋업·임팩트 약 30°, 가슴 측면 기울기 셋업 약 15°→임팩트 30° 이상, 골반 임팩트 약 5 in |
| GEARS-TILT | TheSandTrap, “GEARS Pro Data: Axis Tilt vs. Pelvis Sway/Shift” — https://thesandtrap.com/forums/topic/111900-gears-pro-data-axis-tilt-vs-pelvis-sway-shift/ | 3D 모션캡처 업체 데이터(포럼 게시, 투어 선수 61스윙) | 임팩트 축 기울기·골반 이동 분포 |
| GEARS-KNEE | TheSandTrap, “GEARS Pro Data: Lead and Trail Knee Extension A1 to A4” — https://thesandtrap.com/forums/topic/111901-gears-pro-data-lead-and-trail-knee-extension-a1-to-a4/ | 같음 | 어드레스→탑 트레일 무릎 변화 분포 |
| PSU-LIN | Penn State, Biomechanics of Golf — “Linear Motions” — https://golf.psu.edu/biomechanics-of-golf/biomechanical-assessment-of-3d-data/linear-motions | 대학 교육 자료(측정 방법 미기재) | 탑·임팩트 골반·몸통 좌우/앞뒤/상하 이동 범위 |
| TPI-CHAR | Titleist Performance Institute, “Swing Characteristics” — https://www.mytpi.com/improve-my-game/swing-characteristics (개별: sway, slide, hanging-back, reverse-spine-angle, early-extension, loss-of-posture, chicken-winging) | 교습 기관(정성 정의) | 스웨이·슬라이드·행잉 백·리버스 스파인·얼리 익스텐션·자세 무너짐 정의 |
| TPI-EE | TPI, “Early Extension Swing Characteristic” — https://www.mytpi.com/articles/swing/early-extension-swing-characteristic | 교습 기관 | 얼리 익스텐션 정의, 아마추어 67%·투어 1% |
| GOLFTEC-TILT | GOLFTEC, “Golf Swing Fix: When, How & Why to Use Pre-Tilt (Data-Driven Breakdown)” — https://golftec.com/video/golf-swing-fix-when-how-why-to-use-pre-tilt-data-driven-breakdown | 교습 업체 모션 데이터(영상) | 투어 셋업 어깨 기울기 약 8° |
| GOLFTEC-ARM | GOLFTEC, “Keep Your Lead Arm Straight Throughout Your Swing” — https://golftec.com/blog-posts/keep-your-lead-arm-straight-throughout-your-swing | 교습 업체(정성) | 숙련자일수록 리드 팔꿈치 굽힘 적음 |
| TITLEIST-AXIS | Titleist, “Control Flight with Axis Tilt” — https://www.titleist.com/instruction/control-flight-with-axis-tilt | 교습(정성) | 축 기울기(트레일 쪽)가 클수록 탄도가 높아짐 — 드라이버 범위 조정의 보조 근거(수치 근거로 쓰지 않음) |
| BYRNE-2008 | Byrne, D. & Kenny, I. (2008). Comparison of Swing Patterns for High and Low Handicap Golfers. ISBS Conference Proceedings, Seoul — https://ojs.ub.uni-konstanz.de/cpa/article/view/1991/1859 | 학회 논문(소표본) | 탑 머리 좌우·상하 이동, 핸디캡 그룹별 |
| KIM-2018 | Kim, S.E. et al. (2018). Biomechanical Effects of Ball Position on Address Position Variables of Elite Golfers. J Sports Sci Med 17(4):589–598 — https://jssm.org/jssm-17-589.xml-Fulltext | 학술지 논문 | 프로 어드레스 몸통 굴곡 41.5°(5번 아이언) |
| BALL-2006 | Ball, K. (2006). Weight Transfer Styles in the Golf Swing: Individual and Group Analysis. PhD thesis, Victoria University — https://vu-9.eprints-hosting.org/1432/1/Ball.pdf (관련 학회 발표: Ball, Best et al. 2002, ISBS — https://ojs.ub.uni-konstanz.de/cpa/article/view/663) | 박사 논문(압력판) | Front Foot / Reverse 스타일 압력 중심 %, 두 스타일 모두 기술 오류 아님 |
| GROBER-2006 | Grober, R.D. “Towards a Biomechanical Understanding of Tempo in the Golf Swing” — https://arxiv.org/abs/physics/0611291 | 프리프린트(모델) | 템포가 샷 길이에 비교적 둔감하다는 배경 설명 |

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1.0 | 2026-12-24 | 신규(결정 004). 지표 13개(FACE_ON 판정 8·참고 1, DOWN_THE_LINE 판정 5·참고 1, 공통 2 포함), 판정·근거 강도·종합 점수 규칙, 피드백 문구, 실측 판정 예시, 출처 16건 |
| 0.1.1 | 2026-12-24 | **정합성 조정**(오케스트레이터). 판정 규칙·범위·문구 변경 없음. 기계용 카탈로그 `swing-metrics.catalog.json`(+ 스키마 `swing-metrics.catalog.schema.json`)을 이 문서에서 생성하고 "기계용 원본은 JSON" 관계를 머리말에 명시(백엔드 요청 004-A1). `rulesVersion` 비교 기준을 major.minor로 명시(2.5) |
