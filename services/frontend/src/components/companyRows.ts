// 대상 회사(C04, #903) 입력 · 문구 규칙. 계약은 backend api-spec 6.0, 안내 문구는 company-master.md 2장 · 4장.
import { authErrorMessage, type AdminCompany, type CompanyPatch, type Industry, type NewCompany } from "../sync/http";
import { SyncError } from "../sync/outbox";

/** 추가 창에 늘 보이는 확인 안내. 꺼진 회사를 다시 켤 때도 적재량이 같게 늘어 함께 쓴다 */
export const ADD_CHECK = "회사를 추가하면 데이터 적재 시간이 늘고 CPU를 더 씁니다. 적재 시간이 실행 상한(4시간) 안에 끝나는지, CPU 여유가 있는지 확인한 뒤 추가하세요.";
export const NEXT_SYNC = "다음 예약 적재(03:00)부터 들어갑니다.";

/** 업종이 하나뿐일 때만 보이는 안내(#932). 서버 목록이 늘면 사라진다 */
export const ONE_INDUSTRY = "현재는 통신 고정입니다. 향후 확장 가능합니다.";
export const NO_INDUSTRIES = "업종 목록을 불러오지 못했습니다.";
export const LOADING_INDUSTRIES = "업종 목록을 불러오는 중입니다.";

/** 입력 창의 값. industry는 업종 코드이고 아직 고르지 않았으면 빈 글자. 별칭 · 뉴스 검색어는 한 줄에 하나씩 적은 글 */
export interface CompanyForm { corpCode: string; shortName: string; name: string; stockCode: string; industry: string; aliases: string; newsQueries: string }
export const toForm = (c?: AdminCompany): CompanyForm => ({ corpCode: c?.corpCode ?? "", shortName: c?.shortName ?? "", name: c?.name ?? "",
  stockCode: c?.stockCode ?? "", industry: c?.industry ?? "", aliases: c?.aliases.join("\n") ?? "", newsQueries: c?.newsQueries.join("\n") ?? "" });

/** 선택 상자의 항목. 고치려는 회사의 업종이 목록에 없으면(목록을 못 받음 등) 앞에 더해 지금 값이 보이게 한다 */
export const industryOptions = (list: Industry[], c?: AdminCompany): Industry[] =>
  c?.industry && !list.some((x) => x.code === c.industry) ? [{ code: c.industry, name: c.industryName }, ...list] : list;

const lines = (s: string) => [...new Set(s.split("\n").map((x) => x.trim()).filter(Boolean))];

/** 보내기 전에 막을 문제 한 줄. 없으면 빈 글자. 서버와 같은 규칙이고 겹침(C004)은 서버만 안다. 고유번호 · 짧은 이름은 추가할 때만 본다(수정 창에서는 바꿀 수 없다). 업종은 고를 목록이 있을 때만 본다 */
export function formError(f: CompanyForm, adding: boolean, industries: Industry[] = []): string {
  if (adding && !/^\d{8}$/.test(f.corpCode.trim())) return "DART 고유번호는 숫자 8자리입니다.";
  // : # [ ]는 서버가 받지만 대시보드 카드 번호(v2:{종류}:{회사}:…)와 인용([dash:{카드 번호}#{행}@{열}])의 구분자라 화면에서 막는다
  if (adding && !/^[^\s,:#[\]]{1,20}$/.test(f.shortName.trim())) return "짧은 이름은 공백과 , : # [ ] 없이 1~20자입니다.";
  const name = f.name.trim();
  if (!name || name.length > 100) return "정식 이름은 1~100자입니다.";
  if (f.stockCode.trim() && !/^\d{6}$/.test(f.stockCode.trim())) return "종목코드는 숫자 6자리입니다. 비상장이면 비워 두세요.";
  if (industries.length && !f.industry) return "업종을 골라 주세요.";
  for (const [label, text] of [["별칭은", f.aliases], ["뉴스 검색어는", f.newsQueries]] as const) {
    const xs = lines(text);
    if (xs.length > 20) return `${label} 20개까지 넣을 수 있습니다.`;
    if (xs.some((x) => x.length > 50)) return `${label} 하나에 50자까지입니다.`;
  }
  return "";
}

export const toNewCompany = (f: CompanyForm): NewCompany => ({ corpCode: f.corpCode.trim(), shortName: f.shortName.trim(), name: f.name.trim(),
  stockCode: f.stockCode.trim(), aliases: lines(f.aliases), newsQueries: lines(f.newsQueries),
  ...(f.industry && { industry: f.industry }) });

/** 바뀐 칸만 담은 수정 요청. 그대로인 칸을 보내면 그 사이 다른 관리자가 고친 값을 되돌리게 된다. 바뀐 것이 없으면 null */
export function toPatch(c: AdminCompany, f: CompanyForm): CompanyPatch | null {
  const next = toNewCompany(f), same = (a: string[], b: string[]) => a.join("\n") === b.join("\n");
  const patch: CompanyPatch = {
    ...(next.name !== c.name && { name: next.name }),
    ...(next.stockCode !== (c.stockCode ?? "") && { stockCode: next.stockCode }),
    ...(next.industry && next.industry !== c.industry && { industry: next.industry }),
    ...(!same(next.aliases, c.aliases) && { aliases: next.aliases }),
    ...(!same(next.newsQueries, c.newsQueries) && { newsQueries: next.newsQueries }),
  };
  return Object.keys(patch).length ? patch : null;
}

/** 켜고 끄기 전에 묻는 문구 */
export function toggleConfirm(c: AdminCompany, all: AdminCompany[]): string {
  if (!c.enabled) return `${c.shortName} 회사를 다시 켤까요?\n\n회사가 늘면 데이터 적재 시간이 늘고 CPU를 더 씁니다. 적재 시간이 실행 상한(4시간) 안에 끝나는지, CPU 여유가 있는지 먼저 확인하세요.`;
  const last = all.filter((x) => x.enabled).length === 1;
  // 마지막 회사를 끄면 화면은 앞 목록을 지키므로(companies.ts setCompanies) 목록에서 사라진다고 하지 않는다
  return `${c.shortName} 회사를 끌까요?\n\n` + (last
    ? "다음 적재부터 빠집니다. 지난 자료와 결과는 남습니다.\n\n켜진 회사가 이곳뿐입니다. 끄면 데이터 적재를 시작할 수 없습니다."
    : "다음 적재부터 빠지고 화면의 회사 목록에서도 사라집니다. 지난 자료와 결과는 남습니다.");
}

/** 실패 문구. 서버 형식 오류(`corpCode: …`)는 앞의 칸 이름을 뗀다 */
export function companyMessage(e: unknown): string {
  if (e instanceof SyncError && e.code === "A004") return "관리자만 대상 회사를 볼 수 있습니다. 다시 로그인해 보세요.";
  return authErrorMessage(e).replace(/^[A-Za-z]+: /, "");
}
