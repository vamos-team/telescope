// 규칙 기반 목업 AI. 실제 서비스에서는 context()의 층을 LLM에 보내 검토 · 질문을 만들고, 응답의 근거 ID를 서버가 검증한다.
// 여기서는 같은 입력(캔버스 카드 · 연결 · 메모 + data/demo/analysis.json 양식)으로 항상 같은 결과를 만든다.
// 분석하기 = ① 검토(메모 분류 · 주장 추출 · 근거 충분/부족 · 점검 지적 · AI 인사이트) → ② 예상 질문(애널리스트 리포트) → ③ 평가(다음 분기 자료가 들어온 뒤)
import { api, docRceptNo, docTitle, KIND_LABEL, UNIT_TO_BIL, type Analysis, type AnalystReport, type AnalystReportSection, type Evidence, type Doc } from "../api";
import { annualInsightTitle, panelOf, parseDashCite, tableOf, dashCite, dashPanelColumns, dashColumns, dashPeriod } from "./dashboard";
import { quarterIndex, withinQuarter } from "./period";
import { ANNUAL_INSIGHTS } from "./dart";
import { FILING_SYNC_MODE } from "../sync/config";
import { tableColumnWithinQuarter, tagsFor } from "./server";
import { checkUpload, COMPANIES4 } from "./validate";
import type { Card, Link, MemoCard, Note } from "../stores/canvas";
import { parseDocCite } from "../components/docReport";
import { citeMdLinks, type SummaryCite } from "../components/summaryCard";

export type { AnalystReport, AnalystReportSection };
export interface Question { topic: string; q: string; why: string; level: string; cite: string[]; tags?: string[] }
export interface Assumption { tag: string; name: string; value: number; cite: string; period: string; publishedDate?: string }
export type MemoKind = "지시" | "근거" | "의견";
export interface MemoLine { key: string; kind: MemoKind; text: string; where: string; author?: string; cardId?: string; linkId?: string }
export type Verdict = "충분" | "보통" | "부족";
export interface Claim { id: string; text: string; from: string; source: string; cardId?: string; tags: string[]; company?: string; verdict: Verdict;
  evidence: { cite: string; label: string; source: string; fit?: string; ok?: boolean }[]; need?: string }
export interface Finding { cardId: string; level: "bad" | "warn"; text: string; ref: string }
export interface InsightItem { id: string; title: string; facts: { text: string; cite?: string }[]; ai: string; news: string[] }
export interface Review { memos: MemoLine[]; claims: Claim[]; overall: { verdict: Verdict; text: string }; findings: Finding[]; insights: InsightItem[]; note: string }
// 예측 평가 결과. 서버 평가(docs/ai/agent-evaluation.md 5장)와 로컬 데모가 같은 모양을 쓴다
export interface EvalReport { id: string; broker: string; publishedDate: string; title: string; url: string;
  nid?: string; cite?: string; targetPrice?: number | null; opinion?: string | null; excerpt?: string; hasPdf?: boolean }
export interface EvalIssue { id: string; title: string; reports: string[]; cites?: string[] }
export interface EvalMatch { questionId: string; question: string; issueId: string | null; verdict: "hit" | "off"; reason: string }
export interface EvalMissed { issueId: string; kind: "no_evidence" | "not_asked"; claims: string[]; reason: string }
export interface EvalCheck { tag: string; name: string; period: string; value: number; actual: number; diff: number; ok: boolean;
  assumptionId?: string; actualPeriod?: string; unit?: string; cite?: string; actualCite?: string }
export interface Evaluation {
  target: { label: string; quarter?: string; company?: string; from?: string; to?: string; asOfDate?: string };
  issueBasis: "report" | "self" | null; summary: string;
  reports: EvalReport[]; issues: EvalIssue[]; matches: EvalMatch[]; missed: EvalMissed[]; checks: EvalCheck[];
  precision: number | null; recall: number | null; warnings: string[]; evaluatedAt?: string;
}
// 분석 세션: 분석하기를 누를 때마다 하나씩 쌓임. 평가는 다음 분기 자료가 들어온 뒤 붙음
// base: 업데이트로 만든 버전이면 처음 세션의 ID (같은 세션의 버전끼리 묶음). 결과는 고치지 않고 버전으로 쌓는다
// by: 분석을 만든 사람(서버 모드, 캔버스 권한자 모두 보므로 표시). 브라우저에서 만든 세션은 없음
// userInput: 이번 실행의 검토 기준(서버 분석 모드, #220). 비웠거나 로컬 목업이면 없음
export interface Session { id: string; serverId?: string; asOfDate?: string; base?: string; at: string; sig: string; cards: number; quarter: string; review: Review;
  report?: AnalystReport; questions: Question[] | null; assume: Assumption[]; eval: Evaluation | null; missingInputs?: string[]; by?: string; userInput?: string }

const DEMO_QUARTER = quarterIndex("1Q26");
const CUR = /^당분기|^제 10 기 1분기/;  // 1Q26 공시 데이터의 상대 기간 표기
const num = (v: number) => v.toLocaleString("ko-KR", { maximumFractionDigits: 1 });
const pctTxt = (a: number, b: number) => `${b >= a ? "+" : ""}${((b - a) / Math.abs(a) * 100).toFixed(1)}%`;
// 정리 글의 IR · AR 절: 개수와 본문이 같은 분류를 쓴다. 공시 원문·잠정실적은 자료 검색·왼쪽 패널처럼 이 절에
const IRAR_KINDS: Doc["kind"][] = ["ir", "prelim", "ar", "dart"];
const SRC_OF: Record<Doc["kind"], string> = { dart: "공시", ir: "IR", prelim: "IR", ar: "AR", news: "뉴스", internal: "사내" };

export interface NoteInput { canvas: string; quarter: string; cards: Card[]; links: Link[]; memos: MemoCard[]; notes: Note[]; sessionId: string;
  title: (id: string) => string }

// ---------- 메모 분류: 문장마다 지시 · 근거 · 의견 ----------
const ORDER = /(할 것|말 것|쓸 것|넣을 것|뺄 것|해\s?줘|해\s?주세요|하세요|하자|바람|필요|보강|확인할|정리할|강조할|반영할|구분할)[.!]?$/;
const FACT = /-?\d[\d,]*(\.\d+)?\s*(조원|억원|십억원|백만원|원|억|조|%|장|건|명)|공시|사업보고서|IR|리포트|기사|에 따르면|발표/;
export function classify(text: string): MemoKind { const t = text.trim(); return ORDER.test(t) ? "지시" : FACT.test(t) ? "근거" : "의견"; }
const sentences = (t: string) => t.split(/(?<=[.!?。])\s+|\n+/).map((x) => x.trim()).filter(Boolean);
const tagsOf = (t: string) => [...new Set(t.replace(/[.,·()]/g, " ").split(/\s+/).filter((w) => w.length >= 2).flatMap((w) => [...tagsFor(w.replace(/(은|는|이|가|을|를|의|에|와|과|도|로|부터|까지)$/, ""))]))];

// ---------- 캔버스 정리 글 (검토 화면 아래 접기 섹션, 복사 · Markdown) ----------
export async function contextNote(x: NoteInput): Promise<string> {
  const cutoff = quarterIndex(x.quarter);
  const hint = (id: string) => x.notes.filter((n) => n.kind === "card" && n.cardId === id).map((n) => `  - 메모: ${n.text}`);
  const by = (k: Card["kind"]) => x.cards.filter((c) => c.kind === k);
  const docs = by("doc").flatMap((c) => { const d = c.kind === "doc" ? api.docs.get(c.docId) : undefined; return d && withinQuarter(d.date, cutoff) ? [{ c, d }] : []; });
  const count = [["공시 표", by("table").length], ["대시보드", by("dash").length], ["IR·AR", docs.filter(({ d }) => IRAR_KINDS.includes(d.kind)).length],
    ["뉴스", docs.filter(({ d }) => d.kind === "news").length], ["사내 자료", docs.filter(({ d }) => d.kind === "internal").length], ["비교", by("compare").length], ["메모", x.notes.length]]
    .filter(([, n]) => n).map(([l, n]) => `${l} ${n}`).join(", ");
  const out: string[] = [`# ${x.canvas} 캔버스 정리`, "",
    `기준 시점 ${x.quarter}. 카드 ${x.cards.length}장(${count || "없음"}), 연결 ${x.links.length}개.`,
    "이 글은 캔버스의 카드 · 연결 · 메모를 글로 옮긴 컨텍스트입니다. 숫자는 카드 값을 그대로 옮겼고, [ ] 안은 근거 ID입니다."];
  const sec = (title: string, body: string[]) => { if (body.length) out.push("", `## ${title}`, ...body); };

  const tb: string[] = [];
  const eligibleTables = new Set<string>();
  for (const c of by("table")) {
    if (c.kind !== "table") continue;
    const t = await api.table(c.tableId), col = c.vcol, k = UNIT_TO_BIL[t.unit] ?? 1;
    if (!tableColumnWithinQuarter(t, col, cutoff)) continue;
    eligibleTables.add(c.id);
    tb.push("", `### ${t.company} ${t.title} (${[t.basis, t.cols[col]].filter(Boolean).join(", ")}, 단위 ${t.unit})`);
    for (const r of c.rows) {
      const row = t.rows[r]; if (!row) continue;
      const key = `${r},${col}`, edited = key in c.edits, v = edited ? c.edits[key] : row.values[col];
      if (v == null && !edited) continue;  // 값 없는 머리 행(부채 · 자본 등)은 건너뜀
      tb.push(`- ${row.label}: ${v == null ? "값 없음" : `${num(v)}${t.unit}${t.unit !== "십억원" ? ` (${num(v * k)}십억원)` : ""}`}${edited ? ", 사용자 수정값" : ""} [${t.table_id}#r${r}c${col}]`);
    }
    tb.push(...hint(c.id));
  }
  sec("공시 재무", tb);

  const db: string[] = [];
  for (const c of by("dash")) {
    const p = c.kind === "dash" ? panelOf(c.panel) : undefined; if (!p) continue;
    const t = tableOf(p), cols = dashPanelColumns(p.id, t, cutoff);
    if (!cols.length) continue;
    const hideInsight = !!p.insight && !withinQuarter("2025", cutoff);
    const title = cols.length < t.cols.length ? p.title.replace(/ \([^)]*\)$/, "") : p.title;
    db.push("", hideInsight ? `### ${p.sub}` : `### ${title}${p.sub ? ` (${p.sub})` : ""}`);
    for (const r of t.rows.slice(0, 12)) for (const i of dashColumns(t, r, cols)) {
      const v = r.v[i], unit = t.metrics?.[i].unit ?? r.unit ?? t.unit;
      if (v == null) continue;
      const label = t.metrics ? `${r.n} ${t.cols[i]}` : r.n;
      db.push(`- ${label}: ${typeof v === "number" ? num(v) + unit : v}${t.cols.length > 1 ? ` (${dashPeriod(t, i)})` : ""} [${dashCite(p.id, r.n, t.cols[i])}]`);
    }
    db.push(...hint(c.id));
  }
  sec("DART 대시보드", db);

  const cb: string[] = [];
  for (const c of by("compare")) {
    if (c.kind !== "compare" || c.sources.some((id) => !eligibleTables.has(id))) continue;
    try {
      const r = await api.compare(x.sessionId, c.id);
      cb.push("", `### 계정 대응 비교 (${r.groups.map((g) => g.company).join(" · ")})`);
      for (const l of r.lines) cb.push(`- ${l.label}: ${l.values.map((ps, i) => `${r.groups[i].company} ${ps ? num(ps.reduce((a, p) => a + (p.value_bil ?? 0), 0)) : "—"}`).join(" / ")}십억원${l.confirmed ? " (사용자 확인)" : l.why === "계정 사전" ? " (계정명이 달라 계정 사전으로 맞춤)" : ""}`);
      if (r.unmatched.length) cb.push(`- 대응 없음: ${r.unmatched.map((l) => l.label).join(", ")}`);
      cb.push(...hint(c.id));
    } catch { /* 비교 원본이 지워진 카드 */ }
  }
  sec("계정 대응 비교", cb);

  const docSec = (title: string, kinds: string[]) => sec(title, docs.filter(({ d }) => kinds.includes(d.kind)).flatMap(({ c, d }) => [
    "", `### ${docTitle(d)} (${d.publisher}, ${d.date})`,
    ...(d.summary && d.summary !== d.title ? [`${d.summary} [doc:${d.id}]`] : [`${d.title} [doc:${d.id}]`]),
    ...d.figures.flatMap((f, i) => withinQuarter(f.period, cutoff) ? [`- ${f.label}: ${num(f.value)}${f.unit} (${f.period}) [doc:${d.id}#f${i}]`] : []), ...hint(c.id)]));
  docSec("IR · AR", IRAR_KINDS); docSec("뉴스", ["news"]); docSec("사내 자료", ["internal"]);

  sec("카드 사이 연결", x.links.map((l) => { const n = x.notes.find((y) => y.linkId === l.id);
    return `- ${x.title(l.source)} — ${x.title(l.target)}${n ? `. 메모: ${n.text}` : ""}`; }));
  sec("메모 카드", x.notes.filter((n) => n.kind === "memo").map((n) => `- ${n.author}: ${n.text} (연결: ${n.where})`));
  return out.join("\n") + "\n";
}

// ---------- 검토 ----------
export interface ReviewInput extends NoteInput { ev: Evidence[]; tags: Record<string, string[]> }
export async function review(a: Analysis, x: ReviewInput): Promise<Review> {
  const cutoff = quarterIndex(x.quarter);
  const name = (t: string) => a.tag_names[t] ?? t;
  const linked = (id: string) => new Set(x.links.filter((l) => l.source === id || l.target === id).map((l) => l.source === id ? l.target : l.source));

  // 1. 메모 분류 (문장 단위)
  const memos: MemoLine[] = x.notes.flatMap((n) => sentences(n.text).map((t, i) => ({ key: `${n.key}.${i}`, kind: classify(t), text: t,
    where: n.kind === "card" ? `카드 메모 · ${n.where}` : n.kind === "link" ? `선 메모 · ${n.where}` : `메모 카드 · ${n.author}`, author: n.author, cardId: n.cardId, linkId: n.linkId })));

  // 2. 주장: 의견 메모 문장 + 문서 카드 요약
  const claims: Claim[] = [];
  const judge = (c: Omit<Claim, "verdict" | "evidence" | "need">, near: Set<string>, ownSource?: string): Claim => {
    // 근거: 주장과 같은 개념(태그)의 줄. 태그가 없으면 이어진 카드의 줄. 주장 회사가 있으면 그 회사(SKB는 SKT 연결에 포함) 값만
    const coOk = (co: string) => !c.company || co === c.company || (c.company === "SKB" && co === "SKT") || /3사|업계/.test(co);
    const es = x.ev.filter((e) => e.card_id !== c.cardId && (c.tags.length ? c.tags.includes(e.tag) : near.has(e.card_id)) && coOk(e.company));
    const uniq = [...new Map(es.map((e) => [e.cite, e])).values()];
    // 근거 하나하나 평가: 주장과 어떻게 맞닿는지 (코드 규칙. LLM으로 바꿔도 같은 자리)
    const fit = (e: Evidence): [string, boolean] => e.edited ? ["사용자 수정값이라 원본 대조 필요", false]
      : e.value == null ? ["정성 근거 (숫자 없음)", false]
      : c.company && e.company !== c.company && !(c.company === "SKB" && e.company === "SKT") ? ["다른 회사 값", false]
      : !c.company && e.company !== a.focus ? [`${e.company} 비교 값 (주장 대상과 다름)`, false]
      : c.tags.includes(e.tag) && near.has(e.card_id) ? ["같은 계정 · 연결된 카드, 직접 근거", true]
      : c.tags.includes(e.tag) ? ["같은 계정의 공시 값, 직접 근거", true]
      : ["연결된 카드의 값, 간접 근거", false];
    // 판정은 근거별 평가에서 "직접 근거"로 본 것만 셈: 직접 근거인 공시 숫자 + 다른 출처가 함께 있으면 충분, 직접 근거만 있거나 간접 · 비교 값뿐이면 보통, 없으면 부족
    const direct = uniq.filter((e) => fit(e)[1]);
    const kinds = new Set([...direct.map((e) => e.source), ...uniq.filter((e) => e.source !== "공시").map((e) => e.source), ...(ownSource ? [ownSource] : [])]);
    const verdict: Verdict = direct.some((e) => e.source === "공시") && kinds.size >= 2 ? "충분" : direct.length || uniq.some((e) => e.value != null) ? "보통" : "부족";
    const need = verdict === "충분" ? undefined : !c.tags.length && !near.size ? "이 주장과 이어진 카드가 없습니다. 근거가 되는 카드를 선으로 이으세요."
      : verdict === "부족" ? `${c.tags.map(name).join(" · ") || "관련 계정"} 공시 표나 IR 수치를 캔버스에 올리세요.`
      : "공시 숫자와 다른 출처(IR · 뉴스 · 사내 자료)를 하나 더 이으면 근거가 충분해집니다.";
    return { ...c, verdict, need, evidence: uniq.slice(0, 4).map((e) => { const [f, ok] = fit(e);
      return { cite: e.cite, label: `${e.company} ${e.label}${e.value != null ? ` ${num(e.value)}${e.unit}` : ""}`, source: e.source, fit: f, ok }; }) };
  };
  for (const m of memos.filter((m) => m.kind === "의견")) {
    const near = m.cardId ? linked(m.cardId) : new Set<string>();
    if (m.linkId) { const l = x.links.find((y) => y.id === m.linkId); if (l) { near.add(l.source); near.add(l.target); } }
    if (m.cardId && !x.cards.find((c) => c.id === m.cardId && c.kind === "memo")) near.add(m.cardId);
    const own = tagsOf(m.text), tags = own.length ? own : [...new Set([...near].flatMap((id) => x.tags[id] ?? []))];
    const company = COMPANIES4.find(([, re]) => re.test(m.text))?.[0];
    claims.push(judge({ id: m.key, text: m.text, from: `사용자 주장${m.author ? ` · ${m.author}` : ""}`, source: "사용자 주장", cardId: m.cardId, tags, company }, near));
  }
  for (const c of x.cards) {
    if (c.kind !== "doc") continue;
    const d = api.docs.get(c.docId); if (!d || !withinQuarter(d.date, cutoff)) continue;
    const summary = d.summary?.trim(), titleOnly = !summary || summary === d.title.trim();
    if (titleOnly && d.kind !== "news") continue;
    const s = sentences(titleOnly ? d.title : summary)[0];
    if (!s) continue;
    claims.push(judge({ id: "doc:" + c.id, text: s, from: `${SRC_OF[d.kind]}${titleOnly ? " 제목" : ""} · ${docTitle(d)}`, source: SRC_OF[d.kind], cardId: c.id, tags: d.tags.filter((t) => tagsOf(s).includes(t)).length ? d.tags.filter((t) => tagsOf(s).includes(t)) : d.tags,
      company: /3사|업계/.test(d.company) ? undefined : d.company }, linked(c.id), SRC_OF[d.kind]));
  }
  const cnt = (v: Verdict) => claims.filter((c) => c.verdict === v).length;
  const overall = { verdict: (cnt("부족") ? "부족" : cnt("보통") ? "보통" : "충분") as Verdict,
    text: claims.length ? `주장 ${claims.length}개 중 근거 충분 ${cnt("충분")}, 보통 ${cnt("보통")}, 부족 ${cnt("부족")}.${cnt("부족") ? " 부족한 주장부터 근거를 보강하세요." : cnt("보통") ? " 숫자 근거는 있으나 출처가 한 종류인 주장이 있습니다." : " 모든 주장에 공시 숫자와 다른 출처가 함께 있습니다."}`
      : "검토할 주장이 없습니다. 의견 메모나 IR · 뉴스 카드를 올리면 주장으로 검토합니다." };

  // 3. 점검 지적 (캔버스 카드 박스)
  const findings: Finding[] = [];
  for (const c of claims) if (c.verdict === "부족" && c.cardId) findings.push({ cardId: c.cardId, level: "bad", text: "근거 부족", ref: c.id });
  for (const c of x.cards) {
    if (c.kind === "compare" || c.kind === "chart") {
      try { const r = await api.compare(x.sessionId, c.id);
        if (r.warnings.some((w) => /연결과 별도/.test(w))) findings.push({ cardId: c.id, level: "warn", text: "연결 · 별도 기준이 섞임", ref: "check" });
        if (r.warnings.some((w) => /단위가 다른/.test(w))) findings.push({ cardId: c.id, level: "warn", text: "단위가 다른 표를 환산함", ref: "check" });
      } catch { /* 원본이 지워짐 */ }
    }
    if (c.kind === "table" && Object.keys(c.edits).length) findings.push({ cardId: c.id, level: "warn", text: `사용자 수정값 ${Object.keys(c.edits).length}개`, ref: "check" });
    const inCmp = x.cards.some((k) => (k.kind === "compare" || k.kind === "chart") && (k.sources.includes(c.id) || k.id === c.id));
    if (!linked(c.id).size && !inCmp) findings.push({ cardId: c.id, level: "warn", text: "다른 카드와 연결 없음", ref: "check" });
  }

  // 4. AI 인사이트: 연간 인사이트 + 카드 값 변화(코드 계산)
  const tags = new Set(Object.values(x.tags).flat());
  const insights: InsightItem[] = [];
  const ANN: Record<string, string> = { ins_op: "opi", ins_capex: "capex" };
  const hasDash = x.cards.some((c) => c.kind === "dash");
  for (const i of ANNUAL_INSIGHTS) {
    if (!withinQuarter("2025", cutoff) || !(hasDash || tags.has(ANN[i.id]))) continue;
    const title = annualInsightTitle(i.id, FILING_SYNC_MODE === "server");
    if (title) insights.push({ id: i.id, title, ai: "", news: [], facts: [{ text: i.ft }] });
  }
  const moves: { text: string; cite: string; d: number }[] = [];
  for (const c of x.cards) {
    if (c.kind !== "table" || c.cols.length < 2) continue;
    let t;
    try { t = api.tableInfo(c.tableId); } catch { continue; }
    const other = c.cols.find((k) => k !== c.vcol)!;
    if (!tableColumnWithinQuarter(t, c.vcol, cutoff) || !tableColumnWithinQuarter(t, other, cutoff)) continue;
    for (const r of c.rows) {
      const row = t.rows[r], cur = row?.values[c.vcol], prv = row?.values[other];
      if (cur == null || prv == null || !prv || !(x.tags[c.id] ?? []).length) continue;
      moves.push({ text: `${t.company} ${row.label}: ${t.cols[other]} ${num(prv * UNIT_TO_BIL[t.unit])} → ${t.cols[c.vcol]} ${num(cur * UNIT_TO_BIL[t.unit])}십억원 (${pctTxt(prv, cur)})`,
        cite: `${t.table_id}#r${r}c${c.vcol}`, d: Math.abs((cur - prv) / prv) });
    }
  }
  if (moves.length) insights.unshift({ id: "moves", title: "캔버스 표에서 크게 움직인 계정", news: [],
    ai: "변화율이 큰 계정부터 보여 줍니다. 비율은 카드 값으로 코드에서 계산했고, 원인 해석은 이어진 IR · 뉴스 카드와 함께 확인해야 합니다.",
    facts: moves.sort((p, q) => q.d - p.d).slice(0, 5).map(({ text, cite }) => ({ text, cite })) });

  return { memos, claims, overall, findings, insights, note: await contextNote(x) };
}

export function questions(a: Analysis, ev: Evidence[]): Question[] {
  const tags = new Set(ev.map((e) => e.tag));
  return a.questions.filter((q) => q.tags.some((t) => tags.has(t)))
    .map((q) => ({ ...q, cite: [...new Set(ev.filter((e) => q.tags.includes(e.tag)).map((e) => e.cite))].slice(0, 3) }))
    .sort((x, y) => +(y.level === "높음") - +(x.level === "높음"));
}

// 질문 컨텍스트: 근거 충분 판정을 받은 주장이 쓴 근거만 넘긴다 (근거 없는 주장으로 질문을 만들지 않음)
export function askContext(r: Review, ev: Evidence[]): Evidence[] {
  const ok = new Set(r.claims.filter((c) => c.verdict === "충분").flatMap((c) => c.evidence.map((e) => e.cite)));
  return ev.filter((e) => ok.has(e.cite));
}

export const topicName = (a: Analysis, q: Question) => a.tag_names[q.tags?.[0] ?? ""] ?? q.topic;
/** 정식 스키마("[doc:41]")와 로컬 목업("doc:41") 근거 ID에서 바깥 대괄호를 벗긴다. */
export const stripCiteBrackets = (cite: string) => cite.trim().replace(/^\[+/, "").replace(/\]+$/, "");
/**
 * 근거 ID 하나를 출처 태그용 근거로(#743, 이름 규칙은 요약 카드의 shortCiteName). 주장 근거의 이름 · 출처가 먼저이고,
 * 없으면 표 · 문서 · 대시보드 정보로 짓는다. 표가 캐시에 없으면 같은 접수번호로 회사를 찾고, 그래도 모르면 출처만("공시") 남는다.
 */
export function sessionCiteOf(r: Pick<Review, "claims"> | null | undefined): (cite: string) => SummaryCite {
  const known = new Map((r?.claims ?? []).flatMap((c) => c.evidence).map((e) => [stripCiteBrackets(e.cite), e]));
  // 표가 캐시에 없으면(서버 공시 모드) 같은 접수번호의 주장 근거 · 공시 원문 문서에서 회사를 찾는다. 같은 공시는 같은 회사다
  const rceptOf = (id: string) => id.split("#")[0].split(":")[0];
  const companyOfRcept = (rcept: string): string | null =>
    [...known].find(([id]) => rceptOf(id) === rcept && !/^(dash|doc|news)$/.test(rcept))?.[1].label.split(" ")[0]
    ?? [...api.docs.values()].find((d) => docRceptNo(d) === rcept)?.company ?? null;
  return (cite) => {
    const id = stripCiteBrackets(cite), k = known.get(id);
    if (k) return { cite, label: k.label, source: k.source };
    if (id.startsWith("dash:")) return { cite, label: panelOf(parseDashCite(id)?.panel ?? "")?.title ?? null, source: "대시보드" };
    const ref = parseDocCite(id), d = ref && api.docs.get(ref.docId);
    if (ref) return { cite, label: d ? (docTitle(d).startsWith(d.company) ? docTitle(d) : `${d.company} ${docTitle(d)}`) : null, source: d ? KIND_LABEL[d.kind] : "문서" };
    try { const t = api.tableInfo(id.split("#")[0]); return { cite, label: `${t.company} ${t.title}`, source: "공시" }; }
    catch {
      // 회사를 끝내 모르면 보이는 이름은 "공시"로 두고, 툴팁 · 접근 이름은 근거 ID로 구별하며 다른 근거와 합치지 않는다
      const co = companyOfRcept(rceptOf(id));
      return co ? { cite, label: co, source: "공시" } : { cite, label: id, source: "공시", solo: true };
    }
  };
}
const MISSING_LABEL: Record<string, string> = {
  price: "주가", market_price: "주가", prev_report: "직전 리포트", prior_report: "직전 리포트",
  preliminary: "잠정실적", consensus: "컨센서스",
};
export const formatMissingInputs = (xs?: string[]) =>
  [...new Set((xs ?? []).map((x) => x.trim()).filter(Boolean).map((x) => MISSING_LABEL[x] ?? x))].join(" · ");

export interface NormalizedPrediction {
  report?: AnalystReport;
  questions: Question[];
  assumptions?: Assumption[];
  missingInputs?: string[];
}

/** 정식 PREDICTION 결과 스키마(docs/ai/api-spec.md 2.5)를 검증 · 정규화한다. */
export function normalizePredictionResult(raw: unknown): NormalizedPrediction {
  if (!raw || typeof raw !== "object") throw new Error("예측 응답 형식이 올바르지 않습니다.");
  const obj = raw as Record<string, unknown>;
  if (!Array.isArray(obj.questions)) throw new Error("예측 응답에 예상 질문 목록이 없습니다.");

  const toStringList = (v: unknown) =>
    Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && x.trim().length > 0).map((x) => x.trim()) : [];

  const questions: Question[] = obj.questions.flatMap((item) => {
    if (!item || typeof item !== "object") return [];
    const q = item as Record<string, unknown>;
    const text = typeof q.q === "string" ? q.q.trim() : "";
    if (!text) return [];
    const tags = toStringList(q.tags);
    return [{
      topic: typeof q.topic === "string" && q.topic.trim() ? q.topic.trim() : "주요 쟁점",
      q: text,
      why: typeof q.why === "string" ? q.why.trim() : "",
      level: q.level === "높음" ? "높음" : "보통",
      cite: toStringList(q.cite),
      ...(tags.length ? { tags } : {}),
    }];
  });

  let report: AnalystReport | undefined;
  if (obj.report && typeof obj.report === "object") {
    const rep = obj.report as Record<string, unknown>;
    const rawSections = Array.isArray(rep.sections) ? rep.sections : [];
    const sections: AnalystReportSection[] = rawSections.flatMap((sec) => {
      if (!sec || typeof sec !== "object") return [];
      const s = sec as Record<string, unknown>;
      const heading = typeof s.heading === "string" ? s.heading.trim() : "";
      const body = typeof s.body === "string" ? s.body.trim() : "";
      if (!heading && !body) return [];
      return [{ heading: heading || "쟁점", body, cite: toStringList(s.cite) }];
    });
    report = {
      title: typeof rep.title === "string" ? rep.title.trim() : "",
      summary: typeof rep.summary === "string" ? rep.summary.trim() : "",
      sections,
    };
  }

  let assumptions: Assumption[] | undefined;
  if (Array.isArray(obj.assumptions)) {
    assumptions = obj.assumptions.flatMap((item) => {
      if (!item || typeof item !== "object") return [];
      const a = item as Record<string, unknown>;
      const val = typeof a.value === "number"
        ? a.value
        : typeof a.value === "string" && a.value.trim() !== ""
          ? Number(a.value)
          : NaN;
      if (!Number.isFinite(val)) return [];
      const cite = typeof a.cite === "string" ? a.cite.trim() : "";
      const name = typeof a.name === "string" ? a.name.trim() : "";
      const tag = typeof a.tag === "string" ? a.tag.trim() : "";
      const period = typeof a.period === "string" ? a.period.trim() : "";
      if (!name || !cite) return [];
      return [{
        tag: tag || name,
        name,
        value: val,
        cite,
        period,
        ...(typeof a.publishedDate === "string" && a.publishedDate.trim() ? { publishedDate: a.publishedDate.trim() } : {}),
      }];
    });
  }

  const meta = obj.meta && typeof obj.meta === "object" ? obj.meta as Record<string, unknown> : null;
  const signals = meta?.signals && typeof meta.signals === "object" ? meta.signals as Record<string, unknown> : null;
  const missing = toStringList(signals?.missingInputs ?? meta?.missingInputs);

  return {
    report,
    questions,
    assumptions,
    missingInputs: missing.length ? missing : undefined,
  };
}

function assumeTableMd(assume: Assumption[], tags: (cites: string[]) => string): string[] {
  if (!assume.length) return [];
  return [
    "### 기준 재무 요약", "",
    "| 항목 | 기준 분기 | 공시 값 (십억원) | 근거 |",
    "|---|---:|---:|---|",
    ...assume.map((x) => `| ${x.name} | ${x.period} | ${Number.isFinite(x.value) ? num(x.value) : "—"} | ${tags([x.cite])} |`),
    "",
  ];
}

/** 예상 질문 표시 순서: 중요도 높음을 앞으로(같은 중요도는 원래 순서). 화면과 Markdown의 Q 번호를 맞춘다. */
export const sortQuestions = (qs: Question[]) => [...qs].sort((x, y) => +(y.level === "높음") - +(x.level === "높음"));

// 다음 분기 가정: 주 대상 회사의 기준 분기 공시 원본값을 그대로 이어 간다고 두고 평가에서 실제 실적과 대조
// 대상 계정은 analysis 양식들의 assume 태그 합집합. 사용자 수정값과 다른 기간 열(예: 전년 동기)은 쓰지 않음
export function assumptions(a: Analysis, ev: Evidence[]): Assumption[] {
  const tags = [...new Set(a.deliverables.flatMap((d) => d.assume))];
  return tags.flatMap((tag) => {
    const e = ev.find((x) => x.tag === tag && x.company === a.focus && x.source === "공시" && x.value != null && !x.edited
      && (quarterIndex(x.period) === DEMO_QUARTER || CUR.test(x.period)));
    return e ? [{ tag, name: a.tag_names[tag] ?? tag, value: e.value!, cite: e.cite, period: e.period }] : [];
  });
}

// 다음 분기 평가(데모): 질문은 리포트 쟁점과 같은 주제면 적중, 가정은 실제 실적과 차이율로 판정. 결과 모양은 서버 평가와 같다
export function evaluate(a: Analysis, qs: Question[], assume: Assumption[]): Evaluation {
  const nq = a.next_quarter, qTopics = new Set(qs.map((q) => q.topic));
  const reports: EvalReport[] = nq.issues.map((x, k) => ({ id: `r${k + 1}`, broker: x.publisher, publishedDate: nq.date, title: x.title, url: x.url }));
  const issues: EvalIssue[] = nq.issues.map((x, k) => ({ id: x.id, title: x.title, reports: [`r${k + 1}`] }));
  const matches: EvalMatch[] = qs.map((q, k) => {
    const hit = nq.issues.find((x) => x.topic === q.topic);
    return { questionId: `q${k + 1}`, question: q.q, issueId: hit?.id ?? null, verdict: hit ? "hit" : "off", reason: "" };
  });
  const missed: EvalMissed[] = nq.issues.filter((x) => !qTopics.has(x.topic))
    .map((x) => ({ issueId: x.id, kind: "no_evidence", claims: [], reason: "캔버스에 관련 근거가 없음" }));
  const pct = (x: number, n: number) => (n ? Math.round((x / n) * 100) : null);
  const checks: EvalCheck[] = assume.filter((x) => nq.actuals[x.tag] != null).map((x) => {
    const actual = nq.actuals[x.tag], diff = ((x.value - actual) / actual) * 100;
    return { tag: x.tag, name: x.name, period: x.period, value: x.value, cite: x.cite, actual, diff, ok: Math.abs(diff) <= 5 };
  });
  const hits = matches.filter((m) => m.verdict === "hit").length;
  return { target: { label: nq.label, company: nq.company }, issueBasis: "report", summary: "", reports, issues, matches, missed, checks,
    precision: pct(hits, qs.length), recall: pct(nq.issues.length - missed.length, nq.issues.length), warnings: [] };
}

const str = (x: unknown) => (typeof x === "string" ? x : x == null ? "" : String(x));
const arr = (x: unknown): Record<string, unknown>[] => (Array.isArray(x) ? x.filter((y) => y && typeof y === "object") : []);
const numOrNull = (x: unknown) => (typeof x === "number" && Number.isFinite(x) ? x : null);

/** 서버·저장소의 평가 결과를 화면 모양으로 맞춘다. 질문별 판정(matches)이 없는 예전 모양이면 평가 전으로 본다. */
export function normalizeEvaluation(raw: unknown): Evaluation | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (!Array.isArray(r.matches)) return null;
  const t = (r.target && typeof r.target === "object" ? r.target : {}) as Record<string, unknown>;
  const meta = (r.meta && typeof r.meta === "object" ? r.meta : {}) as Record<string, unknown>;
  const basis = r.issueBasis === "report" || r.issueBasis === "self" ? r.issueBasis : null;
  return {
    target: { label: str(t.label), quarter: str(t.quarter) || undefined, company: str(t.company) || undefined,
      from: str(t.from) || undefined, to: str(t.to) || undefined, asOfDate: str(t.asOfDate) || undefined },
    issueBasis: basis, summary: str(r.summary),
    reports: arr(r.reports).map((x) => ({ id: str(x.id), broker: str(x.broker) || "증권사 미상", publishedDate: str(x.publishedDate),
      title: str(x.title), url: str(x.url), nid: str(x.nid) || undefined, cite: str(x.cite) || undefined,
      targetPrice: numOrNull(x.targetPrice), opinion: str(x.opinion) || null, excerpt: str(x.excerpt) || undefined, hasPdf: x.hasPdf === true })),
    issues: arr(r.issues).map((x) => ({ id: str(x.id), title: str(x.title), reports: Array.isArray(x.reports) ? x.reports.map(str) : [],
      cites: Array.isArray(x.cites) ? x.cites.map(str) : undefined })),
    matches: arr(r.matches).map((x) => ({ questionId: str(x.questionId), question: str(x.question), issueId: str(x.issueId) || null,
      verdict: x.verdict === "hit" && x.issueId ? "hit" : "off", reason: str(x.reason) })),
    missed: arr(r.missed).map((x) => ({ issueId: str(x.issueId), kind: x.kind === "not_asked" ? "not_asked" : "no_evidence",
      claims: Array.isArray(x.claims) ? x.claims.map(str) : [], reason: str(x.reason) })),
    checks: arr(r.checks).flatMap((x) => {
      const value = numOrNull(x.value), actual = numOrNull(x.actual), diff = numOrNull(x.diff);
      return value == null || actual == null || diff == null ? [] : [{ tag: str(x.tag), name: str(x.name) || str(x.tag), period: str(x.period),
        value, actual, diff, ok: x.ok === true, assumptionId: str(x.assumptionId) || undefined, actualPeriod: str(x.actualPeriod) || undefined,
        unit: str(x.unit) || undefined, cite: str(x.cite) || undefined, actualCite: str(x.actualCite) || undefined }];
    }),
    precision: numOrNull(r.precision), recall: numOrNull(r.recall), evaluatedAt: str(r.evaluatedAt) || undefined,
    warnings: Array.isArray(r.warnings) ? r.warnings.map(str) : Array.isArray(meta.warnings) ? meta.warnings.map(str) : [],
  };
}

export const MISSED_KIND: Record<EvalMissed["kind"], string> = { no_evidence: "캔버스에 관련 근거가 없음", not_asked: "근거는 있었지만 질문하지 않음" };

/** 평가 총평. 서버가 준 문장이 없으면 판정 수로 만든다. */
export function evalSummary(e: Evaluation): string {
  if (e.summary.trim()) return e.summary.trim();
  if (!e.issueBasis) return "평가 기간에 발행된 애널리스트 리포트가 없어 질문 대조를 하지 않았어요.";
  const hits = e.matches.filter((m) => m.verdict === "hit").length;
  return `예상 질문 ${e.matches.length}개 중 ${hits}개를 맞혔고 ${e.matches.length - hits}개는 리포트에서 다루지 않았어요. `
    + `리포트 쟁점 ${e.issues.length}개 중 ${e.missed.length}개는 예측하지 못했어요.`;
}

/** 쟁점의 출처 리포트들("증권사 · 발행일"). */
export function issueReports(e: Evaluation, issueId: string | null): EvalReport[] {
  const issue = e.issues.find((x) => x.id === issueId);
  return issue ? issue.reports.flatMap((id) => e.reports.filter((r) => r.id === id)) : [];
}

// ponytail: 판정 규칙 확인용 자체 점검. 브라우저 콘솔에서 window.__aiSelfCheck() 로 실행
export function selfCheck(a: Analysis) {
  const ev: Evidence[] = [{ tag: "da", company: a.focus, label: "감가상각비", value: 590.7, unit: "십억원", period: "1Q26", cite: "x#r5c1", card_id: "c1", source: "공시" }];
  const qs = questions(a, ev), as = assumptions(a, ev), r = evaluate(a, qs, as);
  console.assert(qs.length === 1 && qs[0].topic === "da_trend", "질문: da 태그는 da_trend 하나");
  console.assert(r.precision === 0 && (r.recall ?? 0) === 0, "평가: da_trend는 2Q 쟁점에 없음");
  console.assert(as.length === 1 && r.checks.length === (a.next_quarter.actuals.da != null ? 1 : 0), "가정: da 하나");
  console.assert(assumptions(a, [{ ...ev[0], edited: true }]).length === 0, "가정: 사용자 수정값 제외");
  console.assert(assumptions(a, [{ ...ev[0], period: "1Q25" }]).length === 0, "가정: 기준 분기 열만");
  console.assert(classify("이 근거로 반박 문단을 쓸 것") === "지시" && classify("1분기 CapEx 3,120억원") === "근거" && classify("AI DC 투자가 늦어질 듯") === "의견", "메모 분류");
  console.assert(checkUpload("a.exe", "SKT").code === "FORMAT_MISMATCH" && checkUpload("삼성전자 계획.txt", "반도체").code === "COMPANY_MISMATCH"
    && checkUpload("SKT 설비.txt", "설비투자").code === null && checkUpload("SKB 망.md", "").code === "FORMAT_MISMATCH", "업로드 검증");
  return "ok";
}

// ---------- 내보내기 ----------
// 프롬프트로 추출: 캔버스에서 나온 주장과 근거(컨텍스트)를 정리해 LLM에게 검증을 물어볼 수 있는 프롬프트
export function claimPrompt(a: Analysis, r: Review, canvas: string, quarter: string) {
  const L: string[] = [
    `당신은 ${a.focus} 재무기획 담당자의 근거 검토를 돕는 애널리스트입니다. 아래는 '${canvas}' 캔버스(기준 시점 ${quarter})에서 나온 주장과, 각 주장에 연결된 근거입니다.`,
    "", "## 규칙",
    "- 아래 컨텍스트에 있는 숫자만 쓰고, 없는 숫자는 만들지 마세요.",
    "- 숫자를 인용할 때는 [ ] 안의 근거 ID를 함께 적으세요.",
    `- 기준 시점(${quarter}) 이후 자료는 쓰지 마세요.`,
    "", "## 주장과 근거"];
  if (!r.claims.length) L.push("- (주장 없음)");
  r.claims.forEach((c, i) => {
    L.push("", `${i + 1}. "${c.text}" (출처: ${c.from}, 현재 판정: 근거 ${c.verdict})`);
    for (const e of c.evidence) L.push(`   - 근거: ${e.label} (${e.source}) [${e.cite}]`);
    if (!c.evidence.length) L.push("   - 근거: 캔버스에 없음");
  });
  const orders = r.memos.filter((m) => m.kind === "지시");
  if (orders.length) L.push("", "## 작성자 지시", ...orders.map((m) => `- ${m.text} (${m.where})`));
  L.push("", "## 캔버스 컨텍스트", "", r.note.trim(), "", "## 요청",
    "1. 각 주장이 위 근거로 뒷받침되는지 '충분 / 보통 / 부족'으로 다시 판단하고, 이유를 한두 문장으로 적어 주세요.",
    "2. 근거가 부족한 주장에는 추가로 확인해야 할 자료나 수치를 구체적으로 적어 주세요.",
    "3. 이 주장들을 두고 애널리스트가 물을 만한 질문을 3개 적어 주세요.");
  return L.join("\n") + "\n";
}
// Markdown으로 내보내기: 검토부터 질문(평가가 있으면 평가까지) 한 파일로
// 근거는 근거 ID 대신 화면과 같은 출처 태그 이름의 참조식 링크(`[KT 공시][근거1]`)로 쓰고, 근거 ID는 파일 끝 정의의 제목에 남긴다(#743)
// 지적은 카드 ID 대신 카드 이름(cardName, 화면 지적 표와 같은 이름. 없는 카드는 "삭제된 카드")으로 쓴다
export function analysisMd(a: Analysis, s: Session, canvas: string, href = "#", cardName: (id: string) => string = () => "카드") {
  const refs: string[] = [], of = sessionCiteOf(s.review);
  const tags = (cites: string[]) => citeMdLinks(cites.map(of), refs, href);
  const body = analysisMdBody(a, s, canvas, tags, cardName);
  return refs.length ? `${body}\n\n<!-- 근거 목록: 위 출처 태그의 근거 ID(추적용) -->\n${refs.join("\n")}\n` : body;
}
function analysisMdBody(a: Analysis, s: Session, canvas: string, tags: (cites: string[]) => string, cardName: (id: string) => string) {
  const r = s.review, L: string[] = [`# ${canvas} 분석`, "", `기준 시점 ${s.quarter} · 근거 카드 ${s.cards}장 · 작성 ${s.at.slice(0, 10)}`, "",
    "## 1. 검토", "", `**총평** ${r.overall.text}`, "", "### 주장별 검토"];
  r.claims.forEach((c, i) => {
    L.push("", `#### ${i + 1}. ${c.from} — 근거 ${c.verdict}`, "", `> ${c.text}`, "");
    L.push(...(c.evidence.length ? c.evidence.map((e) => `- ${e.label} ${tags([e.cite])}`) : ["- 캔버스에 근거 없음"]));
    if (c.need) L.push(`- 보완: ${c.need}`);
  });
  // 화면 지적 표처럼 카드마다 한 줄로 모은다
  const byCard = new Map<string, string[]>();
  for (const f of r.findings) byCard.set(f.cardId, [...(byCard.get(f.cardId) ?? []), f.text]);
  if (byCard.size) L.push("", "### 캔버스에 표시한 지적", ...[...byCard].map(([id, xs]) => `- ${cardName(id)}: ${xs.join(" · ")}`));
  if (r.memos.length) L.push("", "### 메모 분류", ...r.memos.map((m) => `- [${m.kind}] ${m.text} (${m.where})`));
  if (r.insights.length) L.push("", "### AI 인사이트", ...r.insights.flatMap((i) => ["", `#### ${i.title}`, ...i.facts.map((f) => `- ${f.text}${f.cite ? ` ${tags([f.cite])}` : ""}`), ...(i.ai ? [`- AI 해석: ${i.ai}`] : [])]));
  if (!s.questions) return L.join("\n");  // 아직 질문하기 전이면 검토까지만
  L.push("", "## 2. 애널리스트 리포트 · 예상 질문", "");
  if (s.report?.title?.trim()) L.push(`### ${s.report.title.trim()}`, "");
  if (s.report && (s.report.summary?.trim() || s.report.title?.trim() || s.report.sections?.length)) {
    L.push(`**투자 요지** ${s.report.summary?.trim() || "(근거가 확인된 투자 요지가 없어 핵심 쟁점과 예상 질문 중심으로 정리했습니다.)"}`, "");
  }
  L.push(...assumeTableMd(s.assume, tags));
  if (s.report?.sections?.length) {
    for (const sec of s.report.sections) {
      L.push(`### ${sec.heading}`, "", sec.body, "");
      if (sec.cite.length) L.push(`- 근거: ${tags(sec.cite)}`, "");
    }
  }
  L.push("### 예상 질문", "");
  L.push(...(s.questions.length ? sortQuestions(s.questions).flatMap((q, i) => [`#### Q${i + 1}. ${topicName(a, q)} (중요도 ${q.level})`, "", `> ${q.q}`, "", `- 애널리스트 관점: ${q.why}`,
    `- 미리 준비할 근거: ${tags(q.cite) || "캔버스에 없음"}`, ""]) : ["질문을 만들 근거가 없습니다.", ""]));
  const missing = formatMissingInputs(s.missingInputs);
  if (missing) L.push(`> 참고: ${missing} 자료는 이번 분석에 반영되지 않았습니다.`, "");
  const e = normalizeEvaluation(s.eval);
  if (e) {
    const src = (id: string | null) => issueReports(e, id).map((r) => `${r.broker} ${r.publishedDate}`).join(", ");
    const title = (id: string | null) => e.issues.find((x) => x.id === id)?.title ?? "";
    L.push("## 3. 평가", "", evalSummary(e), "");
    if (e.precision != null || e.recall != null) L.push(`정밀도 ${e.precision ?? "—"}% · 재현율 ${e.recall ?? "—"}%`, "");
    L.push(...e.matches.map((m) => m.verdict === "hit" ? `- 맞힘: ${m.question} → ${title(m.issueId)} (${src(m.issueId)})` : `- 빗나감: ${m.question}`),
      ...e.missed.map((m) => `- 놓친 쟁점: ${title(m.issueId)} (${src(m.issueId)}) — ${m.reason || MISSED_KIND[m.kind]}`),
      ...e.checks.map((c) => `- 가정 ${c.name}: ${c.value} → 실적 ${c.actual} (${c.diff > 0 ? "+" : ""}${c.diff.toFixed(1)}%, ${c.ok ? "유지" : "재검토"})`), "");
  }
  return L.join("\n");
}
