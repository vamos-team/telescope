// 공통 알림 · 경고 · 오류 배너 단계별 ARIA 역할 · 라이브 리전 매핑 테스트 (#496)
import { expect, it } from "vitest";
import { noticeAriaLive, noticeRole } from "../noticeBanner";

it("오류 단계는 alert/assertive로, 정보·주의 단계는 status/polite로 매핑한다", () => {
  expect(noticeRole("error")).toBe("alert");
  expect(noticeAriaLive("error")).toBe("assertive");

  expect(noticeRole("warn")).toBe("status");
  expect(noticeAriaLive("warn")).toBe("polite");

  expect(noticeRole("info")).toBe("status");
  expect(noticeAriaLive("info")).toBe("polite");
});
