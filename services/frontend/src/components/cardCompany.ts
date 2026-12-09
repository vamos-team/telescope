// 카드 머리의 회사 표시(#689): 카드가 어느 회사 것인지 짧은 태그로 알린다. 색은 종류색이 아니라 회사색(.co-tag[data-co])이다.
// 회사가 없는 카드(메모, 회사를 못 정하는 AI 카드)는 아무것도 보이지 않는다.
/** 어떤 카드든 받는다(종류별 필드는 안에서 읽는다) */
export type CardLike = { kind: string };
export interface CompanyTag { label: string; co: string }
export interface CompanyDeps {
  /** 표 id → 회사(아직 못 받았으면 undefined) */
  table: (tableId: string) => string | undefined;
  doc: (docId: string) => string | undefined;
  /** 대시보드 패널 id → 회사(3사 비교 패널이면 "3사") */
  dash: (panelId: string) => string | undefined;
  card: (id: string) => CardLike | undefined;
}

const COMMON = /3사|업계/;

/** 대시보드 패널의 회사: 3사 비교 · 인사이트 패널은 "3사", 나머지는 패널의 회사(없으면 기본 SKT 연결) */
export function dashCompany(p: { title: string; company?: string; insight?: boolean }): string {
  return p.insight || COMMON.test(p.title) ? "3사" : (p.company ?? "SKT");
}

const ORDER = ["SKT", "KT", "LGU+", "SKB"];
const canon = (co: string) => (co === "SK브로드밴드" ? "SKB" : co.trim());

/** 카드 하나의 회사들(표시 약칭, 중복 없음). 모르면 빈 목록 */
export function cardCompanies(c: CardLike, deps: CompanyDeps, depth = 0): string[] {
  const card = c as Record<string, unknown> & CardLike;
  const one = (c: string | undefined) => (c ? [c] : []);
  switch (card.kind) {
    case "table": return one(deps.table(String(card.tableId)));
    case "doc": return one(deps.doc(String(card.docId)));
    case "dash": return one(deps.dash(String(card.panel)));
    case "compare": case "chart": {
      if (depth) return [];  // 비교 안의 비교는 없다
      const ids = (card.sources as string[] | undefined) ?? [];
      return ids.flatMap((id) => { const c = deps.card(id); return c ? cardCompanies(c, deps, depth + 1) : []; });
    }
    default: return [];  // memo · summary · analyst_view는 호출하는 쪽이 정한다
  }
}

/** 회사 이름들을 표시 태그로: 3사(SKT · KT · LGU+)가 모두 있거나 "3사 공통"이면 `3사` 하나, 아니면 SKT · KT · LGU+ · SKB 순서로 */
export function companyTags(names: string[]): CompanyTag[] {
  const set = new Set(names.filter(Boolean).map(canon));
  if ([...set].some((n) => COMMON.test(n))) return [{ label: "3사", co: "" }];
  if (["SKT", "KT", "LGU+"].every((n) => set.has(n))) return [{ label: "3사", co: "" }];
  const known = ORDER.filter((n) => set.has(n));
  const other = [...set].filter((n) => !ORDER.includes(n));
  return [...known, ...other].map((n) => ({ label: n, co: n }));
}
