# JobWatch 인수인계 — 2027-01-02 KST

> 상태: **외부 에이전트의 반복 운영 및 고도화 작업 중지**. 현재 코드·데이터·이력은 보존한다. 본 문서는 중지 시점의 읽기 전용 스냅샷이며, 작업 재개를 승인하는 지시가 아니다.

## 1. 목적과 중지 범위

JobWatch는 공개 채용 페이지에서 채용공고를 발견하고, 공식 상세 정보와 채용 상태를 검증하며, 관측 이력을 Git에 누적하는 Python 기반 채용 정보 수집기다. GitHub-hosted Actions의 수집 계층과 외부 에이전트의 운영 점검·추가 공개 검색·브리핑·고도화 계층은 별개다.

- 외부 에이전트의 매시간 반복 실행을 2027-01-02에 일시 중지했다. 새 개선 PR, 임의 재실행, 브리핑 및 추가 수집 작업을 지시하지 않는다.
- **GitHub Actions의 기존 자체 수집 스케줄은 변경하지 않았다.** 저장소 차원의 cron은 별도로 실행될 수 있다. 전체 수집을 정지하려면 운영자 승인 아래 별도로 중지 범위를 결정해야 한다.
- 기존 소스, 스케줄, 권한, 보고서 스키마, 수집·검증 데이터 및 이력을 삭제하거나 변경하지 않는다.
- 개인 채용 매칭 조건, 비공개 프로필, 알림 이력 및 접근 자격 정보는 이 공개 저장소에 기록하지 않는다.

## 2. 인수 기준점과 확인 범위

| 항목 | 기준 |
|---|---|
| 데이터 및 문서 관측 기준 main | [`b247bd579cced336092edefecc5e162b079e8882`](https://github.com/jongjoo/jobwatch/commit/b247bd579cced336092edefecc5e162b079e8882) |
| 최신 morning 슬롯 | 2027-01-02, 10:13:53 시작 / 10:20:40 생성 KST, [Actions 53227932131](https://github.com/jongjoo/jobwatch/actions/runs/53227932131), partial |
| 직전 evening 슬롯 | 2027-01-01, 15:54:34 시작 / 16:01:12 생성 KST, [Actions 53103384468](https://github.com/jongjoo/jobwatch/actions/runs/53103384468), partial |
| 고도화 추적 | [Issue #10](https://github.com/jongjoo/jobwatch/issues/10) (중지 기준 열린 상태), [ROADMAP.md](ROADMAP.md) |
| PR 현황 | 기준점 확인 시 이전 PR 11개(1–9, 11–12) 병합 확인, 열린 개선 PR 없음 |

위 두 Actions의 실제 collect job에서 슬롯 확인, pytest, 직전 슬롯 재확인, Collect and persist, Build compact operations health, Save evidence and history 단계가 성공한 것을 확인했다. 실패 시 표시 단계가 skipped인 것은 정상 수집 단계가 수행된 경우다. 단순한 workflow 성공만으로 완전한 수집, 제시간 전달, 정확한 공고 추천이 입증되는 것은 아니다.

고정 커밋에서 `data/health.json`의 세 보고서 blob SHA 및 기본 식별자도 부분 조회로 대조했다.

| 파일 | Git blob SHA |
|---|---|
| `data/report_morning.json` | `2c8dfdd2048d5bef839b38b1a4983bfa6ab041c0` |
| `data/report_evening.json` | `9ea81a952df8d69373c49d2619e057ef6517df1d` |
| `data/report_index.json` | `2c8dfdd2048d5bef839b38b1a4983bfa6ab041c0` |

morning과 index는 동일 blob이며 세 참조 모두 health와 일치한다. 이번 인수인계에서 전체 후보 배열 재계산, 신규 코드 테스트 실행, 새 수집 실행 또는 외부 브리핑을 수행하지 않았다. 위 수치는 기준점 health의 관측값이며 전체 모집공고의 독립적인 전수검증 결과가 아니다.

## 3. 구조와 진입점

| 영역 | 주요 파일 / 역할 |
|---|---|
| 운영 진입점 | [AGENTS.md](../AGENTS.md): KST 회차 분기, 읽기 최소화, 검증 및 운영 알림 규칙 |
| 브리핑 | [BRIEFING.md](BRIEFING.md): 독립 공개 검색, 공식 상세 검증, 중복 제거, 저장 규약. 브리핑 회차에만 읽는다. |
| 수집 | `collector.py`, `requirements.txt`: 등록 수집처의 목록·상세 관측 및 JSON 저장 |
| 수집처 | `sources.json`, `discovery_sources.json`: 공식 소스·보완 탐색 레지스트리 |
| 운영 진단 | `health_index.py`, `data/health.json`: 원본 보고서의 allowlist 기반 요약·식별·blob 참조 |
| 시간 진단 | `slot_timing.py`: nominal trigger / Actions 생성 / runner / 수집 / 저장 증거를 구분하는 읽기 전용 도구 |
| 고도화 | [ROADMAP.md](ROADMAP.md): 단계와 acceptance gate, 현재 기준점의 이슈는 위 추적 링크 참조 |

### 저장 데이터 역할

- `data/state.json`: 수집처별 식별자를 키로 하는 누적 레코드. 최초 발견 시간은 공식 공고 게시일과 다르다.
- `data/latest.json`, `data/latest.md`: 최신 실행 결과, 수집처 감사.
- `data/report_morning.json`, `data/report_evening.json`, `data/report_index.json`: 슬롯별 스냅샷과 최신 인덱스.
- `data/history/YYYY-MM-DD/*.json`: 실행 시점별 이력.
- `data/recent_events.json`: 발견·변경 이벤트 확인용.
- `data/web_discoveries.json`: 독립 검색에서 확인한 공식 공개 URL/메타데이터. 기존 jobs 구조, 최초 발견 시간, 증거 URL을 유지하고 SHA 기반 병합한다.
- `data/health.json`: 운영 시 원본 전체 대신 우선 읽는 요약. 불일치·누락·오류 시 원본을 읽는다.

### 기존 운용 시간 (KST; 재개 허가가 아님)

수집: 05:17 / 15:17 primary, 06:43 / 16:43 backup, 07:13 / 09:13 / 17:13 / 19:13 복구 트리거. GitHub cron은 정확한 시간 실행을 보장하지 않으며 같은 날 유효 슬롯 확인 시 중복 수집을 건너뛴다.

중지된 외부 에이전트는 08:00 / 18:00 정규 브리핑, 11:00 / 21:00 새로 완료된 미보고 슬롯 조건부 보완, 나머지 시각 운영 점검으로 구분되었다. 예약 시각과 실제 시작 시각은 구분한다. 알림 이력은 공개 저장소에 남기지 않는다.

## 4. 완료한 작업 이력

아래는 PR 병합 사실과 변경 목적이다. 개별 변경의 운영상 성능이 모두 목표를 달성했다는 뜻은 아니다.

| PR | 변경 내용 | 상태 |
|---|---|---|
| [#1](https://github.com/jongjoo/jobwatch/pull/1) | 누락 슬롯 복구 트리거, 신규 상세 우선 검증, 목록 관측·이벤트 구분 | 병합 |
| [#2](https://github.com/jongjoo/jobwatch/pull/2) | 삼성·신한 목록 증거 보존, 상세 네비게이션 오류/공유 링크 구분 | 병합 |
| [#3](https://github.com/jongjoo/jobwatch/pull/3) | 늦게 실행된 예약 트리거의 누락 슬롯 복구, 슬롯 격리 | 병합 |
| [#4](https://github.com/jongjoo/jobwatch/pull/4) | 핵심 백엔드 상세 대기열 보호, eligible/planned/attempted 구분 | 병합 |
| [#5](https://github.com/jongjoo/jobwatch/pull/5) | 배포 복구, 수집 직전 슬롯 재확인 | 병합 |
| [#6](https://github.com/jongjoo/jobwatch/pull/6) | Toss 엔지니어링 등 공식 경로, 넥스트증권 소스, 직무 분류 보완 | 병합 |
| [#7](https://github.com/jongjoo/jobwatch/pull/7) | 명시적 접근 제한 발생 origin의 동일 실행 후속 요청 중지 | 병합 |
| [#8](https://github.com/jongjoo/jobwatch/pull/8) | 마감일 회귀 테스트 시간 고정, 날짜가 바뀌어도 테스트 안정화 | 병합 |
| [#9](https://github.com/jongjoo/jobwatch/pull/9) | 운영 계약과 브리핑 계약 분리, 문서 참조 검증 | 병합 |
| [#11](https://github.com/jongjoo/jobwatch/pull/11) | P0-A 경량 health projection 및 단계별 로드맵 | 병합·실운영 증거 확인 |
| [#12](https://github.com/jongjoo/jobwatch/pull/12) | P0-B 실제 실행 시간·저장 증거 분리, 읽기 전용 timing audit | 병합·측정 기능 실운영 증거 확인 |

**P0-A:** [CI 50041085998](https://github.com/jongjoo/jobwatch/actions/runs/50041085998), 배포 50041335974, [자연 실행 50412512507](https://github.com/jongjoo/jobwatch/actions/runs/50412512507). 당시 고정 커밋 d9a18fd에서 health 재구축 일치, 세 원본 blob 검증 및 17,636 vs 1,283,679 UTF-8 bytes(약 98.63% 감소, 중복 인덱스 포함)가 확인되었다.

**P0-B:** [CI 50468913760](https://github.com/jongjoo/jobwatch/actions/runs/50468913760) 137개 테스트 통과, 병합 bba977f, [배포 50469008817](https://github.com/jongjoo/jobwatch/actions/runs/50469008817)에서 137개 테스트 재통과 및 실제 늦은 복구 스냅샷과 타이밍 진단 일치. 2026-12-12~18의 14개 예상 슬롯 중 4개만 마감 시간 내 생성 및 push 확인(28.6%), 10개 지연, 모두 partial. 60개 녹색 예약 실행 중 47개가 수집·저장 단계를 건너뛰었다. `slot_timing.py`는 관측된 실행 ID와 타임스탬프만 사용한다. 이는 **측정·지속성 계약 검증 완료**이지, 정시 수집 목표 달성을 뜻하지 않는다.

## 5. 중지 시점 운영 품질

기준: 고정 main의 health, 두 슬롯 모두 partial.

| 지표 | 01-01 evening | 01-02 morning | 운영 목표 |
|---|---:|---:|---:|
| 목록 링크 확보 수 / 등록처 | 18/25 (72%) | 17/25 (68%) | ≥95% |
| 우선 상세 eligible / planned / attempted / matched | 64 / 49 / 44 / 12 | 64 / 49 / 44 / 12 | 시도율 ≥95%, 일치/eligible ≥90% |
| 우선 상세 실제 시도율 | 68.75% | 68.75% | ≥95% |
| 우선 상세 일치 / eligible | 18.75% | 18.75% | ≥90% |
| 최초 상세 attempted / eligible | 1/58 (1.72%) | 0/57 (0%) | 대기열 개선 필요 |
| 전체 상세 attempted / matched | 87 / 33 | 86 / 32 | 분모 별도 관리 |
| 기존 레코드 재검증 | 87 | 86 | 신규·기존 간 균형 필요 |
| 누적 공고 레코드 | 1,499 | 1,500 | 활성·적합 공고 건수와 다름 |
| 전체 recall | unknown | unknown | 독립 표본 확보 필요 |

당일 오전 보고서는 08:00 정규 브리핑 시각 이후 10:20:40에 생성되었다. 오전 수집처 health: observed_partial 14, no_links 7, degraded 2, restricted 2. 삼성 Careers, 신한DS, KB국민은행, 현대캐피탈, 카카오모빌리티, KB금융그룹, 신한투자증권은 no_links; KOFIA 및 현대오토에버는 degraded; 신한은행 및 쿠팡·쿠팡페이는 restricted로 관측되었다. no_links 또는 restricted는 공고가 없다는 증거가 아니다. 제한된 origin은 우회하거나 반복 요청하지 않는다.

지금 가장 명확한 미해결 문제는 신규 상세 검증의 기아(starvation)다. 기존 공고 재검증 86건을 수행했으나 최초 상세 검증은 57 eligible 중 0건이다. 원인별 재현(제한, per-origin cap, 시간 예산, 큐 우선순위)을 구분하기 전에는 단일 원인으로 단정하지 않는다.

## 6. 남은 단계 및 재개 우선순위

7단계 중 2단계의 검증 절차가 완료됐다(2/7, 약 28.6%; 완성률이나 수집률과 동일하지 않음). ROADMAP의 P0-B 행은 여전히 In progress로 남아 있지만, 추적 이슈의 최신 검증 증거에는 측정 gate 완료로 기록되어 있다. 이 문서는 증거와 불일치를 보존하며, 재개 시 한 번만 상태를 대조·정정한다.

| 단계 | 현재 상태 | 다음 acceptance gate |
|---|---|---|
| P0-A | verified | 회귀 증거 없는 한 재구현하지 않음 |
| P0-B | 측정 gate verified; 정시 목표 미달 | 자연 실행 지연 관측, 별도 트리거는 승인 필요 |
| P1-A | 미완료 (최우선) | 동일 입력 offline replay, 최초·기존 검증 공정성, TTL/aging, 제한·cap·time 원인별 집계와 실운영 비교 |
| P1-B | 미완료 | 삼성/금융권 우선, GreetingHR·Toss·NAVER/Kakao 등 site adapter 한 구간씩 독립 표본/회귀 검증 |
| P1-C | 미완료 | 직무·고용형태·경력·공고 identity 및 dedup 정확도, 잘못된 병합/분류 음성 테스트 |
| P2-A | 미완료 | 검증된 공식 소스 확장과 독립 reference set 기반 precision/recall |
| P2-B | 미완료 | 저장소 성장·읽기 비용 측정 후 필요한 경우만 데이터 이전 검토 |

### P1-A 작업 재개 절차 (승인 후에만)

1. 최신 main SHA를 고정하고 health + 세 원본 blob, 최근 Actions 실제 collect/save 단계 및 열린 PR을 우선 확인한다.
2. 기준 morning의 이전 상태와 후보/계획을 같은 입력으로 고정해 네트워크 없는 결정론적 테스트를 만든다. 정확한 재생 입력이 누락됐다면 재현 범위와 제약부터 기록한다.
3. 최초 상세와 기존 재검증을 독립 lane으로 구분하고 restricted, cap, elapsed budget, planned-but-not-attempted 사유를 실제 attempted와 분리한다. 기존 접근 제한 중지 및 예산은 그대로 유지한다.
4. 동일 cohort에서 변경 전후 first-time/core attempted 및 matched 비율과 제한 요청 수, 실행시간을 비교한다. cap·timeout 확대 없이 작은 개선 한 가지를 새 PR로 제출한다.
5. 정확한 최신 head CI 통과, 충돌 여부를 확인한 뒤 병합하고, 자연 수집에서 배포된 결과를 검증한다. PR 병합과 운영 검증을 별도 상태로 관리한다.

## 7. 반복 실행 설계 부채 및 인수 시 원칙

- 반복 예약에 구체적인 작업 이슈 번호나 오래된 커밋·진행 상황을 누적하면 상태가 고정되어 같은 확인만 반복된다. 실제로 외부 예약과 AGENTS.md에 Issue #10이 직접 지정되어 있으며 ROADMAP과 이슈의 P0-B 상태가 일치하지 않는다.
- 권장 방향: 반복 예약은 저장소의 최신 main/AGENTS.md를 읽고 해당 회차를 실행하는 짧은 진입점으로 한정. 개인 매칭 조건만 비공개 위치에 유지한다.
- AGENTS.md에는 변하지 않는 운영 규칙만, ROADMAP에는 단계와 완료 기준/활성 작업을 찾는 규칙만, Issues에는 개별 작업/증거와 PR 링크만 둔다. 진행 상태의 단일 기준을 정하고 나머지는 참조하도록 구성한다. 특정 issue 번호를 영구 실행 계약으로 사용하지 않는다.
- 운영 점검과 고도화 작업은 책임을 분리할 필요가 있다. 고도화는 재현 가능한 결함 또는 명시된 acceptance gate가 있을 때만 진행하며, 실행된 테스트·PR·운영 증거가 없으면 진전으로 보고하지 않는다.
- 위 설계 개선은 아직 구현되지 않았다. 중지 요청에 따라 예약 프롬프트, AGENTS, ROADMAP, 수집 코드, 기존 이슈는 변경하지 않았다.

## 8. 로컬 검증 및 유지보수 안내

환경 초기화: `pip install -r requirements.txt` 및 `python -m playwright install chromium` (필요한 로컬 테스트 환경에서만). 읽기 전용 시간 분석은 README/ROADMAP의 `python slot_timing.py YYYY-MM-DD morning data/report_morning.json` 예와 관측된 옵션을 사용한다. 시각을 추측하지 않는다.

`python -m pytest -q`는 구현 검증에 활용한다. `python collector.py`는 공개 네트워크 요청과 데이터 갱신을 유발할 수 있으므로 이 인수인계 중에는 실행하지 않으며, 재개 승인 후 별도 작업 공간에서 동작을 확인한다.

직접 main 수정 대신 별도 브랜치·PR을 사용한다. CI 성공 이전 병합 금지, 승인 없는 일정·권한·데이터 삭제·외부 비용 변경 금지. 이미 실행 중인 수집이나 CI를 중복으로 트리거하지 않는다. 접근 제한을 우회하지 않는다.

## 9. 문서와 근거 링크

- [README](../README.md) · [AGENTS](../AGENTS.md) · [BRIEFING](BRIEFING.md) · [ROADMAP](ROADMAP.md)
- [기준점 commit](https://github.com/jongjoo/jobwatch/commit/b247bd579cced336092edefecc5e162b079e8882) · [기준점 health.json](https://github.com/jongjoo/jobwatch/blob/b247bd579cced336092edefecc5e162b079e8882/data/health.json)
- [공개 작업 이력](https://github.com/jongjoo/jobwatch/pulls?q=is%3Apr+is%3Aclosed) · [고도화 당시 추적 이슈](https://github.com/jongjoo/jobwatch/issues/10) · [Actions](https://github.com/jongjoo/jobwatch/actions)

**인수 완료 기준:** 문서와 기준점의 보존. 자동화 재개, 새로운 구현, 정시 수집 목표 달성이나 전체 공고 recall을 의미하지 않는다.
