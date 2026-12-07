// 공통 알림 · 경고 · 오류 배너 단계별 접근성 역할 매핑 (#496)
export type NoticeTone = "info" | "warn" | "error";
export type NoticeVariant = "inline" | "bar" | "toast";

export function noticeRole(tone: NoticeTone): "alert" | "status" {
  return tone === "error" ? "alert" : "status";
}

export function noticeAriaLive(tone: NoticeTone): "assertive" | "polite" {
  return tone === "error" ? "assertive" : "polite";
}
