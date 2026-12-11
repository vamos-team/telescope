// 캔버스 서버 연동 설정. 규약: docs/backend/api-spec.md 5장, docs/frontend/api-spec.md 3장
// local(기본): 지금처럼 브라우저 안 목업과 localStorage만 쓴다.
// server: 캔버스 열기·이벤트 저장은 backend HTTP로, 다른 사람 변경·커서·접속자는 WebSocket(STOMP)으로 주고받는다.
// 로그인(#34)이 붙기 전에는 서버가 모든 요청을 401로 거절하므로 기본은 local이다.

export type SyncMode = "local" | "server";

/** 지금 연동 방식. 환경변수 VITE_CANVAS_SYNC=server 일 때만 서버와 주고받는다. */
export const SYNC_MODE: SyncMode = import.meta.env.VITE_CANVAS_SYNC === "server" ? "server" : "local";

/** 분석·질문 서버 연동 방식. backend research 분석·질문 API(#218·#219)가 준비된 환경에서 VITE_ANALYSIS_SYNC=server 로 켠다. */
export const ANALYSIS_SYNC_MODE: SyncMode = SYNC_MODE === "server" && import.meta.env.VITE_ANALYSIS_SYNC === "server" ? "server" : "local";

/** 예측 평가 서버 연동. research 평가 API(#289)와 Agent 평가 작업이 준비된 환경에서 VITE_EVALUATION_SYNC=server 로 켠다. 꺼져 있으면 서버 모드에서도 평가 실행 버튼이 데모 반영으로 남는다. */
export const EVALUATION_SYNC_MODE: SyncMode = ANALYSIS_SYNC_MODE === "server" && import.meta.env.VITE_EVALUATION_SYNC === "server" ? "server" : "local";

/** 공시 검색·표·대시보드 서버 연동 방식. research API(/api/v1/filings, /api/v1/dashboard)가 준비된 환경에서 VITE_FILING_SYNC=server 로 켠다. */
export const FILING_SYNC_MODE: SyncMode = SYNC_MODE === "server" && import.meta.env.VITE_FILING_SYNC === "server" ? "server" : "local";

/** 캔버스 AI 프롬프트 카드 배치 서버 연동(#527·#528). research 프롬프트 배치 API가 준비된 환경에서 VITE_PROMPT_SYNC=server 로 켠다. */
export const PROMPT_SYNC_MODE: SyncMode = SYNC_MODE === "server" && import.meta.env.VITE_PROMPT_SYNC === "server" ? "server" : "local";

/**
 * 캔버스 AI 프롬프트 실행 가능 여부.
 * 로컬 데모(SYNC_MODE=local)에서는 고정 예시로 동작하고, 서버 모드(SYNC_MODE=server)에서는
 * VITE_PROMPT_SYNC=server로 실제 backend(#527)에 연결된 경우에만 실행한다(공유 캔버스에 목업 데이터 저장 차단).
 */
export const PROMPT_ENABLED: boolean = SYNC_MODE === "local" || PROMPT_SYNC_MODE === "server";

/** AI 요약(#628) 서버 연동. research 요약 API와 canvas 요약 카드(#630)가 준비된 환경에서 VITE_SUMMARY_SYNC=server 로 켠다. */
export const SUMMARY_SYNC_MODE: SyncMode = SYNC_MODE === "server" && import.meta.env.VITE_SUMMARY_SYNC === "server" ? "server" : "local";

/**
 * AI 요약 실행 가능 여부. 버튼 동작은 이 값 하나로 정한다.
 * 버튼은 늘 보이고, false면 누를 때 실행하지 않고 "준비 중"이라고 안내한다.
 * 로컬 데모는 고정 예시로 동작하고, 서버 모드는 #630이 준비돼 VITE_SUMMARY_SYNC=server 일 때만 실행한다.
 */
export const SUMMARY_ENABLED: boolean = SYNC_MODE === "local" || SUMMARY_SYNC_MODE === "server";

/** 애널리스트 의견(#658) 서버 연동. research 애널리스트 의견 API와 canvas 의견 카드(#657)가 준비된 환경에서 VITE_ANALYST_VIEW_SYNC=server 로 켠다. */
export const ANALYST_VIEW_SYNC_MODE: SyncMode = SYNC_MODE === "server" && import.meta.env.VITE_ANALYST_VIEW_SYNC === "server" ? "server" : "local";

/** 애널리스트 의견 실행 가능 여부(요약과 같은 규칙). false면 버튼을 누를 때 실행하지 않고 "준비 중"이라고 안내한다. */
export const ANALYST_VIEW_ENABLED: boolean = SYNC_MODE === "local" || ANALYST_VIEW_SYNC_MODE === "server";

/** 외부 AI 전송 사용자 안내(#290). 공급자가 바뀌면 EXTERNAL_AI_PROVIDER만 고친다. */
export const EXTERNAL_AI_PROVIDER = "OpenAI";
export const EXTERNAL_AI_UPLOAD_NOTICE =
  `올린 자료는 분석을 위해 외부 AI 서비스(${EXTERNAL_AI_PROVIDER})로 전송될 수 있습니다. 민감한 자료는 올리지 마세요.`;
export const EXTERNAL_AI_ANALYZE_NOTICE =
  `분석 시 업로드 자료와 메모·입력한 검토 기준이 외부 AI 서비스(${EXTERNAL_AI_PROVIDER})로 전송됩니다.`;

/** backend 주소. 비우면 화면과 같은 출처(배포: Ingress가 /api를 backend로 보냄). */
export const API_BASE: string = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

/** STOMP 연결 주소. http(s) 주소를 ws(s)로 바꿔 /api/v1/ws를 붙인다. */
export function wsUrl(): string {
  const base = API_BASE || window.location.origin;
  return base.replace(/^http/, "ws") + "/api/v1/ws";
}

const TOKEN_KEY = "telescope-token";
const REFRESH_KEY = "telescope-refresh-token";
const LOGIN_KEY = "telescope-login-id";
const RENEWED_KEY = "telescope-token-at";

/** 로그인(#34)으로 받은 액세스 토큰. 로그인하지 않았으면 null. */
export function accessToken(): string | null {
  try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
}

/** 로그인 · 재발급으로 받은 리프레시 토큰(backend api-spec 3.7, #858). 한 번만 쓸 수 있다. 없으면 null. */
export function refreshToken(): string | null {
  try { return sessionStorage.getItem(REFRESH_KEY); } catch { return null; }
}

/**
 * 로그인에서 받은 두 토큰을 함께 저장한다. 로그아웃이면 null(모두 지움).
 * 로그인마다 새 ID를 붙인다. 탭을 복제하면 ID도 복사되므로, ID가 같으면 같은 로그인에서 갈라진 탭이다(#933).
 */
export function setAccessToken(token: string | null, refresh: string | null = null) {
  try {
    for (const key of [TOKEN_KEY, REFRESH_KEY, LOGIN_KEY, RENEWED_KEY]) sessionStorage.removeItem(key);
    if (!token) return;
    sessionStorage.setItem(TOKEN_KEY, token);
    if (!refresh) return;
    sessionStorage.setItem(REFRESH_KEY, refresh);
    sessionStorage.setItem(LOGIN_KEY, crypto.randomUUID());
    sessionStorage.setItem(RENEWED_KEY, String(Date.now()));
  } catch { /* 무시 */ }
}

/** 같은 로그인의 토큰을 재발급받은 것으로 바꾼다. `at`은 받은 시각 */
export function replaceTokens(token: string, refresh: string, at: number) {
  try {
    sessionStorage.setItem(TOKEN_KEY, token);
    sessionStorage.setItem(REFRESH_KEY, refresh);
    sessionStorage.setItem(RENEWED_KEY, String(at));
  } catch { /* 무시 */ }
}

/** 서버가 거절한 리프레시 토큰을 버린다 */
export function dropRefreshToken() {
  try { sessionStorage.removeItem(REFRESH_KEY); } catch { /* 무시 */ }
}

/** 지금 로그인의 ID와 토큰을 받은 시각. 로그인하지 않았거나 #933 전에 로그인했으면 null */
export function loginMark(): { login: string; at: number } | null {
  try {
    const login = sessionStorage.getItem(LOGIN_KEY);
    return login ? { login, at: Number(sessionStorage.getItem(RENEWED_KEY)) || 0 } : null;
  } catch { return null; }
}

export const EXTERNAL_AI_EVALUATION_NOTICE =
  `평가하면 예상 질문과 캔버스 주장 문장이 애널리스트 리포트 내용과 함께 외부 AI 서비스(${EXTERNAL_AI_PROVIDER})로 전송될 수 있습니다.`;
// stella 말풍선이 같은 브라우저에서 처음 한 번만 말하는 안내(#628). 말풍선 말투(해요체)로 쓴다. stella는 카드 구성만 실행한다(#658)
export const EXTERNAL_AI_STELLA_NOTICE =
  `입력한 문장은 외부 AI 서비스(${EXTERNAL_AI_PROVIDER})로 전송돼요.`;
// 하단 중앙바 Agent 버튼(#658)을 처음 누를 때 Agent마다 한 번 알린다(확인해야 실행)
export const EXTERNAL_AI_SUMMARY_NOTICE =
  `요약 Agent는 고른 카드 내용 · 메모를 외부 AI 서비스(${EXTERNAL_AI_PROVIDER})로 보내 요약을 써요.`;
export const EXTERNAL_AI_ANALYST_NOTICE =
  `애널리스트 Agent는 고른 카드 내용과 모델 결과를 외부 AI 서비스(${EXTERNAL_AI_PROVIDER})로 보내 의견 글을 써요.`;

/** 소개 페이지 주소(#716). 로그인 화면 왼쪽 위 링크가 여기로 간다. 배포 환경마다 VITE_INTRO_URL 로 바꿀 수 있다. */
export const INTRO_URL: string = import.meta.env.VITE_INTRO_URL || "https://telescope-introduce.vercel.app";

/** 보고서 생성(#832) 서버 연동. research 보고서 API(#830)와 agent(#831)가 준비된 환경에서 VITE_REPORT_SYNC=server 로 켠다. 아니면 고정 예시. */
export const REPORT_SYNC_MODE: SyncMode = SYNC_MODE === "server" && import.meta.env.VITE_REPORT_SYNC === "server" ? "server" : "local";
