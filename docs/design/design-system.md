# Telescope 프런트엔드 디자인 시스템

`services/frontend/` 화면 전반의 시각 언어, 3단계 CSS 토큰 체계(Primitive → Semantic → Component), 파운데이션, 공통 UI 요소 규격, 캔버스 카드 6종 규칙을 정의한다([이슈 #525](https://github.com/vamos-team/telescope/issues/525)).

- **브랜드 연결**: 서비스명·캐릭터 규칙은 [`docs/brand/bi.md`](../brand/bi.md)를 따른다. `bi.md` 원칙에 따라 스텔라 캐릭터 색(`#FFE58F` 크림 노랑 등)은 서비스 UI 색에 섞지 않는다.
- **구현 진입점**: [`services/frontend/src/style.css`](../../services/frontend/src/style.css)가 3단계 토큰·공통 프리미티브·도메인별 스타일시트를 순서대로 `@import`한다.

---

## 1. 스타일 아키텍처

```text
services/frontend/src/
├── style.css                     # 단일 진입점 (@import 집계, vite build / --mode html 공용)
└── styles/
    ├── tokens/
    │   ├── primitive.css         # 1단계: 원시 팔레트·스케일 (--p-*)
    │   ├── semantic.css          # 2단계: 용도별 시맨틱 토큰 (Light 기본 + Dark 통합 블록 + 하위 호환 alias)
    │   └── component.css         # 3단계: 컴포넌트 전용 토큰 (--btn-*, --input-*, --modal-*, --card-*, --table-*)
    ├── base.css                  # Reset, body, focus-visible, tabular-nums, scrollbar, reduced-motion
    ├── primitives.css            # 공통 UI 요소 (.btn, .seg, .tabs, .co-tag, .modal/.share, .per-*, .nbanner, .skel, [data-tip])
    └── domains/
        ├── layout.css            # 상단 바(.bar), 왼쪽 패널(.lp/.who), 플로팅 토글(.float/.pclose/.sresize)
        ├── auth.css              # S00 로그인·회원가입 (.auth*, .su-*)
        ├── home.css              # C00 홈 · C01 회원관리 · C02 튜토리얼
        ├── canvas.css            # C10 캔버스 · Vue Flow · 카드 6종 · 연결선 · 플로팅 툴 · 협업자 따라가기
        ├── source.css            # C11 자료검색 · C12 원본 표 · C16 데이터 입력 · DocOverlay
        ├── dashboard.css         # 대시보드 패널 · SvgChart · KPI · 히트맵 · DashPreviewDialog
        └── analysis.css          # C20~C25 분석 화면 · 프로세스 바 · 보고서 · 내보내기 · 스켈레톤
```

### 토큰 사용 원칙
1. **컴포넌트·도메인 CSS에서 원시 Hex나 `--p-*`를 직접 쓰지 않는다.** 항상 Semantic 또는 Component 토큰을 참조한다.
2. **테마 대응은 `semantic.css` 한 곳에서만 관리한다.** `@media (prefers-color-scheme: dark)` + `:root:not([data-theme="light"])` 단일 블록으로 라이트/다크 일관성을 유지한다.
3. **하위 호환 alias 유지**: `local/dashboard.ts`, `local/chartSpec.ts`, `SvgChart.vue` 및 단위 테스트가 참조하는 `--s1`~`--s4`, `--r-sm`~`--r-lg`, `--c-*` 등은 `semantic.css`에서 시맨틱 토큰의 alias로 유지한다.

---

## 2. 파운데이션 (Foundations)

### 2.1 컬러 (Color)

기본 UI 톤은 **TDS 계열 뉴트럴 서피스 + SKT 보라(`#3617CE`) 포인트**다.

| 카테고리 | 시맨틱 토큰 | Light | Dark | 용도 |
|---|---|---|---|---|
| **Surface** | `--surface-page` (`--bg`) | `#FFFFFF` | `#141418` | 헤더, 사이드바, 분석 배경 |
| | `--surface-canvas` (`--bg-grey`) | `#F2F4F6` | `#1B1B21` | 캔버스 바탕, 세그먼트 트랙, 보조 칩 |
| | `--surface-elevated` (`--surface`) | `#FFFFFF` | `#1E1E25` | 카드, 모달, 팝오버, 입력창 |
| | `--surface-subtle` (`--side`) | `#F9FAFB` | `#18181D` | 테이블 헤더, 홈 좌측 메뉴, 목차 패널 |
| | `--surface-scrim` (`--dim`) | `rgba(0,0,0,.50)` | `rgba(0,0,0,.62)` | 모달 백드롭 |
| **Border** | `--border-default` (`--line`) | `#E5E8EB` | `#2C2C35` | 기본 구분선·카드 테두리 |
| | `--border-strong` (`--line-2`) | `#D1D6DB` | `#3A3A45` | 강조 테두리·선택 상태 |
| **Text** | `--text-strong` (`--t-strong`) | `#191F28` | `#F2F2F6` | 제목, 핵심 수치 |
| | `--text-primary` (`--t`) | `#333D4B` | `#DADAE2` | 본문 기본 |
| | `--text-secondary` (`--t-sub`) | `#4E5968` | `#B4B4C0` | 보조 본문, 라벨 |
| | `--text-caption` (`--t-cap`) | `#6B7684` | `#9696A4` | 캡션, 메타, 표 헤더 |
| | `--text-placeholder` (`--t-ph`) | `#8B95A1` | `#76768A` | 플레이스홀더, 비활성 글자 |
| **Brand** | `--brand-primary` (`--primary`) | `#3617CE` | `#6A55F2` | 주 버튼, 활성 단계 |
| | `--brand-primary-hover` (`--primary-press`) | `#2A10A8` | `#5A44E6` | 주 버튼 호버 |
| | `--brand-primary-text` (`--primary-text`) | `#3617CE` | `#A99BFF` | 링크, 강조 텍스트 |
| | `--brand-primary-weak` (`--primary-weak`) | `rgba(54,23,206,.09)` | `rgba(140,123,255,.16)` | 선택 배경, 인용 셀 |
| | `--brand-logo` (`--logo`) | `#7B68E8` | `#9C8CF5` | 상단 로고 마크 |
| **Status** | `--status-danger` (`--red`) | `#D22030` | `#FF8A8F` | 오류, 근거 부족, 삭제/강퇴 |
| | `--status-warning` (`--warn`) | `#B45309` | `#F2B84B` | 경고, 재확인 필요, 결측 안내 |
| | `--status-highlight` (`--yel`) | `#8A5A00` | `#F5C451` | 셀 수정, 원문 하이라이트 |
| | `--status-success` (`--green`) | `#027A4A` | `#4FD39A` | 충분 판정, 대응 확정, 가입 완료 |
| **Company & Chart** | `--chart-1` (`--s1`) | `#6250D6` | `#9085E9` | SKT / 시리즈 1 |
| | `--chart-2` (`--s2`) | `#EB6834` | `#D95926` | KT / 시리즈 2 |
| | `--chart-3` (`--s3`) | `#1BAF7A` | `#199E70` | 시리즈 3 |
| | `--chart-4` (`--s4`) | `#EDA100` | `#C98500` | SKB / 시리즈 4 |
| | `--company-lgu` (`--co-lgu`) | `#CC1B74` | `#F065A8` | LGU+ 회사 태그 |

- **S00 우주 히어로(`--brand-hero-*`)**: 로그인/회원가입 좌측 표지는 라이트/다크 테마와 무관하게 어두운 밤하늘 그라데이션(`#07061A → #0E0B2E → #050414`)을 유지한다.

#### 캔버스 카드 6종 성격색 (`canvas-cards.md` 연동)

| 카드 성격 (`data-src` / `data-kind`) | 토큰 | Light | Dark | 화면 적용 |
|---|---|---|---|---|
| 공시 표 · 공시 원문 (`dart`) | `--card-accent-dart` (`--c-dart`) | `#8B95A1` | `#8B8B9A` | 상단 3px 회색 선 |
| IR · 잠정실적 · AR (`ir`/`prelim`/`ar`) | `--card-accent-ir` (`--c-ir`) | `#03A66A` | `#4FD39A` | 상단 3px 초록 선 |
| 뉴스 (`news`) | `--card-accent-news` (`--c-news`) | `#E8710A` | `#FF9A4D` | 상단 3px 주황 선 |
| 사내 자료 (`internal`) | `--card-accent-internal` (`--c-int`) | `#191F28` | `#EDEDF2` | 상단 3px 검정(다크 밝은 회색) 선 + 반전 배지 |
| 파생 비교 · 대시보드 (`viz`) | `--brand-primary` / `--card-accent-viz` | `#3617CE` / `#3182F6` | `#6A55F2` / `#6AA6FF` | 비교표는 상단 3px 보라 선+보라 태그, 대시보드는 중립 서피스 |
| 메모 (`memo`) | `--card-accent-memo` (`--c-memo`) | `#D99A00` | `#F5C451` | 연노랑 틴트 서피스 + 노란 테두리; 플로팅 메모 추가 버튼은 흰 아이콘 대비용 `--card-accent-memo-solid`(`#B88200`, 흰색 대비 3.37:1) 고정 |

### 2.2 타이포그래피 (Typography)

- **폰트 패밀리**: `--font-sans` (`Noto Sans KR`, `Apple SD Gothic Neo`, `Malgun Gothic`, `system-ui`, `sans-serif`), `--font-mono` (`ui-monospace`, `SFMono-Regular`, `Menlo`, `monospace`).
- **9단계 타입 스케일**:

| 토큰 | 크기 | 주요 용도 |
|---|---|---|
| `--text-2xs` | `11px` | 미니 배지, 차트 축/보조 라벨, 인덱스(`toc-idx`), 버전(`ver`) |
| `--text-xs` | `12px` | 캡션, 표 헤더, 메타, 스몰 버튼, 툴팁 |
| `--text-sm` | `13px` | 기본 UI(사이드바 목록, 표 셀, 입력, 소형 버튼, 보고서 인용) |
| `--text-base` | `14px` | 본문 기본, 카드 헤더 제목, 모달 본문, 기본 버튼 |
| `--text-md` | `15px` | 보고서 문단, 섹션 부제, 캔버스 제목, 강조 본문 |
| `--text-lg` | `17px` | 헤더 로고/타이틀, 모달 제목, 질문 제목 |
| `--text-xl` | `20px` | 페이지 제목(C00/C01), 보고서 H2, KPI 주요 수치 |
| `--text-2xl` | `24px` | 빈 상태 제목, 로그인/회원가입 폼 제목 |
| `--text-display` | `28px` | 분석 리포트 H1 |

- **숫자 정렬 규칙**: 모든 재무 표(`table`), KPI(`.dkpi .v`), 차트 SVG(`svg.dchart text`), 기간·증감률, 버전·목차 인덱스 배지는 `font-variant-numeric: tabular-nums`를 필수 적용한다.

### 2.3 스페이싱 · 반경 · 그림자 · z-index · 모션

- **스페이싱(4px 기반)**: `--space-1`(4px), `--space-1-5`(6px), `--space-2`(8px), `--space-2-5`(10px), `--space-3`(12px), `--space-4`(16px), `--space-5`(20px), `--space-6`(24px), `--space-8`(32px). 각각 같은 이름의 `--p-space-*`를 가리키는 시맨틱 토큰이다.
- **굵기 · 행간**: `--weight-regular`(400) · `--weight-medium`(500) · `--weight-semibold`(600) · `--weight-bold`(700), `--leading-tight`(1.3) · `--leading-snug`(1.45) · `--leading-normal`(1.55) · `--leading-relaxed`(1.72). 도메인 CSS는 `--p-weight-*` · `--p-leading-*` 대신 이 토큰을 쓴다.
- **반경(Radius 6단계)**: `--radius-xs`(4px), `--radius-sm`(6px), `--radius-md`(8px, `--r-sm`), `--radius-lg`(10px, `--r-md`), `--radius-xl`(14px, `--r-lg`), `--radius-2xl`(20px), `--radius-full`(999px).
- **그림자(Elevation 4단계)**:
  - `--shadow-xs`: 세그먼트 활성 탭 등 미세 부상
  - `--shadow-sm` (`--shadow`): 카드, 플로팅 도구 버튼
  - `--shadow-md`: 드롭다운·강조 카드
  - `--shadow-lg` (`--shadow-pop`): 모달, 팝오버, 도크, 드래그 중인 카드
- **z-index 8계층 (충돌 방지)**:

| 토큰 | 값 | 대상 |
|---|---|---|
| `--z-base` | `1` | Sticky 테이블 헤더, 카드 내부 요소 |
| `--z-canvas-ui` | `10` | 캔버스 빈 안내, 원격 커서, 플로팅 사이드바 버튼, 리사이저, 분석 상단 바 |
| `--z-drawer` | `20` | 모바일 오버레이 사이드바, 툴 드롭다운 메뉴 |
| `--z-toast` | `35` | 협업자 따라가기 토스트, 전역 오류 배너 |
| `--z-popover` | `45` | 접속자 메뉴(`PresenceMenu`) |
| `--z-modal` | `50` | 모달·오버레이(`SourceOverlay`, `DocOverlay`, `NewCanvasDialog`, `PageInfo`, `DataInputDialog`, `TutorialDialog`, `DashPreviewDialog`, `AnalyzeCriteria`) |
| `--z-dropdown` | `70` | 모달 내부에서도 위로 뜨는 Teleport 드롭다운(`PeriodPicker`) |
| `--z-tooltip` | `80` | 호버 툴팁(`[data-tip]`) |

- **모션**: `--dur-fast`(120ms), `--dur-base`(180ms), `--dur-slow`(320ms), `--ease-standard`(`cubic-bezier(0.2, 0, 0, 1)`). `prefers-reduced-motion: reduce` 시 모든 트랜지션·애니메이션 비활성화.

---

## 3. 공통 UI 요소 규격

### 3.1 버튼 (Button)
- **크기**: `sm` (`28px`), `md` (`36px`, 기본), `lg` (`44px`, 인증/빈 상태 CTA), 아이콘 버튼(`28px` / `36px` / `42px`).
- **변형(Variant)** 및 상태:

| Variant | Default | Hover | Disabled |
|---|---|---|---|
| **Primary** (`.btn.fill`, `.primary`) | `--btn-bg-primary` / `--btn-fg-primary` | `--btn-bg-primary-hover` | `--btn-bg-disabled` / `--btn-fg-disabled` (`not-allowed`) |
| **Secondary** (`.btn.line`, `.line`) | `--btn-bg-secondary` + 1px `--border-default` | `--surface-canvas` / `--state-hover` | 동일 |
| **Subtle** (`.btn.grey`, `.grey`) | `--surface-canvas` / `--text-primary` | `--state-hover` | 동일 |
| **Danger** (`.btn.danger`, `.danger`) | `--surface-elevated` + 1px `--status-danger-line` / `--status-danger` | `--status-danger-weak` | `opacity: .55` |
| **Ghost / Icon** (`.icon-btn`, `.pclose`, `.ibtn`) | `transparent` / `--text-caption` | `--state-hover` | `--text-placeholder` |

- 모든 인터랙티브 버튼은 `:focus-visible` 시 `2px solid var(--brand-primary-text)` 링을 유지한다.

### 3.2 세그먼트 컨트롤 & 탭
- **Pill Segment (`.seg`, `.tabs`, `.bar .vsw`, `.xport .xseg`)**: `--surface-canvas` 트랙 + `padding: 3px`, 활성 항목은 `--surface-elevated` + `--shadow-xs` + `--text-strong` 굵게.
- **Underline Tab (`.sphtabs`)**: 자료 검색 사이드바 최상위 탐색(`둘러보기 | 공시·뉴스`) 전용. 하단 2px `--text-strong` 인디케이터.

### 3.3 배지 · 태그 · 칩
- **회사 태그 (`.co`, `.co-tag`)**: SKT(`--chart-1`), KT(`--chart-2`), LGU+(`--company-lgu`), SKB(`--chart-4`) 14~16% 틴트 배경 + 동색 텍스트. `sm` 18px / 기본 22px.
- **기준 태그 (`.basis-tag`)**: 연결(`--state-chip`), 별도(투명 + 1px `--border-strong`).
- **상태 배지 (`.members .badge`, `.flag`, `.bar .asof`)**: `--radius-full` 알약형. 상태 점(`6px`) + 텍스트로 의미 전달.

### 3.4 입력 · 폼 · 드롭다운
- 기본 입력 높이 `36px` (`--input-h-md`), 인증/단계형 `44~52px`.
- 포커스: `border-color: var(--brand-primary)` + `box-shadow: 0 0 0 3px var(--brand-primary-weak)` 또는 `outline: 2px solid var(--brand-primary-text)`.
- `PeriodPicker`: 버튼(`.per-btn`) + Teleport 팝오버(`.per-pop`, `z-index: var(--z-dropdown)`).

### 3.5 모달 · 오버레이 · 팝오버
- **Dialog (`.share`, `.modal`)**: 중앙 정렬(`--z-modal`), `--modal-bg`, `--modal-shadow`, 닫기 버튼 `32px`. 폭 규격: `sm`(460~480px: `PageInfo`, `NewCanvasDialog`), `md`(600~640px: `DataInputDialog`, `xport`), `lg`(740~760px: `DashPreviewDialog`, `TutorialDialog`).
- **Full Overlay (`.overlay`, `.doc-overlay`)**: `min(1040~1100px, calc(100vw - 32px))` × `86vh`, 고정 헤더/푸터 + 내부 스크롤 본문.
- **Popover (`.presence-pop`, `.crit.pinned`)**: 트리거 인접 배치(`--z-popover` / `--z-modal`).

### 3.6 알림 · 경고 · 토스트 (`NoticeBanner`)
- `variant`: `inline`(기본) / `bar`(상단 전면) / `toast`(플로팅 `--shadow-lg`)
- `tone`: `info`(--brand-primary-text) / `warn`(--status-warning) / `error`(--status-danger)
- 뉴트럴 서피스 + 좌측 3px 강조선 + 16px 아이콘 규격을 유지한다.

### 3.7 표 & 차트 컨테이너
- **Compact 표** (`table.g`, `table.raw`, `.dpanel .tbl`): `12~13px`, 셀 패딩 `6px 8~10px`, sticky 헤더(`--table-head-bg`).
- **Comfort 표** (`.members table`, `.aview .tbl`): `13.5~14px`, 셀 패딩 `10px 12px`.
- **차트 (`SvgChart.vue`)**: 외부 라이브러리 없이 CSS 토큰(`--s1`~`--s4`, `--border-default`, `--text-caption`)과 `tabular-nums`로 렌더링.

### 3.8 로딩 · 빈 상태 · 오류 상태
- **스켈레톤 (`.skel`)**: `--skel-bg` + `--skel-shine` shimmer 애니메이션(`prefers-reduced-motion` 시 정지).
- **빈/오류 상태**: 중앙 정렬 안내 문구(`--text-caption`) + 표준 보조 버튼(`.btn.line` 또는 `.retry`)으로 재시도·다음 행동 제공.

---

## 4. 신규 컴포넌트 / 화면 작성 체크리스트

- [ ] 색상은 반드시 `semantic.css` 또는 `component.css` 토큰만 사용했는가? (원시 Hex 금지)
- [ ] `font-size`, `border-radius`, `box-shadow`, `z-index`는 정의된 스케일 토큰을 사용했는가?
- [ ] 숫자·금액·비율·날짜 열에 `tabular-nums`가 적용되었는가?
- [ ] 라이트 모드와 다크 모드(`prefers-color-scheme: dark`) 양쪽에서 대비가 충분한가?
- [ ] 키보드 `:focus-visible` 및 `prefers-reduced-motion` 동작을 해치지 않았는가?
- [ ] `docs/frontend/demo.html`은 건드리지 않았는가? (`services/frontend/AGENTS.md`)
