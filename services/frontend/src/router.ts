// 화면 상태 ↔ 주소 hash(#/canvas/12/report). 브라우저 뒤로가기·앞으로가기·새로고침이 앱 안에서 동작하게 한다(#360).
// hash를 쓰는 이유: demo.html(파일 하나)·nginx 모두 서버 fallback 없이 새로고침된다.
/** 홈 오른쪽에 보일 것: 페이지 목록 · 회원 관리(관리자, #230) · 적재 관리(관리자, #860) · 대상 회사(관리자, #903) · AI 설정(관리자, #987) */
export type HomePage = "pages" | "members" | "data" | "companies" | "ai";
export interface Route { canvasId: string; view: "canvas" | "report" | "analysis"; homePage: HomePage }

export function parse(hash: string): Route {
  const [a, id, v] = hash.replace(/^#\/?/, "").split("/");
  if (a === "canvas" && id) {
    let canvasId: string;
    try { canvasId = decodeURIComponent(id); } catch { canvasId = ""; }  // 깨진 인코딩(%E0%A4%A 등)은 홈으로
    if (canvasId) return { canvasId, view: v === "report" ? "report" : v === "analysis" ? "analysis" : "canvas", homePage: "pages" };
  }
  return { canvasId: "", view: "canvas", homePage: a === "members" || a === "data" || a === "companies" || a === "ai" ? a : "pages" };
}

export function format(r: Route): string {
  if (r.canvasId) return `#/canvas/${encodeURIComponent(r.canvasId)}${r.view === "canvas" ? "" : `/${r.view}`}`;
  return r.homePage === "pages" ? "#/" : `#/${r.homePage}`;
}

/** 지금 주소와 다를 때만 기록한다. replace면 기록을 쌓지 않고 바꾼다(로그인·로그아웃·폴백) */
export function sync(r: Route, replace = false) {
  const h = format(r);
  if (location.hash === h) return;
  if (replace) history.replaceState(history.state, "", h); else history.pushState(history.state, "", h);
}
