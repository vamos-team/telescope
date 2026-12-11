// 회사 분기 IR 링크(C04, #916) 입력 · 문구 규칙. 계약은 backend api-spec 6.0 "회사 분기 IR 링크".
import type { IrLink, IrLinkPatch, NewIrLink } from "../sync/http";

/** 창 위에 늘 보이는 안내. 발표일을 잘못 넣으면 기준 시점 이전 자료만 쓰는 규칙이 깨지므로 저장하기 전에 알린다 */
export const IR_GUIDE = "발표일은 기준 시점 필터에 쓰입니다. 기준 시점보다 늦게 발표된 자료는 분석과 예측에 쓰지 않으니 실제 발표일을 넣어 주세요.";
export const IR_NEXT_SYNC = "다음 예약 적재(03:00)부터 수집됩니다.";
export const IR_OFF = "꺼진 회사입니다. 회사를 켜야 수집됩니다.";

export type IrLinkForm = NewIrLink;
export const toIrForm = (l?: IrLink): IrLinkForm => ({ fiscalPeriod: l?.fiscalPeriod ?? "", url: l?.url ?? "", publishedDate: l?.publishedDate ?? "" });

/** 보낼 값. 분기는 소문자 q도 받아 서버처럼 대문자로 맞춘다 */
export const toNewIrLink = (f: IrLinkForm): NewIrLink => ({ fiscalPeriod: f.fiscalPeriod.trim().toUpperCase(), url: f.url.trim(), publishedDate: f.publishedDate });

function isWebUrl(s: string): boolean {
  if (!/^https?:\/\/[^\s/]\S*$/i.test(s)) return false;
  try { return !!new URL(s).hostname; } catch { return false; }
}

/** 보내기 전에 막을 문제 한 줄. 없으면 빈 글자. PDF인지는 수집기가 받은 내용으로 확인하므로 확장자는 보지 않는다 */
export function irFormError(f: IrLinkForm, adding: boolean, links: IrLink[]): string {
  const x = toNewIrLink(f);
  if (adding && !/^\d{4}Q[1-4]$/.test(x.fiscalPeriod)) return "분기는 2025Q3처럼 연도 4자리와 Q1~Q4로 적어 주세요.";
  if (adding && links.some((l) => l.fiscalPeriod === x.fiscalPeriod)) return `${x.fiscalPeriod} 링크가 이미 있습니다. 목록에서 수정해 주세요.`;
  if (x.url.length > 2048) return "PDF 주소는 2,048자까지입니다.";
  if (!isWebUrl(x.url)) return "PDF 주소는 http:// 또는 https://로 시작하는 주소여야 합니다.";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(x.publishedDate)) return "발표일을 골라 주세요.";
  return "";
}

/** 바뀐 칸만 담은 수정 요청. 바뀐 것이 없으면 null */
export function toIrPatch(l: IrLink, f: IrLinkForm): IrLinkPatch | null {
  const x = toNewIrLink(f);
  const patch: IrLinkPatch = { ...(x.url !== l.url && { url: x.url }), ...(x.publishedDate !== l.publishedDate && { publishedDate: x.publishedDate }) };
  return Object.keys(patch).length ? patch : null;
}

/** 저장한 링크를 목록에 넣는다(서버와 같은 분기 순서) */
export const putIrLink = (links: IrLink[], l: IrLink): IrLink[] =>
  [...links.filter((x) => x.fiscalPeriod !== l.fiscalPeriod), l].sort((a, b) => a.fiscalPeriod.localeCompare(b.fiscalPeriod));

export const irDeleteConfirm = (company: string, l: IrLink) =>
  `${company} ${l.fiscalPeriod} IR 링크를 지울까요?\n\n다음 적재부터 이 링크로 수집하지 않습니다. 이미 받은 자료는 남습니다.`;

/** 마지막 수집 결과 뱃지(#954). tone은 회사 목록 켜짐/꺼짐과 같은 .badge 규칙 */
export const irStatus = (l: IrLink): { label: string; tone?: "ok" | "bad" } =>
  l.lastStatus === "OK" ? { label: "받음", tone: "ok" } : l.lastStatus === "FAILED" ? { label: "받지 못함", tone: "bad" } : { label: "아직 받지 않음" };

/** 수집기 이유 원문을 읽을 문구로. 모르는 이유는 원문을 붙인다 */
export function irFailText(reason: string | null): string {
  if (reason === "not_pdf") return "PDF 파일 주소가 아니에요. 자료 목록 페이지가 아닌 PDF 주소를 넣어 주세요.";
  if (reason?.startsWith("download:")) return "주소에서 파일을 받지 못했어요. 주소가 맞는지 확인해 주세요.";
  return reason ? `받지 못했어요(${reason})` : "받지 못했어요";
}

/** 실패 링크가 있고 회사가 켜져 있을 때 표 위에 한 번 보이는 안내 */
export const IR_RETRY = "받지 못한 링크는 다음 예약 적재(03:00)에서 다시 받습니다. 주소를 고친 뒤 기다리거나 적재 관리에서 [지금 적재]를 누르세요.";
