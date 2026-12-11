// 대상 회사 목록(#903). 원본은 backend 회사 표이고 로그인하면 GET /api/v1/companies로 받는다(backend api-spec 6.0).
// 회사 키(shortName)는 문서 · 분석의 company 값과 같다. 통신은 stores/canvas.ts loadCompanies가 하고 여기는 상태와 이름 찾기만 둔다
import { computed, shallowRef } from "vue";

export interface Company { shortName: string; name: string; stockCode: string | null; listed: boolean }

/** 처음 4곳. local 모드와 목록을 받기 전 · 받지 못했을 때 쓰고, 회사를 꺼도 지난 결과의 회사 이름을 알아보는 데 쓴다 */
const BASE: readonly Company[] = [
  { shortName: "SKT", name: "SK텔레콤", stockCode: "017670", listed: true },
  { shortName: "KT", name: "KT", stockCode: "030200", listed: true },
  { shortName: "LGU+", name: "LG유플러스", stockCode: "032640", listed: true },
  { shortName: "SKB", name: "SK브로드밴드", stockCode: null, listed: false },
];
/** 켜진 대상 회사(서버 순서) */
export const companies = shallowRef<readonly Company[]>(BASE);
export const companyNames = computed(() => companies.value.map((c) => c.shortName));
/** 켜진 상장사. 애널리스트 Agent · 대시보드는 이 회사만 쓴다 */
export const listedNames = computed(() => companies.value.filter((c) => c.listed).map((c) => c.shortName));
/** 빈 목록(회사가 모두 꺼짐)은 받지 않고 앞 목록을 지킨다. 비우면 실시간 뉴스의 기본 회사가 빈 글자, 동종사 비교가 0사가 된다 */
export function setCompanies(list: readonly Company[]) { if (list.length) companies.value = list; }
/** 처음 4곳으로 되돌린다. 로그아웃한 사람이 받은 목록을 다음 사람에게 넘기지 않게 */
export function resetCompanies() { companies.value = BASE; }

/** 표기 → 회사 키. 긴 표기부터 견준다(받은 목록이 처음 4곳보다 먼저) */
const spellings = computed(() => {
  const out = new Map<string, string>([["LG U+", "LGU+"]]);
  for (const c of [...BASE, ...companies.value]) out.set(c.name, c.shortName);
  for (const c of [...BASE, ...companies.value]) out.set(c.shortName, c.shortName);
  return [...out].sort(([a], [b]) => b.length - a.length);
});
/** 정식 이름 · 다른 표기를 회사 키로. 모르는 이름은 그대로 */
export const companyLabel = (co: string): string => spellings.value.find(([s]) => s === co)?.[1] ?? co;
/** 글 맨 앞의 회사(뒤에 영문자가 이어지면 다른 낱말로 본다). 없으면 null */
export const leadingCompany = (text: string): string | null =>
  spellings.value.find(([s]) => text.startsWith(s) && !/^[A-Za-z]/.test(text.slice(s.length)))?.[1] ?? null;
/** 글 안에 나오는 회사. 없으면 null */
export const mentionedCompany = (text: string): string | null => {
  const t = text.toLowerCase();
  return spellings.value.find(([s]) => t.includes(s.toLowerCase()))?.[1] ?? null;
};
/** 비상장으로 알려진 회사인지. 목록에 없는 회사(꺼진 회사 · 목록을 받기 전)는 false */
export const isUnlisted = (shortName: string): boolean =>
  (companies.value.find((c) => c.shortName === shortName) ?? BASE.find((c) => c.shortName === shortName))?.listed === false;
