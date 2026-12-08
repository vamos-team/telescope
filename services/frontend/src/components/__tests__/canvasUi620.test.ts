// #620 캔버스 UI: 왼쪽 사이드바 묶음 순서 · 기본 접힘, 클릭으로 잇기 방향
import { describe, expect, it } from "vitest";
import { linkEnds } from "../edgeRouting";
import { GROUP_ORDER, closedGroups, openedIn, toggleGroup } from "../leftPanelGroups";

describe("왼쪽 사이드바 묶음", () => {
  it("비교 묶음이 맨 위, 나머지는 기존 순서", () => {
    expect(GROUP_ORDER).toEqual(["비교·시각화", "공시 표", "IR·AR", "뉴스", "사내 자료"]);
  });

  it("처음에는 모두 접혀 있고, 연 묶음은 같은 캔버스에서 유지된다", () => {
    let s = closedGroups("A");
    expect(openedIn(s, "A").size).toBe(0);
    s = toggleGroup(s, "A", "뉴스");
    expect([...openedIn(s, "A")]).toEqual(["뉴스"]);
    s = toggleGroup(s, "A", "뉴스");
    expect(openedIn(s, "A").size).toBe(0);
  });

  it("다른 캔버스를 열면 모두 접힌 채 시작한다", () => {
    const s = toggleGroup(closedGroups("A"), "A", "비교·시각화");
    expect(openedIn(s, "B").size).toBe(0);
    expect([...toggleGroup(s, "B", "공시 표").groups]).toEqual(["공시 표"]);
  });
});

describe("선 출발 · 도착", () => {
  it("처음 누른 카드가 출발이 되도록 Vue Flow가 뒤집은 연결을 되돌린다", () => {
    expect(linkEnds({ source: "dash", target: "memo" }, "memo")).toEqual(["memo", "dash"]);
    expect(linkEnds({ source: "memo", target: "dash" }, "memo")).toEqual(["memo", "dash"]);
    expect(linkEnds({ source: "a", target: "b" }, null)).toEqual(["a", "b"]);
  });
});
