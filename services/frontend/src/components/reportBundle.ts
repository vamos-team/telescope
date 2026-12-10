/**
 * 보고서 묶음 계산(#832, docs/ai/agent-report.md 4장). research `ReportBundles`·agent `report/bundles.py`와 같은 규칙이다.
 * - 카드는 점, 선(`links`)과 비교 · 시각화 카드의 `sources`는 선이다(방향 무시). 캔버스에 없는 ID를 가리키는 선은 버린다.
 * - 메모가 있는 덩어리가 묶음이다. 근거 카드(표 · 비교 · 시각화 · 문서 · 대시보드)가 없는 덩어리도 목록에 넣어
 *   미리보기에서 이유를 보인다(`hasEvidence: false`). 서버는 그 덩어리를 받지 않는다.
 * - 차례는 덩어리 안 첫 메모의 카드 차례, 덩어리 안 카드 차례는 `cards` 차례다.
 */
import type { Card, Link } from "../stores/canvas";

export const MAX_BUNDLES = 5;
export const NAME_MAX = 40;
export const UNNAMED = "제목 없는 묶음";
const EVIDENCE_KINDS = new Set(["table", "compare", "chart", "doc", "dash"]);

export type BundleCountKind = "memo" | "table" | "compare" | "chart" | "doc" | "news" | "dash" | "summary" | "analyst_view";

export interface BundlePreview {
  /** 정렬한 카드 ID를 줄바꿈으로 이은 글. 화면 안에서 묶음을 가리키는 데만 쓴다(서버 묶음 키는 이 글의 SHA-256) */
  key: string;
  cardIds: string[];
  memoIds: string[];
  name: string;
  counts: Partial<Record<BundleCountKind, number>>;
  hasEvidence: boolean;
}

/** 묶음 이름: 첫 메모에서 처음 나오는 빈 줄 아닌 줄을 앞뒤 공백 없이, 40자(코드 포인트)에서 자르고 `…`. 비면 `제목 없는 묶음` */
export function bundleName(text: string | null | undefined): string {
  const line = (text ?? "").split("\n").map((l) => l.trim()).find((l) => l.length > 0);
  if (!line) return UNNAMED;
  const chars = Array.from(line);
  return chars.length > NAME_MAX ? chars.slice(0, NAME_MAX).join("") + "…" : line;
}

const countKind = (c: Card): BundleCountKind =>
  c.kind === "doc" && c.docId.startsWith("news:") ? "news" : c.kind;

export function bundlesOf(cards: Card[], links: Link[]): { bundles: BundlePreview[]; leftOut: number } {
  const ids = new Set(cards.map((c) => c.id));
  const parent = new Map(cards.map((c) => [c.id, c.id]));
  const find = (x: string): string => {
    let r = x;
    while (parent.get(r) !== r) r = parent.get(r)!;
    parent.set(x, r);
    return r;
  };
  const join = (a: string, b: string) => {
    if (!ids.has(a) || !ids.has(b)) return;
    const ra = find(a), rb = find(b);
    if (ra !== rb) parent.set(rb, ra);
  };
  for (const l of links) join(l.source, l.target);
  for (const c of cards) if (c.kind === "compare" || c.kind === "chart") for (const s of c.sources ?? []) join(c.id, s);

  const groups = new Map<string, Card[]>();
  for (const c of cards) {
    const r = find(c.id);
    groups.set(r, [...(groups.get(r) ?? []), c]);
  }
  const bundles: { first: number; b: BundlePreview }[] = [];
  let leftOut = 0;
  for (const group of groups.values()) {
    const memos = group.filter((c) => c.kind === "memo");
    if (memos.length === 0) {
      leftOut += group.length;
      continue;
    }
    const counts: BundlePreview["counts"] = {};
    for (const c of group) counts[countKind(c)] = (counts[countKind(c)] ?? 0) + 1;
    const cardIds = group.map((c) => c.id);
    bundles.push({
      first: cards.indexOf(memos[0]!),
      b: { key: [...cardIds].sort().join("\n"), cardIds, memoIds: memos.map((m) => m.id),
        name: bundleName(memos[0]!.kind === "memo" ? memos[0]!.text : ""), counts,
        hasEvidence: group.some((c) => EVIDENCE_KINDS.has(c.kind)) },
    });
  }
  return { bundles: bundles.sort((a, b) => a.first - b.first).map((x) => x.b), leftOut };
}

/** 이미 고른 묶음이 5개면 새 묶음은 고를 수 없다(고른 것을 다시 누르는 것은 된다) */
export const canCheck = (checked: string[], key: string): boolean => checked.includes(key) || checked.length < MAX_BUNDLES;
