import type { ReportBlock, ReportDoc } from "./report";
import { cardName } from "./reportView";

const COMPANY_RE = /^(SKT|SKB|KT|LGU\+|LG U\+|LG유플러스|SK텔레콤|SK브로드밴드)(?![A-Za-z])/;
const COMPANY_SHORT: Record<string, string> = { "LG U+": "LGU+", LG유플러스: "LGU+", SK텔레콤: "SKT", SK브로드밴드: "SKB" };

const safe = (s: string) => s.trim().replace(/[\\/:*?"<>|\s]+/g, "_").replace(/^_+|_+$/g, "");

export function pdfFileName(canvasName: string, bundleName?: string): string {
  return `${[canvasName, bundleName].map((s) => safe(s ?? "")).filter(Boolean).concat("보고서").join("_")}.pdf`;
}

function sourceKind(block: ReportBlock, cardKind: string): string {
  if (block.type === "quote") return cardKind === "news" ? "뉴스" : "문서";
  return "공시";
}

export function sourceName(block: ReportBlock, doc: ReportDoc, cardTitle?: (cardId: string) => string): string {
  const id = block.cardId ?? block.inputs?.[0]?.cardId;
  const card = doc.basis.find((b) => b.cardId === id) ?? doc.appendix.find((a) => a.cardId === id);
  const name = card ? cardName(card, cardTitle) : block.caption?.trim() ?? "";
  const co = COMPANY_RE.exec(name)?.[1];
  if (!co) return name || "근거";
  return `${COMPANY_SHORT[co] ?? co} ${sourceKind(block, card?.kind ?? "")}`;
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
