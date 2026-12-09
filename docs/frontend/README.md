# Telescope 프런트엔드 설계

`docs/frontend/`는 프런트엔드의 화면 구조(IA), API 명세·호출 흐름, 캔버스 카드 구조, AI 보고서 렌더링 계약을 관리합니다.

## 문서 목록

| 문서 | 역할 | 비고 |
|---|---|---|
| [화면별 IA](ia.md) | 화면 ID(`S00`~`C25`), 화면별 인터랙션, 상태·예외, 값 표시 규칙, 권한, 단축키 | 변경 이력은 문서 상단 표에서 관리 |
| [프런트엔드 API 명세](api-spec.md) | 화면이 호출하는 API 경로 및 요청/응답 스키마 | 백엔드·retrieval에서도 절 번호로 참조 |
| [프런트엔드 API 다이어그램](api-diagram.md) | [API 명세](api-spec.md)의 호출 흐름을 Mermaid 다이어그램으로 정리 | — |
| [캔버스 카드 구조와 카드 사이 관계](canvas-cards.md) | 카드 7종 개념(AI 정리 카드 포함), 대시보드 출처, 카드 간 관계 및 결정 기록(`D29`~`D36`) | 이슈 #313 기준 |
| [자료 검색 탭(C11) 설계](source-panel.md) | `둘러보기` 토스증권형 다중 시각화 전략, `공시·뉴스` 탭, 헤더 목차, `combo`·`donut` 스펙, 파라미터화 패널 규약, 9종 패널 `ChartSpec v1` 연결 | 이슈 #400 · #406 · #453 기준 |
| [프런트엔드 디자인 시스템](./design-system.md) | 지금 화면에 적용되는 토큰 값(라이트 · 다크), 공통 요소(버튼 · 입력 · 탭 · 배지 · 알림 · 모달 · 표 · 상태)와 화면별 요소(캔버스 · 자료 검색 · 원본 보기 · 홈 · 로그인) 규격, 중복 · 차이 목록 | 현재 코드 기준 (#560) |
| [프런트엔드 — AI 출력 계약 · 보고서 템플릿](ai-contract.md) | AI(`ANALYSIS`, `PREDICTION`) 출력 JSON의 화면 렌더링·검증·Markdown 내보내기 규칙 | BE↔AI 호출 규약인 `docs/backend/ai-contract.md`와 별개 |

## 연관 문서 및 실행 가이드

- **기획**: [서비스 기획서](../planning/기획서.md) · [외부 LLM 전송 범위와 사용자 안내](../planning/external-llm.md)
- **백엔드 규약·설계**: [백엔드 API 규약](../backend/api-spec.md) · [협업 캔버스 설계](../backend/canvas.md) · [분석·질문 생성 설계](../backend/analysis.md)
- **코드·로컬 실행**: [프런트엔드 실행 가이드](../../services/frontend/README.md) (`services/frontend/`) · 작업 지침 [services/frontend/AGENTS.md](../../services/frontend/AGENTS.md)
- **단일 파일 데모 번들**: [`docs/frontend/demo.html`](demo.html) *(별도 요청 시에만 `npm run build:html`로 재생성)*
