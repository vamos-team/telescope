// 대상 회사 목록(#903): 받은 목록이 화면 곳곳(상장사만 · 이름 알아보기 · 대시보드 · 애널리스트 후보)에 쓰이는지 본다.
import { afterEach, expect, it } from "vitest";
import { companies, companyLabel, companyNames, isUnlisted, leadingCompany, listedNames, mentionedCompany, setCompanies } from "../companies";
import { companyChoices } from "../components/analystView";
import { shortCiteName } from "../components/summaryCard";
import { liveDefaultCompany } from "../components/useNewsLive";
import { dashEvidence, panelEvidenceSources, panelOf, parseV2PanelId, v2PanelId } from "../local/dashboard";
import type { Doc } from "../api";

const base = companies.value;
const samsung = { shortName: "삼성전자", name: "삼성전자", stockCode: "005930", listed: true };
const hynix = { shortName: "하이닉스", name: "SK하이닉스", stockCode: "000660", listed: true };
const browse = (company: string) => ({ company, period: "y", basis: "consolidated", unit: "eok" }) as const;
afterEach(() => setCompanies(base));

it("처음 목록은 지금 4곳이고 상장사는 3곳이다", () => {
  expect(companyNames.value).toEqual(["SKT", "KT", "LGU+", "SKB"]);
  expect(listedNames.value).toEqual(["SKT", "KT", "LGU+"]);
});

it("정식 이름과 다른 표기를 회사 키로 바꾸고, 모르는 이름은 그대로 둔다", () => {
  expect(["SK브로드밴드", "LG유플러스", "LG U+", "KT", "3사"].map(companyLabel)).toEqual(["SKB", "LGU+", "LGU+", "KT", "3사"]);
  expect(leadingCompany("SK텔레콤 2025년 매출")).toBe("SKT");
  expect(leadingCompany("KTcs 실적")).toBeNull();
  expect(leadingCompany("매출 KT")).toBeNull();
  expect(mentionedCompany("요즘 lg유플러스 요금")).toBe("LGU+");
});

it("추가한 회사는 이름 · 근거 · 애널리스트 후보 · 실시간 뉴스에 바로 쓰인다", () => {
  expect(shortCiteName({ cite: "[1]", label: "SK하이닉스 2025년 매출", source: "공시" })).toBe("공시");
  setCompanies([...base, hynix]);
  expect(shortCiteName({ cite: "[1]", label: "SK하이닉스 2025년 매출", source: "공시" })).toBe("하이닉스 공시");
  const docs = { a: { kind: "ir", company: "하이닉스" }, b: { kind: "ir", company: "SKB" } } as unknown as Record<string, Doc>;
  const cards = ["a", "b"].map((docId) => ({ id: docId, kind: "doc" as const, docId, x: 0, y: 0 }));
  expect(companyChoices(cards, (id) => docs[id])).toEqual(["하이닉스"]);  // 비상장 SKB는 빠진다
  expect(liveDefaultCompany(["하이닉스"])).toBe("하이닉스");
});

it("동종사 비교는 상장 대상 회사로 그리고, 새 회사 값이 다른 회사 근거로 붙지 않는다", () => {
  setCompanies([...base, samsung]);
  const id = v2PanelId("peer_table", browse("SKT")), panel = panelOf(id)!, chart = panel.chart();
  expect(panel.title).toBe("주요 지표 4사 비교 (2025)");
  expect(chart.type === "table" && chart.rows.map((r) => r.n)).toEqual(["SKT", "KT", "LGU+", "삼성전자"]);
  expect(panelEvidenceSources(id).noTableCount).toBeGreaterThanOrEqual(0);
  expect(dashEvidence(id).every((e) => e.label.startsWith(e.company))).toBe(true);
});

it("꺼진 회사의 저장된 카드는 계속 열리고 비상장은 막는다", () => {
  setCompanies(base.filter((c) => c.shortName !== "KT"));
  expect(listedNames.value).toEqual(["SKT", "LGU+"]);
  expect(parseV2PanelId(v2PanelId("kpis", browse("KT")))?.params.company).toBe("KT");
  expect(companyLabel("KT")).toBe("KT");
  expect(leadingCompany("KT 매출")).toBe("KT");
  expect(isUnlisted("SKB")).toBe(true);
  expect(parseV2PanelId(v2PanelId("kpis", browse("SKB")))).toBeNull();
});
