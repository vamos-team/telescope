// 페이지 정보창의 기준 시점 바꾸기(소유자만)와 협업자 접기 버튼 (#617)
import { expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { createSSRApp, type Component } from "vue";
import { renderToString } from "vue/server-renderer";

vi.mock("../../sync/config", async (orig) => ({ ...(await orig<typeof import("../../sync/config")>()), SYNC_MODE: "server" }));

import { useCanvas } from "../../stores/canvas";
import CanvasTitle from "../CanvasTitle.vue";
import PageInfo from "../PageInfo.vue";
import leftPanelSource from "../LeftPanel.vue?raw";

function html(role: "owner" | "edit" | "view", component: Component = PageInfo) {
  const pinia = createPinia();
  setActivePinia(pinia);
  Object.assign(useCanvas(), { canvasId: "13", canvasName: "검토", serverRole: role, serverQuarter: "2026년 1분기",
    serverCanvases: [{ id: "13", name: "검토", quarter: "2026년 1분기", updated: 0, updatedBy: "이재무" }],
    user: { id: 7, employeeNo: "1001", name: "이재무", dept: "", job: "" } });
  return renderToString(createSSRApp(component).use(pinia));
}

it("소유자만 기준 시점이 드롭다운 버튼이고, 협업자는 접힌 채로 시작해 찾기 입력과 명단을 숨긴다", async () => {
  const owner = await html("owner");
  expect(owner).toContain('aria-label="기준 시점 바꾸기"');
  expect(owner).toMatch(/class="gt" aria-expanded="false"/);
  expect(owner).not.toContain("초대할 사람 찾기");
  expect(owner).not.toContain("권한 있는 사람");
  for (const role of ["edit", "view"] as const) {
    const other = await html(role);
    expect(other).not.toContain("기준 시점 바꾸기");
    expect(other).toContain("2026년 1분기");
  }
});

it("소유자 · 편집 권한은 창에서 이름을 고칠 수 있고 보기 권한은 글자로만 본다 (#931)", async () => {
  for (const role of ["owner", "edit"] as const) {
    const page = await html(role);
    expect(page).toMatch(/<input[^>]*value="검토"[^>]*maxlength="200"[^>]*aria-label="페이지 이름"/);
    expect(page).toMatch(/<button class="primary" disabled[^>]*>저장</);  // 바뀐 것이 없으면 저장할 수 없다
  }
  const view = await html("view");
  expect(view).not.toContain('aria-label="페이지 이름"');
  expect(view).toContain("<dd>검토</dd>");
});

it("여는 버튼은 페이지 이름 옆에 있고 왼쪽 아래 프로필 옆에는 없다 (#931)", async () => {
  expect(await html("edit", CanvasTitle)).toContain('aria-label="페이지 정보 수정"');
  expect(await html("view", CanvasTitle)).toContain('aria-label="페이지 정보 보기"');
  expect(leftPanelSource).not.toContain("사용자 정보");
});
