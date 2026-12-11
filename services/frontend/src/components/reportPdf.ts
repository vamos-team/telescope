import type { ReportBlock, ReportDoc } from "./report";
import { leadingCompany } from "../companies";
import { cardName } from "./reportView";

// 파일에 못 쓰는 글자와 제어 문자는 띄어쓰기로 바꾸고, 이어진 공백은 하나로 줄인다
const safe = (s: string) => s.replace(/[\\/:*?"<>|\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim();

/** PDF 파일 이름: 보고서 제목. 여러 편이면 `첫 제목 외 N편`. 제목이 비면 묶음 이름, 그것도 비면 `보고서`(#957) */
export function pdfFileName(reports: { title?: string | null; bundleName?: string | null }[]): string {
  const name = (r: (typeof reports)[number]) => safe(r.title ?? "") || safe(r.bundleName ?? "") || "보고서";
  if (!reports.length) return "보고서.pdf";
  return `${name(reports[0]!)}${reports.length > 1 ? ` 외 ${reports.length - 1}편` : ""}.pdf`;
}

function sourceKind(block: ReportBlock, cardKind: string): string {
  if (block.type === "quote") return cardKind === "news" ? "뉴스" : "문서";
  return "공시";
}

export function sourceName(block: ReportBlock, doc: ReportDoc, cardTitle?: (cardId: string) => string): string {
  const id = block.cardId ?? block.inputs?.[0]?.cardId;
  const card = doc.basis.find((b) => b.cardId === id) ?? doc.appendix.find((a) => a.cardId === id);
  const name = card ? cardName(card, cardTitle) : block.caption?.trim() ?? "";
  const co = leadingCompany(name);
  if (!co) return name || "근거";
  return `${co} ${sourceKind(block, card?.kind ?? "")}`;
}

export function sourceNames(doc: ReportDoc, cardTitle?: (cardId: string) => string): Map<string, string> {
  const out = new Map<string, string>();
  for (const s of doc.sections) for (const b of s.blocks) if (b.evidenceNo != null) out.set(b.id, sourceName(b, doc, cardTitle));
  return out;
}

export interface Slice { page: number; y: number; from: number; h: number }

export function planPages(heights: number[], pageH: number, gap: number, newPage: Set<number> = new Set(), keepNext: Set<number> = new Set()): Slice[][] {
  let page = 0, y = 0;
  return heights.map((h, i) => {
    if (i > 0 && newPage.has(i)) { page++; y = 0; }
    else if (y > 0) {
      y += gap;
      const next = keepNext.has(i) && i + 1 < heights.length && !newPage.has(i + 1) ? gap + Math.min(heights[i + 1]!, pageH / 4) : 0;
      if (h <= pageH && y + h + next > pageH) { page++; y = 0; }
    }
    const out: Slice[] = [];
    let from = 0;
    while (from < h) {
      if (y >= pageH) { page++; y = 0; }
      const take = Math.min(h - from, pageH - y);
      out.push({ page, y, from, h: take });
      from += take;
      y += take;
    }
    return out;
  });
}

const A4 = { w: 210, h: 297, margin: 14 };

export async function savePdf(units: HTMLElement[][], fileName: string, title: string): Promise<void> {
  const [{ jsPDF }, { domToCanvas }] = await Promise.all([import("jspdf"), import("modern-screenshot")]);
  const contentW = A4.w - A4.margin * 2, pageH = A4.h - A4.margin * 2;
  const flat = units.flat();
  const starts = new Set<number>();
  units.reduce((n, u) => { starts.add(n); return n + u.length; }, 0);
  const canvases: HTMLCanvasElement[] = [];
  for (const el of flat) canvases.push(await domToCanvas(el, { scale: 2, backgroundColor: "#ffffff", style: { margin: "0" } }));
  const heights = canvases.map((c) => (c.height / c.width) * contentW);
  const keep = new Set(flat.flatMap((el, i) => (/^H[1-4]$/.test(el.tagName) ? [i] : [])));
  const plan = planPages(heights, pageH, 3, starts, keep);
  const pdf = new jsPDF({ unit: "mm", format: "a4" });
  pdf.setProperties({ title });
  let current = 0;
  plan.forEach((slices, i) => {
    const c = canvases[i]!, pxPerMm = c.width / contentW;
    for (const s of slices) {
      while (current < s.page) { pdf.addPage(); current++; }
      const part = document.createElement("canvas");
      part.width = c.width;
      part.height = Math.max(1, Math.round(s.h * pxPerMm));
      part.getContext("2d")!.drawImage(c, 0, Math.round(s.from * pxPerMm), c.width, part.height, 0, 0, c.width, part.height);
      pdf.addImage(part.toDataURL("image/jpeg", 0.92), "JPEG", A4.margin, A4.margin + s.y, contentW, s.h);
    }
  });
  pdf.save(fileName);
}
