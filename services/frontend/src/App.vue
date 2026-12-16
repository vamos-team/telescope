<script setup lang="ts">
// 페이지 = 캔버스(사용자가 근거를 모음) + 분석(AI 검토 · 질문 · 평가). 최좌측 아이콘 레일로 두 화면을 오감
// 헤더: 로고(누르면 홈) · 페이지 제목 · 페이지 정보(이름 · 협업자 편집) · 기준 시점
import { computed, reactive, ref, watch, onMounted, onUnmounted, nextTick, useTemplateRef } from "vue";
import { storeToRefs } from "pinia";
import { VueFlow, Panel, ConnectionMode, useVueFlow, type Node, type Edge, type NodeDragEvent, type EdgeMouseEvent, type NodeMouseEvent } from "@vue-flow/core";
import SourcePanel, { type Pick } from "./components/SourcePanel.vue";
import AnalysisView, { type CiteContext } from "./components/AnalysisView.vue";
import ReportView from "./components/ReportView.vue";
import ReportPreviewDialog from "./components/ReportPreviewDialog.vue";
import { bundlesOf, type BundlePreview } from "./components/reportBundle";
import { headerState } from "./components/reportPreview";
import type { ReportSession, ReportSessionSummary } from "./components/report";
import DashPreviewDialog, { type DashPreviewTarget } from "./components/DashPreviewDialog.vue";
import SourceOverlay from "./components/SourceOverlay.vue";
import DocOverlay from "./components/DocOverlay.vue";
import { parseDocCite } from "./components/docReport";
import TableNode from "./components/nodes/TableNode.vue";
import CompareNode from "./components/nodes/CompareNode.vue";
import DocNode from "./components/nodes/DocNode.vue";
import MemoNode from "./components/nodes/MemoNode.vue";
import SummaryNode from "./components/nodes/SummaryNode.vue";
import AnalystViewNode from "./components/nodes/AnalystViewNode.vue";
import DashNode from "./components/nodes/DashNode.vue";
import MemoEditor from "./components/MemoEditor.vue";
import LinkEdge from "./components/nodes/LinkEdge.vue";
import LoginView from "./components/LoginView.vue";
import LeftPanel from "./components/LeftPanel.vue";
import Logo from "./components/Logo.vue";
import stellaImg from "./assets/ai/stella.png";
import { aiNoteSeen, ANALYST_NOTE_KEY, markAiNoteSeen, recommendPrompt, stellaSay, SUMMARY_NOTE_KEY, STELLA_CHATTER, STELLA_DONE_CHAT, CHAT_FIRST_MS, CHAT_SHOW_MS, CHAT_REST_MS, type StellaRecommend, type StellaResult } from "./components/stellaPrompt";
import { analystViewProgressMessage, formatElapsed, summaryProgressMessage } from "./components/analysisLoading";
import { isAiCardKind, isSummaryEvidenceLink, placeBeside, regenerateSources, summaryText, SUMMARY_CARDS_MAX } from "./components/summaryCard";
import { regenFor, regenTarget, runIdOf, updateApplied, type AiKind, type Regen } from "./components/agentRun";
import { arrangeShortcut, DOCK_TOOLS, dockShortcut, dockTip, type DockTool } from "./components/dockTools";
import { cardFamily as familyOf, KIND_ICON } from "./components/cardKind";
import { tryTable } from "./local/server";
import { analystRegenerateSources, analystViewText, capEvidenceTables, companyChoices, isIrOrNewsCard, linkTargets, type AnalystViewRun } from "./components/analystView";
import HomeView from "./components/HomeView.vue";
import CanvasTitle from "./components/CanvasTitle.vue";
import PageInfo from "./components/PageInfo.vue";
import PresenceMenu from "./components/PresenceMenu.vue";
import FollowFrame from "./components/FollowFrame.vue";
import StampLayer from "./components/StampLayer.vue";
import StampPicker from "./components/StampPicker.vue";
import { stampSrc, stampSrcset } from "./components/stamps";
import { STAMP_SIZE } from "./stores/stamps";
import { useCollaboratorFollow } from "./components/useCollaboratorFollow";
import NewCanvasDialog from "./components/NewCanvasDialog.vue";
import NoticeBanner from "./components/NoticeBanner.vue";
import QuarterPicker from "./components/QuarterPicker.vue";
import CanvasPromptBar, { type PromptFeedback } from "./components/CanvasPromptBar.vue";
import SelectionChips from "./components/SelectionChips.vue";
import CardLens from "./components/CardLens.vue";
import { lensFree, lensNodeSelector, lensSide, type LensBox } from "./components/cardLens";
import { cardMinHeight, clampSize, readMax } from "./components/cardSize";
import { computeAutoLayout, defaultCardSize, type LayoutEdge } from "./components/canvasLayout";
import { useCanvas, toneStyle, undoShortcut, STAMP_NAMES, type Card, type StampKind, type TableCard } from "./stores/canvas";
import { SYNC_MODE, PROMPT_ENABLED, SUMMARY_ENABLED, ANALYST_VIEW_ENABLED, EXTERNAL_AI_STELLA_NOTICE, EXTERNAL_AI_SUMMARY_NOTICE, EXTERNAL_AI_ANALYST_NOTICE } from "./sync/config";
import { analystViewErrorMessage, promptLayoutErrorMessage, reportErrorMessage, summaryErrorMessage, type Job } from "./sync/http";
import { listReportSessions, requestReports, resumeReport } from "./sync/report";
import { cacheSummary, requestSummary, summaryRuns } from "./sync/summary";
import { markFresh } from "./components/freshAi";
import { analystViewRuns, cacheAnalystView, moveInsightToCanvas, requestAnalystView } from "./sync/analystView";
import { applyPromptLayout, requestPromptLayout, type ApplyPromptLayoutResult, type PromptLayoutPlan } from "./sync/promptLayout";
import { api, companyLabel, KIND_LABEL } from "./api";
import { listedNames } from "./companies";
import { selfCheck, stripCiteBrackets } from "./local/ai";
import { finVersion } from "./local/dart";
import { useServerSpecs } from "./local/chartSpec";
import { matchDashEvidencePair, parseDashCite } from "./local/dashboard";
import { linkEnds, linkOrigin, movedBetween } from "./components/edgeRouting";
import { leftSidebarShortcutAction, resetOpenedGroups } from "./components/leftPanelGroups";
import { displayQuarter } from "./local/period";
import { parse, sync, type Route } from "./router";

const cv = useCanvas();
const flow = useVueFlow("canvas");
const view = ref<"canvas" | "report" | "analysis">("canvas");  // analysis: 지난 분석(카드 지적 라벨 · 옛 주소로만 연다, #832)
const lpOpen = ref(true), spOpen = ref(false);  // 캔버스 왼쪽(근거 데이터 · 메모) / 오른쪽(자료 검색) 사이드바. 오른쪽은 캔버스를 열 때마다 닫힌 채 시작
// 오른쪽 사이드바 폭: 처음 열면 캔버스 영역의 절반, 왼쪽 경계선을 끌어 조정 (360px ~ 화면의 75%)
const cview = ref<HTMLElement>(), spW = ref(0);
const fitSp = () => { if (!spW.value && cview.value) spW.value = Math.max(360, Math.round(cview.value.clientWidth / 3)); };
function resizeSp(e: PointerEvent) {
  const x0 = e.clientX, w0 = spW.value, max = (cview.value?.clientWidth ?? 1200) * 0.75;
  const move = (m: PointerEvent) => { spW.value = Math.round(Math.min(max, Math.max(360, w0 + x0 - m.clientX))); };
  const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); document.body.classList.remove("resizing"); };
  window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); document.body.classList.add("resizing");
}
const linkEdit = ref(false);  // 선을 두 번 눌렀으면 있던 메모도 바로 쓰는 중으로
const linkEditor = useTemplateRef("linkEditor");
// 선 메모를 지우면 입력 칸을 새로 만들어 빈 입력 상태로 돌린다
const linkMemoRev = ref(0);
function removeLinkMemo(id: string) { cv.setLinkMemo(id, ""); linkEdit.value = false; linkMemoRev.value++; }
// 선택 바에서 한 장만 빼기. 한 장이 남으면 바가 닫히고 그 카드가 고른 상태가 된다
function unpick(id: string) {
  cv.selected = cv.selected.filter((x) => x !== id);
  active.value = cv.selected.length === 1 ? cv.selected[0] : null;
}
// 연결 바 · 선택 바의 카드 알약에 붙이는 카드 종류
function cardKind(id: string) {
  const c = cv.cards.find((x) => x.id === id);
  if (c?.kind === "doc") { const d = api.docs.get(c.docId); return d ? KIND_LABEL[d.kind] : "문서"; }
  return c?.kind === "table" ? "공시" : c?.kind === "dash" ? "대시보드" : c?.kind === "memo" ? "메모" : c?.kind === "summary" ? "AI 요약" : c?.kind === "analyst_view" ? "애널리스트 Agent" : "비교";
}
// 같은 알약 태그의 색 계열(#689): 카드 맨 위 힌트 · 고른 카드 링과 같은 색
function cardFamily(id: string) {
  const c = cv.cards.find((x) => x.id === id);
  return familyOf(c?.kind, c?.kind === "doc" ? api.docs.get(c.docId)?.kind : undefined);
}
// 공시 카드(표 · 공시 원문)의 회사: 알약 태그가 회사색을 쓴다
function cardCompany(id: string) {
  const c = cv.cards.find((x) => x.id === id);
  const co = c?.kind === "table" ? tryTable(c.tableId)?.company : c?.kind === "doc" && api.docs.get(c.docId)?.kind === "dart" ? api.docs.get(c.docId)?.company : undefined;
  return co ? companyLabel(co) : undefined;
}
const infoOpen = ref(false), infoLeft = ref(0); // 페이지 정보 창과 그 창을 띄울 왼쪽 위치(누른 아이콘 자리)
const infoRef = ref<InstanceType<typeof PageInfo> | null>(null);
// 카드 테두리 네 변 · 모서리를 끌어 크기 조절(#553). 왼쪽 · 위 변은 반대쪽 변을 고정한 채 카드 위치도 화면에서만 옮긴다(크기 · 위치 모두 저장 안 함)
// 왼쪽 · 위 변 조절로 옮긴 위치는 저장 좌표(cv.cards)와 분리한 화면 상태로 둔다. 크기도 저장하지 않으므로 다시 열면 둘 다 원래대로(#553).
// 카드를 끌어 옮기면 그때 저장 좌표에 합친다
const resizeShift = reactive(new Map<string, { x: number; y: number }>());
function foldResizeShift(id: string) {
  const sh = resizeShift.get(id), c = cv.cards.find((k) => k.id === id);
  if (!sh || !c) return;
  resizeShift.delete(id);
  cv.nudge(id, c.x + sh.x, c.y + sh.y, false);  // 되돌리기용 끌기 전 좌표는 끌기(onDrag)에서 기억
}
type ResizeCursor = "ew-resize" | "ns-resize" | "nwse-resize" | "nesw-resize";
const cardResizeCursor = ref<ResizeCursor>();
const resizingCard = ref(false);
const RESIZE_EDGE = 7;
function cardResizeEdge(event: MouseEvent, target = event.target as Element | null) {
  if (!cv.canEdit) return;
  // 연결점과 카드 안 조작 요소(버튼 · 입력)는 테두리 근처여도 조절하지 않는다(낮은 확대율에서 헤더 버튼 클릭을 가로채지 않게)
  if (!target || target.closest(".vue-flow__handle, button, input, select, textarea, a, [contenteditable]")) return;
  const node = target.closest<HTMLElement>(".vue-flow__node");
  const card = node?.querySelector<HTMLElement>(".card");
  if (!node || !card) return;
  const box = card.getBoundingClientRect();
  const x = event.clientX, y = event.clientY;
  if (x < box.left || x > box.right || y < box.top || y > box.bottom) return;
  const dx = x >= box.right - RESIZE_EDGE ? 1 : x <= box.left + RESIZE_EDGE ? -1 : 0;
  const dy = y >= box.bottom - RESIZE_EDGE ? 1 : y <= box.top + RESIZE_EDGE ? -1 : 0;
  if (!dx && !dy) return;
  const cursor: ResizeCursor = !dy ? "ew-resize" : !dx ? "ns-resize" : dx === dy ? "nwse-resize" : "nesw-resize";
  return { node, card, box, dx, dy, cursor } as const;
}

function resizeCard(event: PointerEvent) {
  if (event.button !== 0) return;
  const edge = cardResizeEdge(event);
  if (!edge) return;
  const { node, card, box, dx, dy, cursor } = edge;
  const id = node.dataset.id;
  const x = event.clientX, y = event.clientY;
  event.preventDefault();
  event.stopPropagation();
  if (id) selectCard(id);
  const scale = flow.viewport.value.zoom;
  const cs = getComputedStyle(card);
  const minW = parseFloat(cs.minWidth) || 260, minH = cardMinHeight(card);
  const maxW = readMax(cs, "--card-max-w"), maxH = readMax(cs, "--card-max-h");  // 종류별 최대 폭 · 내용이 다 보이는 최대 높이(#691)
  const w0 = box.width / scale, h0 = box.height / scale;
  const sh0 = (id && resizeShift.get(id)) || { x: 0, y: 0 };
  let sx = sh0.x, sy = sh0.y;
  card.setPointerCapture(event.pointerId);
  cardResizeCursor.value = cursor;
  resizingCard.value = true;
  function move(e: PointerEvent) {
    if (dx) {
      const w = clampSize(w0 + dx * (e.clientX - x) / scale, minW, maxW);
      card.style.width = `${w}px`;
      if (dx < 0) sx = sh0.x - (w - w0);
    }
    if (dy) {
      const h = clampSize(h0 + dy * (e.clientY - y) / scale, minH, maxH);
      card.style.height = `${h}px`;
      if (dy < 0) sy = sh0.y - (h - h0);
    }
    if (id && (dx < 0 || dy < 0)) resizeShift.set(id, { x: sx, y: sy });
  }
  card.addEventListener("pointermove", move);
  card.addEventListener("lostpointercapture", (e) => {
    card.removeEventListener("pointermove", move);
    resizingCard.value = false;
    cardResizeCursor.value = cardResizeEdge(e, document.elementFromPoint(e.clientX, e.clientY))?.cursor;
  }, { once: true });
}
// 헤더 분석하기: 누를 때마다 새 분석 하나. n은 누른 횟수, userInput은 이번 실행의 검토 기준(서버 분석 모드만, #220)
const run = ref<{ n: number; userInput: string }>({ n: 0, userInput: "" });
const flagGo = ref<{ id: string; n: number } | null>(null);  // 캔버스 지적 라벨 → 분석 화면의 그 항목
const selLink = ref<string | null>(null);

// 카드를 고르면 그 카드와 선 하나로 이어진 카드만 밝게(카드 성격색), 나머지는 흐리게 (빈 곳 클릭 · Esc로 해제)
const { active } = storeToRefs(cv);
function selectLink(id: string) {
  cv.error = "";
  selLink.value = id; active.value = null; cv.selected = [];
}
function selectCard(id: string) {
  selLink.value = null; active.value = id; cv.selected = [id];
}
// 선 종류: 사용자 연결, 비교 원본(비교 · 시각화 카드와 원본 표), 같은 개념(자동 점선)
const SRC_KIND = "비교 원본", LINK_KIND = "연결";
const shown = new Set<string>([LINK_KIND, SRC_KIND]);
const edgeStyle = ref<"curve" | "step">("curve");  // 연결선 모양: curve(라운드 곡선) · step(둥근 각진선)

// 카드 성격(강조색): dart 공시 / ir / news / internal / viz / memo
const srcOf = (c: Card) => c.kind === "table" ? "dart" : c.kind === "doc" ? ({ ar: "ir", prelim: "ir" } as Record<string, string>)[api.docs.get(c.docId)?.kind ?? ""] ?? api.docs.get(c.docId)?.kind ?? "internal"
  : c.kind === "memo" ? "memo" : isAiCardKind(c.kind) ? "ai" : "viz";
// 선은 상·하·좌·우 4방향 자율 연결: 카드 상대 위치(가로 겹침 여부 + 폭·높이 비율)에 따라 가장 자연스러운 변끼리 연결
const cardBox = (id: string) => {
  const c = cv.cards.find((k) => k.id === id);
  const d = flow.findNode(id)?.dimensions;
  const w = d?.width ?? 400, h = d?.height ?? 300;
  return { x: (c?.x ?? 0) + w / 2, y: (c?.y ?? 0) + h / 2, w, h };
};
function sides(a: string, b: string) {
  const ca = cardBox(a), cb = cardBox(b);
  const dx = cb.x - ca.x, dy = cb.y - ca.y;
  const halfW = (ca.w + cb.w) / 2, halfH = (ca.h + cb.h) / 2;
  if (Math.abs(dx) < halfW && Math.abs(dy) >= halfH) {
    return dy >= 0 ? { sourceHandle: "sb", targetHandle: "tt" } : { sourceHandle: "st", targetHandle: "tb" };
  }
  if (Math.abs(dx) >= halfW) {
    return dx >= 0 ? { sourceHandle: "sr", targetHandle: "tl" } : { sourceHandle: "sl", targetHandle: "tr" };
  }
  return Math.abs(dx) / Math.max(1, halfW) >= Math.abs(dy) / Math.max(1, halfH)
    ? (dx >= 0 ? { sourceHandle: "sr", targetHandle: "tl" } : { sourceHandle: "sl", targetHandle: "tr" })
    : (dy >= 0 ? { sourceHandle: "sb", targetHandle: "tt" } : { sourceHandle: "st", targetHandle: "tb" });
}
const allEdges = computed<Edge[]>(() => {
  void finVersion.value;
  const cardById = new Map(cv.cards.map((c) => [c.id, c]));
  const style = edgeStyle.value;
  const out: Edge[] = cv.cards.flatMap((c) => c.kind === "compare" || c.kind === "chart"
    ? c.sources.map((s) => ({
      id: `${s}-${c.id}`, type: "link", source: s, target: c.id, ...sides(s, c.id),
      selectable: false, updatable: false, class: "src", data: { kind: SRC_KIND, style },
    })) : []);
  // 대시보드 산출 근거 표 선(출처 일치·무메모)은 비교 원본과 같은 점선(src), 그 외는 사용자 실선(LinkEdge)
  for (const l of cv.links) {
    const evPair = !l.memo ? matchDashEvidencePair(cardById.get(l.source), cardById.get(l.target)) : null;
    if (evPair) {
      out.push({
        id: l.id, type: "link", source: evPair.table.id, target: evPair.dash.id, ...sides(evPair.table.id, evPair.dash.id),
        selectable: false, updatable: false, class: "src", data: { kind: SRC_KIND, style },
      });
      continue;
    }
    // AI 카드(요약 · 애널리스트 의견)의 근거 선은 글의 근거를 가리키는 선이라 사용자 근거 선과 같은 실선으로 그린다(#628). 점선은 비교 · 대시보드 산출 근거 선만.
    // 모양만 같고, 근거는 실행 결과가 정한 것이라 끝점을 끌어 다시 잇기와 메모 달기는 막는다(연결 해제는 된다)
    const summaryEvidence = isSummaryEvidenceLink(l, (id) => cardById.get(id)?.kind);
    const selected = selLink.value === l.id;
    out.push({
      id: l.id, type: "link", source: l.source, target: l.target, ...sides(l.source, l.target),
      data: { kind: LINK_KIND, style, memo: l.memo, by: l.memoBy ?? (l.memo ? cv.author : undefined), onOpen: selectLink },
      updatable: !summaryEvidence && !cv.readOnly && (!l.memo || cv.ownsMemo(l.memoById, l.memoBy)),  // 끝점을 끌어 다른 카드로 다시 잇기 (남의 선 메모가 있으면 불가)
      class: [selected ? "sel" : "", l.memo ? "hasm" : "nomemo"].filter(Boolean).join(" "), style: { strokeWidth: 2, opacity: 1 },
    });
  }
  return out;
});
// 강조 기준: 클릭해 선택한 카드만 (호버로는 하이라이트하지 않음)
const touches = (e: Edge) => e.source === active.value || e.target === active.value;
const related = computed(() => {
  if (!active.value) return null;
  const hot = allEdges.value.filter(touches);
  return new Set([active.value, ...hot.flatMap((e) => [e.source, e.target])]);
});
const edges = computed<Edge[]>(() => allEdges.value.flatMap((e) => {
  const k = e.data.kind, hot = !!related.value && touches(e);
  if (!shown.has(k)) return [];
  const cls = [e.class, related.value ? (hot ? "hot" : "dim") : ""].filter(Boolean).join(" ");
  return [{ ...e, class: cls, animated: k === SRC_KIND && hot, label: e.label }];
}));
const openFlag = (id: string) => { view.value = "analysis"; flagGo.value = { id, n: (flagGo.value?.n ?? 0) + 1 }; };
// 선이 나가는 시작점(네모)과 들어오는 끝점(동그라미)이 있는 카드는 연결 점을 항상 표시한다
const srcRight = computed(() => new Set(allEdges.value.filter((e) => e.sourceHandle === "sr").map((e) => e.source)));
const srcLeft = computed(() => new Set(allEdges.value.filter((e) => e.sourceHandle === "sl").map((e) => e.source)));
const srcTop = computed(() => new Set(allEdges.value.filter((e) => e.sourceHandle === "st").map((e) => e.source)));
const srcBottom = computed(() => new Set(allEdges.value.filter((e) => e.sourceHandle === "sb").map((e) => e.source)));
const dstLeft = computed(() => new Set(allEdges.value.filter((e) => e.targetHandle === "tl").map((e) => e.target)));
const dstRight = computed(() => new Set(allEdges.value.filter((e) => e.targetHandle === "tr").map((e) => e.target)));
const dstTop = computed(() => new Set(allEdges.value.filter((e) => e.targetHandle === "tt").map((e) => e.target)));
const dstBottom = computed(() => new Set(allEdges.value.filter((e) => e.targetHandle === "tb").map((e) => e.target)));
// 캔버스 상태 → Vue Flow 노드. class: src-*(강조색) · act/rel/dim(이어진 카드) · picked(Shift 다중 선택) · flag-*(검토 지적)
// 돋보기(#741): 켠 채 누른 카드를 캔버스 여백의 창에 크게 비춘다. 비추는 카드는 캔버스에서도 표시(lensed)해 어느 카드인지 잇는다
const lensOn = ref(false);
const lensId = ref<string | null>(null);
const lensPinned = ref(false);
// 따라가기(#965): 따라가는 사람이 돋보기로 비추는 카드. 내 캔버스에 그 카드가 있을 때만(지워졌거나 아직 못 받았으면 띄우지 않음)
const followLensId = computed(() => {
  const id = cv.followingUser?.lens;
  return id && cv.cards.some((c) => c.id === id) ? id : null;
});
/** 지금 돋보기 창에 비추는 카드: 따라가는 사람의 돋보기가 먼저, 없으면 내 돋보기 */
const shownLensId = computed(() => followLensId.value ?? (lensOn.value ? lensId.value : null));
/** 돋보기 창을 띄우는지: 내 돋보기를 켰거나 따라가는 사람의 돋보기를 보는 중 */
const lensShown = computed(() => lensOn.value || !!followLensId.value);
// 돋보기에서 카드로 이동하기 전의 화면(위치 · 배율, #894). 있으면 같은 버튼이 [돌아가기]가 된다. 이동한 뒤 화면을 움직여도 지키고, 비추는 카드가 바뀌거나 끄면 지운다
const lensHome = ref<{ x: number; y: number; zoom: number } | null>(null);
const LENS_BACK_MS = 300;
let lensReturnTimer = 0;
let lensReturning: { x: number; y: number; zoom: number } | null = null;  // 돌아가는 중인 화면. 도중에 다시 이동하면 중간 위치가 아니라 이것을 기억한다(빠르게 연달아 눌러도 밀리지 않게)
watch([lensOn, lensId, () => cv.canvasId], () => { lensHome.value = lensReturning = null; });
function lensGo(id: string) {
  const { x, y, zoom } = flow.viewport.value;
  lensHome.value = lensReturning ?? { x, y, zoom };
  lensReturning = null;
  focusCard(id);
}
function lensBack() {
  const home = lensHome.value; if (!home) return;
  lensHome.value = null;
  stopFollowingByUser();
  lensReturning = home;
  clearTimeout(lensReturnTimer);
  lensReturnTimer = window.setTimeout(() => { lensReturning = null; placeLens(); }, LENS_BACK_MS + 50);  // 돌아온 자리에 맞춰 창 자리를 다시 본다
  flow.setViewport(home, { duration: LENS_BACK_MS });
}
const nodes = computed<Node[]>(() => cv.cards.map((c) => {
  const fl = cv.flags[c.id], lv = fl?.some((f) => f.level === "bad") ? "bad" : fl?.length ? "warn" : "";
  const multi = cv.selected.length > 1;
  const sh = resizeShift.get(c.id);
  return { id: c.id, type: c.kind, position: { x: c.x + (sh?.x ?? 0), y: c.y + (sh?.y ?? 0) }, data: { cardId: c.id, onFlag: openFlag, onFocus: focusEvidence, onRegenerate: regenerateAi }, dragHandle: ".drag-handle",
    class: [`src-${srcOf(c)}`, lv && `flag-${lv}`, multi && cv.selected.includes(c.id) ? "picked" : "",
      srcRight.value.has(c.id) ? "has-sr" : "", srcLeft.value.has(c.id) ? "has-sl" : "",
      srcTop.value.has(c.id) ? "has-st" : "", srcBottom.value.has(c.id) ? "has-sb" : "",
      dstLeft.value.has(c.id) ? "has-tl" : "", dstRight.value.has(c.id) ? "has-tr" : "",
      dstTop.value.has(c.id) ? "has-tt" : "", dstBottom.value.has(c.id) ? "has-tb" : "",
      multi ? "" : !related.value ? "" : c.id === active.value ? "act" : related.value.has(c.id) ? "rel" : "dim",
      shownLensId.value === c.id ? "lensed" : ""].filter(Boolean).join(" ") };
}));
// 여러 장을 선택한 상태에서 그중 한 카드를 끌면 선택한 카드가 모두 같은 거리만큼 함께 이동한다
let dragGroup: { anchorId: string; startX: number; startY: number; peers: [string, number, number][] } | null = null;
function onNodeDragStart(e: NodeDragEvent) {
  stopFollowingByUser();
  // 테두리 조절로 화면에서만 옮긴 위치를 끄는 카드들의 저장 좌표에 합친 뒤 끈다
  for (const id of new Set([e.node.id, ...e.nodes.map((n) => n.id), ...cv.selected])) foldResizeShift(id);
  if (cv.selected.length > 1 && cv.selected.includes(e.node.id)) {
    const peers = cv.selected
      .filter((id) => id !== e.node.id)
      .map((id) => cv.cards.find((c) => c.id === id))
      .filter((c): c is Card => !!c)
      .map((c) => [c.id, c.x, c.y] as [string, number, number]);
    dragGroup = peers.length ? { anchorId: e.node.id, startX: e.node.position.x, startY: e.node.position.y, peers } : null;
  } else {
    dragGroup = null;
  }
}
function onDrag(e: NodeDragEvent) {
  for (const n of e.nodes) cv.nudge(n.id, n.position.x, n.position.y);
  if (dragGroup && e.node.id === dragGroup.anchorId) {
    const dx = e.node.position.x - dragGroup.startX, dy = e.node.position.y - dragGroup.startY;
    for (const [id, ox, oy] of dragGroup.peers) cv.nudge(id, ox + dx, oy + dy);
  }
}
function onDragStop(e: NodeDragEvent) {
  for (const n of e.nodes) cv.move(n.id, n.position.x, n.position.y);
  if (dragGroup && e.node.id === dragGroup.anchorId) {
    const dx = e.node.position.x - dragGroup.startX, dy = e.node.position.y - dragGroup.startY;
    for (const [id, ox, oy] of dragGroup.peers) cv.move(id, ox + dx, oy + dy);
  }
  dragGroup = null;
}
// 화살표는 끌기 시작한 카드 → 놓은 카드. Vue Flow는 들어오는 점(왼쪽 tl)에서 시작하면 출발 · 도착을 뒤집어 주므로 되돌린다
// 붙는 점은 위 sides()가 카드 위치로 정함
// 클릭으로 잇기(연결점 클릭 → 다른 카드 연결점 클릭, #620)는 처음 누른 카드가 출발. 끌어서 잇는 중(connectionStartHandle)이면 끌기 시작한 카드가 우선이다.
// 두 번째 클릭의 mousedown도 끌기 시작(connectStart)을 보내지만 mouseup에서 끝나므로 클릭 연결 시점에는 끌기 시작점이 비어 있다
let connectFrom: string | null = null;
flow.onConnect((c) => cv.addLink(...linkEnds(c, linkOrigin(flow.connectionStartHandle.value?.nodeId, flow.connectionClickStartHandle.value?.nodeId, connectFrom))));
// 다시 이으면 새 ID의 선이 생기므로 그 선을 골라 둔다(연결 바 유지, 바로 Delete로 끊을 수 있게)
flow.onEdgeUpdate(({ edge, connection }) => { const nid = cv.relink(edge.id, connection.source, connection.target); if (nid) selectLink(nid); });
// 선을 끄는 동안에는 모든 카드의 연결 점을 보여 줌(평소에는 마우스를 올린 카드만)
const linking = ref(false);
// 클릭 대기 중에 실제로 끌어서 이었으면(포인터가 움직임) 클릭 대기를 풂. 제자리 누르기는 클릭 잇기의 두 번째 클릭이므로 두고 click에서 처리
let connectDownAt: { x: number; y: number } | null = null;
const pointOf = (e?: MouseEvent | TouchEvent) => !e ? null : "touches" in e ? (e.changedTouches[0] ? { x: e.changedTouches[0].clientX, y: e.changedTouches[0].clientY } : null) : { x: e.clientX, y: e.clientY };
flow.onConnectStart(({ nodeId, event }) => { linking.value = true; connectFrom = nodeId ?? null; connectDownAt = pointOf(event); });
flow.onConnectEnd((event) => {
  linking.value = false;
  if (movedBetween(connectDownAt, pointOf(event))) cancelClickConnect();
  connectDownAt = null;
});
// 클릭으로 잇기: 첫 클릭 뒤 다른 카드의 연결점을 모두 보여 주고, 두 번째 클릭 · 취소로 끝낸다
flow.onClickConnectStart(() => { linking.value = true; });
flow.onClickConnectEnd(() => { linking.value = false; });
/** 클릭으로 잇기 대기 중이면 취소하고 true. Esc · 빈 곳 클릭 · 캔버스 전환 · 보기 전용 전환에서 부른다 */
function cancelClickConnect(): boolean {
  if (!flow.connectionClickStartHandle.value) return false;
  flow.endConnection(undefined, true);
  linking.value = false;
  return true;
}
watch(() => cv.readOnly, (ro) => { if (ro) cancelClickConnect(); });
// 선 끝을 끌어 다시 잇는 동안에도 모든 카드의 연결 점을 보여 줌(카드 바깥에서 연결 반경으로 붙일 때)
flow.onEdgeUpdateStart(() => { linking.value = true; });
flow.onEdgeUpdateEnd(() => { linking.value = false; });
const onEdgeClick = ({ edge }: EdgeMouseEvent) => {
  if (edge.data?.kind !== LINK_KIND || !cv.links.some((l) => l.id === edge.id)) return;
  selectLink(edge.id);
};
// 선 두 번 누르기: 연결 바를 열고 메모를 바로 쓰는 중으로 (남의 선 메모는 보기만)
function onEdgeDblClick({ edge }: EdgeMouseEvent) {
  if (edge.data?.kind !== LINK_KIND || !cv.links.some((l) => l.id === edge.id)) return;
  selectLink(edge.id);
  nextTick(() => { linkEdit.value = cv.canEdit && linkOwn.value && !linkNoMemo.value; });
}
watch(selLink, () => { linkEdit.value = false; });
const link = computed(() => cv.links.find((l) => l.id === selLink.value) ?? null);
/** 고른 선에 메모가 없거나 내가 단 메모인지. 남의 선 메모는 고치지 못하고 연결도 끊지 못함 */
const linkOwn = computed(() => !link.value?.memo || cv.ownsMemo(link.value.memoById, link.value.memoBy));
/** 고른 선이 AI 카드(요약 · 애널리스트 의견)의 근거 선인지. 그 선에는 메모 칸을 보이지 않는다(#628) */
const linkNoMemo = computed(() => !!link.value && isSummaryEvidenceLink(link.value, (id) => cv.cards.find((c) => c.id === id)?.kind));
// 카드 누르기: 그냥 누르면 그 카드 하나(이어진 카드 강조), Shift를 누른 채면 여러 장 고르기
function onNodeClick({ node, event }: NodeMouseEvent) {
  if ((event.target as Element | null)?.closest?.(".vue-flow__handle")) return;  // 연결점 클릭은 선 잇기만, 카드는 고르지 않는다(#620)
  selLink.value = null;
  if (lensOn.value && !lensPinned.value) lensId.value = node.id;
  if ((event as MouseEvent).shiftKey) {
    const base = cv.selected.length ? cv.selected : active.value ? [active.value] : [];
    cv.selected = base.includes(node.id) ? base.filter((x) => x !== node.id) : [...base, node.id];
    active.value = cv.selected.length === 1 ? cv.selected[0] : null;
  } else selectCard(node.id);
}
const clearSel = () => {
  selLink.value = null; active.value = null; cv.selected = []; cv.focus = null; trashOpen.value = false;
  if (document.activeElement instanceof HTMLElement && document.activeElement.closest(".vue-flow")) document.activeElement.blur();
};
// 고른 카드 목록(두 장 이상, 편집 권한): 하단 바 · stella 입력창 위에 가로로 늘어놓는다
const showPicked = computed(() => cv.selected.length > 1 && cv.canEdit);
const pickedItems = computed(() => cv.selected.map((id) => ({ id, kind: cardKind(id), family: cardFamily(id), cc: cardCompany(id), title: cv.cardTitle(id) })));
const canCompare = computed(() => pickedTables.value.length >= 2);
const pickedTables = computed(() => cv.selected.filter((id) => cv.cards.find((c) => c.id === id)?.kind === "table"));
// 요약 Agent(#628) · 애널리스트 Agent(#658)의 근거로 쓸 카드: 고른 카드 중 AI 카드가 아닌 것
const pickedEvidence = computed(() => cv.selected.filter((id) => { const k = cv.cards.find((c) => c.id === id)?.kind; return !!k && !isAiCardKind(k); }));
function makeTable() { const id = cv.createCompare(pickedTables.value); if (id) { clearSel(); setTimeout(() => focusCard(id), 200); } }
// 왼쪽 메모 목록에서 선 메모를 누르면: 양 끝 카드를 화면에 맞추고 그 선을 선택
function focusLink(id: string) {
  const l = cv.links.find((x) => x.id === id); if (!l) return;
  stopFollowingByUser();
  view.value = "canvas"; selectLink(id);
  nextTick(() => flow.fitView({ nodes: [l.source, l.target], padding: 0.4, duration: 300, maxZoom: 1.1 }));
}

async function addFound(tableId: string, rows: number[], pos = nextPos(), cols?: number[]) {
  const t = await api.table(tableId), all = t.cols.map((_, i) => i);
  cols = cols?.length ? cols : all;
  cv.addTableCard(tableId, rows.length ? rows : t.rows.map((r) => r.r), cols, cols[0], pos);
}
const sameCanvas = (sid: string) => () => cv.sessionId === sid;
function onAdd(tableId: string, rows: number[], cols: number[]) {
  const cardId = cv.overlay.cardId;
  cv.openSource(null);
  if (cardId) return cv.setRows(cardId, rows);
  cv.addTableCard(tableId, rows, cols, cols[0], nextPos());
}
const nextPos = () => ({ x: 40 + (cv.cards.length % 8) * 30, y: 40 + (cv.cards.length % 8) * 30 });

// 자료 검색 사이드바의 항목을 캔버스에 놓기: 놓은 자리(끌기) 또는 화면 가운데(두 번 누르기 · 데이터 입력)부터 오른쪽으로 펼친다
async function place(items: Pick[], at: { x: number; y: number }) {
  if (!cv.canEdit) return;
  let x = at.x;
  for (const p of items) {
    const pos = { x, y: at.y };
    if (p.kind === "doc") { cv.addDocCard(p.id!, pos); x += 400; }
    else if (p.kind === "table") { await addFound(p.tableId!, p.rows ?? [], pos, p.cols); x += 640; }
    else if (p.kind === "dash") { cv.addDash(p.panel!, pos); x += 600; }
    else if (p.kind === "analyst") x = placeAnalyst(p.runId!, pos) ?? x;
  }
}
/**
 * 둘러보기 연간 인사이트(#658 · backend #669 · #679): 근거 표 셀(evidenceTables { tableId, rows, cols })마다 표 카드를 왼쪽에 세로로 놓고,
 * 그 오른쪽에 애널리스트 Agent 카드를 놓아 근거 표 → 의견 카드로 잇는다. 카드 이벤트는 모두 같은 동기 실행이라 한 묶음 · 되돌리기 한 번이다.
 * 서버 캔버스는 먼저 연간 결과를 그 캔버스의 실행으로 옮긴 뒤(placeInsightOnServer) 돌려받은 실행 번호로 카드를 놓는다.
 *
 * @return 다음 항목을 놓을 x(결과를 못 읽었으면 undefined)
 */
function placeAnalyst(runId: string, at: { x: number; y: number }): number | undefined {
  const run = analystViewRuns[runId];
  if (typeof run !== "object") return;
  const size = defaultCardSize("table");
  const tables = run.evidenceTables ?? [];
  const vx = tables.length ? at.x + size.width + 80 : at.x;
  const next = vx + defaultCardSize("analyst_view").width + 80;
  if (SYNC_MODE === "server") { void placeInsightOnServer(run, at); return next; }
  const ids = tables.map((tb, i) => cv.addTableCard(tb.tableId, tb.rows, tb.cols, tb.cols[0], { x: at.x, y: at.y + i * (size.height + 40) })).filter(Boolean);
  const id = cv.addAnalystView(/^[1-9]\d*$/.test(runId) ? Number(runId) : runId, analystViewText(run), ids, { x: vx, y: at.y });
  if (id) setTimeout(() => focusCard(id), 200);
  return next;
}
/**
 * 서버 캔버스에서 연간 결과 놓기(#679): 표 카드 ID를 먼저 만들어 `POST /analyst-insights/{id}/to-canvas`로 캔버스 실행을 만들고,
 * 돌려받은 실행 번호로 표 카드(add_card) · 애널리스트 Agent 카드(add_analyst_view) · 근거 선(add_link)을 한 묶음으로 보낸다.
 * 서버가 거절하면(P006 결과 없음 · P007 캔버스 기준 시점보다 뒤 등) 카드를 놓지 않고 서버 문구를 말풍선으로 알린다.
 */
async function placeInsightOnServer(run: AnalystViewRun, at: { x: number; y: number }) {
  if (agentBusy.value || !cv.canEdit) return;
  const sid = cv.sessionId, cid = cv.canvasId;
  const { tables, notice } = capEvidenceTables(run.evidenceTables ?? []);
  const cards = tables.map((tb) => ({ id: crypto.randomUUID(), ...tb }));
  agentFeedback.value = null; showAgentResult("연간 결과를 캔버스로 옮기는 중이에요.");
  try {
    const moved = await moveInsightToCanvas(run.id, cid, cards);
    if (cv.sessionId !== sid || cv.canvasId !== cid) return;
    const size = defaultCardSize("table");
    const ids = cards.map((c, i) => cv.addTableCard(c.tableId, c.rows, c.cols, c.cols[0], { x: at.x, y: at.y + i * (size.height + 40) }, undefined, c.id)).filter(Boolean);
    const vx = ids.length ? at.x + size.width + 80 : at.x;
    const cardId = cv.addAnalystView(Number(moved.id), analystViewText(moved), linkTargets(moved, cv.cards), { x: vx, y: at.y });
    if (!cardId) { agentFeedback.value = { kind: "error", text: cv.error || "애널리스트 Agent 카드를 캔버스에 놓지 못했습니다." }; return; }
    const saved = await saveAiCard();
    if (cv.sessionId !== sid || cv.canvasId !== cid) return;
    if (saved === "rejected") { agentFeedback.value = { kind: "error", text: aiRejected("analyst_view") }; return; }
    if (saved === "retry") { aiSaveFailed.value = { kind: "analyst_view", cardId }; agentFeedback.value = { kind: "error", text: aiSaveError("analyst_view") }; return; }
    showAgentResult(`연간 결과를 캔버스로 옮겼어요${ids.length ? `(근거 표 ${ids.length}개)` : ""}.${notice ? ` ${notice}` : ""}`);
    setTimeout(() => { if (cv.sessionId === sid && cv.canvasId === cid) { flow.updateNodeInternals(); focusCard(cardId); markFresh(cardId); } }, 200);
  } catch (err) {
    if (cv.sessionId !== sid || cv.canvasId !== cid) return;
    showAgentResult("");
    agentFeedback.value = { kind: "error", text: analystViewErrorMessage(err) };
  }
}
function onDrop(e: DragEvent) {
  const raw = e.dataTransfer?.getData("application/x-canvas"); if (!raw) return;
  place(JSON.parse(raw) as Pick[], flow.screenToFlowCoordinate({ x: e.clientX, y: e.clientY }));
}
const center = (dx = 0, dy = 0) => { const el = document.querySelector(".flow")!.getBoundingClientRect();
  return flow.screenToFlowCoordinate({ x: el.left + el.width / 2 - dx, y: el.top + el.height / 2 - dy }); };
// 메모 카드 추가: 버튼은 화면 가운데, / 키는 마우스 커서 위치(커서가 캔버스 밖이면 가운데)
function addMemo(at?: { x: number; y: number }) {
  const id = cv.addMemo("", at ? flow.screenToFlowCoordinate(at) : center(140, 60));
  setTimeout(() => (document.querySelector(`[data-id="${id}"] textarea`) as HTMLElement | null)?.focus(), 80);
}
// 자료 추가 · ⌘K: 사이드바만 열고 탭 화면부터 보여 줌 (검색창은 자동으로 고르지 않음)
function openSearch() { spOpen.value = true; nextTick(fitSp); }
// 오른쪽 사이드바는 열기 버튼과 패널 안 닫기 버튼이 같은 자리에서 서로 바뀐다(#855). 누른 버튼이 사라지므로 키보드 초점을 새 버튼으로 옮긴다
function openSearchAtEdge() { openSearch(); nextTick(() => cview.value?.querySelector<HTMLElement>(".sph-close")?.focus({ preventScroll: true })); }
function closeSearch() { spOpen.value = false; nextTick(() => flowWrap.value?.querySelector<HTMLElement>(".float.fr")?.focus({ preventScroll: true })); }
// 생성하기(#832, docs/ai/agent-report.md 9장): 메모와 이어진 카드 묶음마다 보고서를 만든다. 지난 분석 화면은 카드 지적 라벨로만 연다
const reportBundles = computed(() => bundlesOf(cv.cards, cv.links));
const gen = computed(() => headerState(cv.readOnly, reportBundles.value.bundles));
const preview = ref<{ busy: boolean; error: string } | null>(null);
const reportSession = ref<ReportSession | null>(null);
const reportSessions = ref<ReportSessionSummary[]>([]);
const reportLoading = ref(false);
const reportError = ref("");
let reportAbort: AbortController | null = null;
let reportSeq = 0;  // 화면 차례. 캔버스를 바꾸거나 다른 보고서를 열면 늦게 온 앞 응답은 버린다

function stopReport() { reportAbort?.abort(); reportAbort = null; reportSeq++; }
function follow(seq: number) {
  return (s: ReportSession) => { if (seq === reportSeq) reportSession.value = s; };
}
async function refreshReports(canvasId = cv.canvasId) {
  try { const list = await listReportSessions(canvasId); if (canvasId === cv.canvasId) reportSessions.value = list; }
  catch (e) { if (canvasId === cv.canvasId) reportError.value = reportErrorMessage(e); }
}
/** 보고서 하나를 열고, 끝나지 않은 실행이 있으면 끝날 때까지 이어서 본다 */
async function openReport(reportId: string) {
  stopReport();
  const seq = reportSeq, ctrl = new AbortController(); reportAbort = ctrl;
  reportError.value = "";
  try { await resumeReport(reportId, { signal: ctrl.signal, onUpdate: follow(seq) }); if (seq === reportSeq) await refreshReports(); }
  catch (e) { if (seq === reportSeq && !ctrl.signal.aborted) reportError.value = reportErrorMessage(e); }
}
/** 보고서 탭: 목록을 읽고, 연 보고서가 없으면 맨 위 보고서를 연다 */
async function openReports() {
  view.value = "report";
  const canvasId = cv.canvasId;
  reportLoading.value = !reportSession.value;
  await refreshReports(canvasId);
  if (canvasId !== cv.canvasId) return;
  reportLoading.value = false;
  const top = reportSessions.value[0];
  if (!reportSession.value && top) void openReport(top.reportId);
}
function onGenerateClick() {
  if (gen.value.ready) preview.value = { busy: false, error: "" };
}
async function onGenerate(bundles: BundlePreview[]) {
  if (!preview.value || preview.value.busy) return;
  stopReport();
  const seq = reportSeq, ctrl = new AbortController(); reportAbort = ctrl;
  const canvasId = cv.canvasId;
  preview.value = { busy: true, error: "" };
  let started = false;
  try {
    await requestReports(canvasId, bundles, { signal: ctrl.signal, onUpdate: (s) => {
      if (!started) { started = true; preview.value = null; view.value = "report"; reportError.value = ""; void refreshReports(canvasId); }
      follow(seq)(s);
    } });
    if (seq === reportSeq) await refreshReports(canvasId);
  } catch (e) {
    if (ctrl.signal.aborted || seq !== reportSeq) return;
    // 시작 요청이 거절되면(400 C001 캔버스가 바뀜 등) 창을 열어 둔 채 문구를 보이고, 묶음은 지금 캔버스로 다시 계산된다
    if (!started && preview.value) preview.value = { busy: false, error: reportErrorMessage(e) };
    else reportError.value = reportErrorMessage(e);
  }
}

const dashPreview = ref<DashPreviewTarget | null>(null);
const dashPreviewLiveCardId = computed(() =>
  dashPreview.value ? (cv.cards.find((x) => x.kind === "dash" && x.panel === dashPreview.value!.panel)?.id ?? null) : null,
);
watch(() => cv.canvasId, () => {
  dashPreview.value = null;
  clearTimeout(docHlTimer);
  cv.openDocReport(null);
  cv.setDocHighlight(null);
});

// 근거 ID → 대시보드 근거는 분석 당시 차트 미리보기 창(#483), 표·문서 근거는 캔버스 카드로 이동 · 강조(#494, #524)
let docHlTimer = 0;
let docHlSeq = 0;
watch(() => cv.docHighlight, (hl) => {
  clearTimeout(docHlTimer);
  if (!hl) return;
  const seq = ++docHlSeq;
  // 단위 로딩 완료(ready) 시점부터 4.5초 강조. 로딩 중(ready === false)엔 안전망 20초 뒤 해제
  const ms = hl.ready === false ? 20_000 : 4500;
  docHlTimer = window.setTimeout(() => { if (seq === docHlSeq) cv.setDocHighlight(null); }, ms);
});
function focusCite(raw: string, ctx?: CiteContext) {
  const c = stripCiteBrackets(raw);
  if (c.startsWith("dash:")) {
    const parsed = parseDashCite(c);
    if (parsed) {
      // 공시=서버, 분석=로컬 조합에서는 분석 스냅샷(analysisId)이 없으므로 기존 캔버스 카드 이동을 유지한다
      if (useServerSpecs() && ctx?.analysisId == null) {
        const liveId = cv.cards.find((x) => x.kind === "dash" && x.panel === parsed.panel)?.id;
        if (liveId) { focusCard(liveId); return; }
      }
      dashPreview.value = {
        cite: raw,
        panel: parsed.panel,
        series: parsed.row,
        period: parsed.period,
        analysisId: ctx?.analysisId ?? null,
        asOfDate: ctx?.asOfDate ?? null,
        quarter: ctx?.quarter ?? null,
      };
    }
    return;
  }
  let id: string | undefined;
  const parsedDoc = parseDocCite(c);
  if (parsedDoc) { id = cv.cards.find((x) => x.kind === "doc" && x.docId === parsedDoc.docId)?.id; }
  else { const [tid, cell] = c.split("#"), r = +(cell?.match(/r(\d+)/)?.[1] ?? -1);
    id = (cv.cards.find((x) => x.kind === "table" && x.tableId === tid && x.rows.includes(r)) ?? cv.cards.find((x) => x.kind === "table" && x.tableId === tid))?.id; }
  if (id) {
    focusCard(id);
    if (parsedDoc && (parsedDoc.figureIdx !== undefined || parsedDoc.unitId)) {
      cv.setDocHighlight({
        cardId: id,
        figureIdx: parsedDoc.figureIdx,
        unitId: parsedDoc.unitId,
        ready: !parsedDoc.unitId,
        token: ++docHlSeq,
      });
    }
  }
}
/**
 * AI 카드(요약 · 애널리스트 의견)의 근거 구간을 눌렀을 때(#628, #658): 그 근거 카드로 캔버스를 옮겨 잠깐 강조한다.
 * 문서 근거면 검토 화면의 근거 이동과 같은 방식으로 그 대목(수치 · 단위)을 카드 안에서 강조한다. 표는 카드까지만 간다(칸 강조는 아직 없음)
 */
function focusEvidence(cardId: string, cite?: string) {
  if (!cv.cards.some((c) => c.id === cardId)) return;
  focusCard(cardId);
  const doc = cite ? parseDocCite(stripCiteBrackets(cite)) : null;
  if (doc && (doc.figureIdx !== undefined || doc.unitId)) {
    cv.setDocHighlight({ cardId, figureIdx: doc.figureIdx, unitId: doc.unitId, ready: !doc.unitId, token: ++docHlSeq });
  }
}
function jumpFromDashPreview(cardId: string) {
  dashPreview.value = null;
  focusCard(cardId);
}
function focusCard(id: string) {
  stopFollowingByUser();
  view.value = "canvas";
  cv.focus = id; selectCard(id);
  nextTick(() => flow.fitView({ nodes: [id], padding: 0.6, duration: 300, maxZoom: 1.1 }));
  setTimeout(() => { if (cv.focus === id) cv.focus = null; }, 2000);
}

// 자동 배치: 연결된 묶음 안에서는 왼쪽→오른쪽(근거 오른쪽 맞춤 · 파생 세로 가운데, 곡선도 카드와 겹치지 않도록 열 간격·긴 선 회피 확보), 서로 연결되지 않은 묶음·독립 카드는 가로로 나란히 배치
function nodeSize(id: string, kind?: string) {
  const d = flow.findNode(id)?.dimensions;
  const fb = defaultCardSize(kind);
  return { width: d && d.width > 0 ? d.width : fb.width, height: d && d.height > 0 ? d.height : fb.height };
}
/**
 * 자동 배치 규칙으로 카드를 다시 놓는다.
 *
 * @param ids 이 카드들만 놓는다(AI 배치 묶음, #677). 묶음의 왼쪽 위를 시작점으로 써서 다른 카드는 움직이지 않는다.
 *            없으면 캔버스 전체를 기본 시작점에서 놓는다(자동 배치 버튼). 묶음만 놓을 때는 되돌리기 기록에 넣지 않는다:
 *            AI 카드 구성은 놓기 한 번으로 되돌아간다(#614)
 */
function layoutCards(ids?: string[]) {
  const only = ids ? new Set(ids) : null;
  const cards = only ? cv.cards.filter((c) => only.has(c.id)) : cv.cards;
  if (!cards.length) return;
  const cardById = new Map(cv.cards.map((c) => [c.id, c]));
  const layoutEdges: LayoutEdge[] = [];
  for (const c of cards) {
    if (c.kind === "compare" || c.kind === "chart") for (const s of c.sources) layoutEdges.push({ source: s, target: c.id });
  }
  for (const l of cv.links) {
    const evPair = !l.memo ? matchDashEvidencePair(cardById.get(l.source), cardById.get(l.target)) : null;
    if (evPair) layoutEdges.push({ source: evPair.table.id, target: evPair.dash.id });
    else layoutEdges.push({ source: l.source, target: l.target });
  }
  const origin = only ? { x: Math.min(...cards.map((c) => c.x)), y: Math.min(...cards.map((c) => c.y)) } : undefined;
  const positions = computeAutoLayout(
    cards.map((c) => ({ id: c.id, kind: c.kind })),
    layoutEdges,  // 묶음 밖 카드에 닿는 선은 computeAutoLayout이 무시한다
    (id, kind) => nodeSize(id, kind),
    origin,
  );
  for (const [id, pos] of positions) {
    if (only) cv.settle(id, pos.x, pos.y);
    else cv.move(id, pos.x, pos.y);
  }
}
function arrange() {
  stopFollowingByUser();
  layoutCards();
  setTimeout(() => { flow.updateNodeInternals(); flow.fitView({ padding: 0.1, duration: 300 }); }, 200); // ponytail: Vue Flow가 위치를 반영할 때까지 고정 지연. 어긋나면 늘리기
}

// ---- 하단 중앙바 ↔ AI 프롬프트 입력창 (#528, #527 PR #532 계약) ----
const promptOpen = ref(false);
// 툴바 자리(#738): stella 입력창이 열리면 하단 가로 툴바를 숨기지 않고 캔버스 왼쪽에 세로로 옮긴다.
// 늘 왼쪽이라 오른쪽 자료 검색을 열고 닫아도 자리가 바뀌지 않는다. 보기 전용은 입력창이 열리지 않아 늘 하단
type DockMode = "bottom" | "side";
const DOCK_POS = { bottom: "bottom-center", side: "top-left" } as const;
const dockMode = computed<DockMode>(() => !promptOpen.value || cv.readOnly ? "bottom" : "side");
// 지금 그려져 있는 툴바의 자리. 자리가 바뀌면 이전 툴바가 제자리에서 사라진 뒤(out-in) 들어오는 툴바가 이 값을 바꿔
// 패널을 옮긴다(나가는 툴바가 새 자리에서 사라지거나, 하단 말풍선 · 고른 카드가 세로 자리에 잠깐 뜨지 않게)
const dockShown = ref<DockMode>(dockMode.value);
const dockSide = computed(() => dockShown.value !== "bottom");
function onDockBeforeEnter(el: Element) { dockShown.value = (el as HTMLElement).dataset.mode as DockMode; }
// stella 층(고른 카드 · 말풍선 · 입력창) 자리: 가로는 캔버스 영역에 맞춰 사이드바가 열리고 닫혀도 입력창 · 말풍선이 캔버스 가운데에 오고,
// 높이는 세로 툴바를 위쪽 도구와 이 층 사이 띠의 가운데에 두는 데 쓴다. 층이 떠 있을 때만 재고, 층 · 캔버스 크기가 바뀔 때 다시 잰다
const promptLayer = useTemplateRef<HTMLElement>("promptLayer");
const flowWrap = useTemplateRef<HTMLElement>("flowWrap");
const stellaBox = reactive({ h: 0, left: 0, right: 0, sayMax: 0 });
function measureStella() {
  const layer = promptLayer.value, wrap = flowWrap.value;
  if (!layer || !wrap) return;
  const r = wrap.getBoundingClientRect();
  stellaBox.h = layer.offsetHeight;  // offsetHeight: 들어오는 애니메이션(transform)에 흔들리지 않음
  stellaBox.left = Math.round(r.left);
  stellaBox.right = Math.round(document.documentElement.clientWidth - r.right);
  // 말풍선이 길어도 세로 툴바가 띠에 다 들어가게, 띠에서 툴바 · 말풍선 밖 층 높이를 뺀 만큼만 말풍선을 키운다(넘치면 말풍선 안에서 스크롤). 툴바와 가로로 겹칠 때만.
  // 띠 위 여백 · 툴바 높이는 세로 툴바가 그려져 있을 때 읽는다. 말풍선 밖 높이는 말풍선 최대 높이와 무관해 다시 재도 값이 흔들리지 않는다
  const panel = wrap.querySelector<HTMLElement>(".dock-slot.side"), bar = panel?.querySelector<HTMLElement>(".dockbar");
  if (!panel || !bar) return;
  const gap = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--space-3")) || 12;
  // 툴바(캔버스 왼쪽 끝)와 stella 줄(캔버스 가운데)이 가로로 떨어져 있으면 서로 가릴 일이 없어 줄이지 않는다(말풍선은 40vh까지).
  // 말풍선 · 고른 카드는 입력창 폭 안이라 [stella · 입력창 · 닫기] 줄의 왼쪽 끝과만 견주면 된다
  const row = layer.querySelector<HTMLElement>(".prompt-row");
  if (!row || bar.getBoundingClientRect().right + gap <= row.getBoundingClientRect().left) { stellaBox.sayMax = 0; return; }
  const say = layer.querySelector<HTMLElement>(".stella-say")?.offsetHeight ?? 0;
  stellaBox.sayMax = Math.max(0, Math.floor(wrap.clientHeight - parseFloat(getComputedStyle(panel).marginTop) - gap - bar.offsetHeight - (stellaBox.h - say)));
}
let stellaRO: ResizeObserver | null = null;
watch(promptLayer, (el) => {
  stellaRO?.disconnect(); stellaRO = null;
  if (!el) return;
  measureStella();  // 첫 그림부터 캔버스 가운데에(관찰 콜백을 기다리지 않음)
  if (typeof ResizeObserver === "undefined" || !flowWrap.value) return;
  stellaRO = new ResizeObserver(measureStella);
  stellaRO.observe(el);
  stellaRO.observe(flowWrap.value);  // 사이드바 열기 · 닫기 · 폭 조정 · 창 크기 변경은 캔버스 크기를 바꾼다
}, { flush: "post" });
onUnmounted(() => stellaRO?.disconnect());
watch(dockShown, () => nextTick(measureStella));  // 세로 툴바가 막 그려졌을 때 툴바 높이를 읽어 말풍선 최대 높이를 정한다
const promptText = ref("");
const promptBusy = ref(false);
const promptJobStatus = ref<Job["status"] | null>(null);
const promptElapsed = ref(0);
// stella가 지금 권하는 것(인사 · 빈 입력창의 흐린 예시 힌트). stella는 카드 구성만 실행한다(#658)
const stellaRec = ref<StellaRecommend>(recommendPrompt());
const promptBar = useTemplateRef<{ focusBox: () => void }>("promptBar");
const promptFeedback = ref<PromptFeedback | null>(null);
const promptResult = ref<StellaResult | null>(null);
const pendingPromptSave = ref<(ApplyPromptLayoutResult & {
  plan: PromptLayoutPlan;
  retryableFlush: boolean;
}) | null>(null);
// stella 말풍선: 질문 · 추천 · 진행 · 결과 · 오류를 모두 여기서 말한다(입력창 안 안내 문구와 위쪽 토스트 대신)
const stella = computed(() => stellaSay({
  busy: promptBusy.value, jobStatus: promptJobStatus.value, elapsedSec: promptElapsed.value, quarter: cv.pageQuarter,
  feedback: promptFeedback.value, retryLabel: pendingPromptSave.value ? "다시 저장" : undefined,
  result: promptResult.value, recommend: stellaRec.value,
  aiNote: aiNoteDue.value ? EXTERNAL_AI_STELLA_NOTICE : undefined,
}));
// 외부 AI 전송 안내(#290, #628): 이 브라우저에서 처음 한 번만 말풍선으로 알린다. 말한 순간 기록하고, 그 입력창이 닫힐 때까지는 계속 보인다
const aiNoteDue = ref(!aiNoteSeen());
watch(() => promptOpen.value && !!stella.value.note, (shown) => { if (shown) markAiNoteSeen(); });
watch(promptOpen, (open) => { if (!open && aiNoteSeen()) aiNoteDue.value = false; });
// 결과 말풍선의 연결 이유를 펼쳤는지. 새 말이 오면 다시 접는다
const sayMore = ref(false);
watch(() => stella.value.text, () => { sayMore.value = false; });
// 접혀 있을 때는 연결 앞 3개만, 펼치면 전부(이유와 함께)
const SAY_LINES = 3;
const sayLines = computed(() => { const l = stella.value.lines ?? []; return sayMore.value ? l : l.slice(0, SAY_LINES); });
const sayHidden = computed(() => Math.max(0, (stella.value.lines?.length ?? 0) - SAY_LINES));
// 결과 말풍선이 떠 있고 입력할 것이 없을 때: 빈 입력창이 결과와 같은 무게로 보이지 않게 쉬게 한다
const promptResting = computed(() => !!promptResult.value && !promptBusy.value && !promptText.value.trim());
const promptBtn = ref<HTMLButtonElement | null>(null);
let promptCtl: AbortController | null = null;
let promptTimer = 0;
let promptNoticeTimer = 0;
// 입력창이 닫힌 동안 끝난 카드 구성 결과(#808): 다시 열 때 지우지 않고 보여 주며, 그때까지 별 위 말풍선이 알린다
const promptUnseen = ref(false);
let promptCanceledByUser = false;
let restorePromptFocus = false;

function stopPromptTimer() {
  clearInterval(promptTimer);
  promptTimer = 0;
}
function showPromptResult(result: StellaResult | null) {
  promptResult.value = result;
  clearTimeout(promptNoticeTimer);
  promptUnseen.value = !!result && !promptOpen.value;
  // 연결 이유가 없을 때만 자동 닫힘, 연결 이유가 있으면 사용자가 확인 후 직접 닫을 수 있게 유지한다(#528).
  // 닫힌 동안에는 세지 않고, 다시 열어 보여 줄 때부터 센다(#808)
  if (result && !result.reasons.length && !promptUnseen.value) {
    promptNoticeTimer = window.setTimeout(() => { promptResult.value = null; }, 4500);
  }
}
function finalizePromptPlacement(
  plan: PromptLayoutPlan,
  applied: ApplyPromptLayoutResult,
  sid: string,
  cid: string,
) {
  promptText.value = "";
  pendingPromptSave.value = null;
  // 말풍선은 제목(무엇을 했는지) → 보조 줄(기준일) → 연결 목록 순으로 그린다. 기준일은 제목 문장에서 떼어 보조 줄로
  const baseMsg = applied.linkIds.length
    ? `카드 ${applied.cardIds.length}장, 연결 ${applied.linkIds.length}개를 자동 배치했습니다.`
    : `카드 ${applied.cardIds.length}장을 자동 배치했습니다.`;
  const summary = applied.skipped ? `${baseMsg} 일부 ${applied.skipped}건은 불러오지 못해 건너뛰었습니다.` : baseMsg;
  const reasons = applied.linkReasons.map((r) => {
    const from = cv.cardTitle(r.sourceId), to = cv.cardTitle(r.targetId);
    return { label: `${from} → ${to}`, from, to, reason: r.reason };
  });
  showPromptResult({ summary, ...(plan.asOfDate ? { meta: `기준 ${plan.asOfDate}` } : {}), reasons });
  // 정렬은 저장 전에 끝났다(settlePromptPlacement). 여기서는 새 묶음을 화면에 맞춰 보여 주고, 저장 뒤 커진 카드만 살핀다
  const placed = promptPlacedIds(applied);
  setTimeout(() => {
    if (cv.sessionId !== sid || cv.canvasId !== cid) return;
    flow.updateNodeInternals();
    flow.fitView({ nodes: placed, padding: 0.25, duration: 300, maxZoom: 1.1 });
  }, 200); // ponytail: Vue Flow가 옮긴 위치를 반영할 때까지 고정 지연(자동 배치와 같은 값)
  resettleAfterSave(placed, sid, cid);
}
type SizeMap = Map<string, { width: number; height: number }>;
/** 저장 전 정렬에 쓴 카드 크기(묶음 ID 목록 → 크기). 저장 뒤 크기가 바뀌었는지 견줄 때 쓴다(#712) */
const settledSizes = new Map<string, SizeMap>();
function measuredSizes(ids: string[]): SizeMap {
  const out: SizeMap = new Map();
  for (const id of ids) {
    const d = flow.findNode(id)?.dimensions;
    if (d && d.width > 0) out.set(id, { width: d.width, height: d.height });
  }
  return out;
}
function sameSizes(a: SizeMap, b: SizeMap): boolean {
  if (a.size !== b.size) return false;
  for (const [id, s] of a) {
    const t = b.get(id);
    if (!t || Math.abs(t.width - s.width) > 1 || Math.abs(t.height - s.height) > 1) return false;
  }
  return true;
}
/**
 * 저장 뒤 크기가 바뀐 카드가 있으면 새 묶음을 한 번만 다시 정렬하고 저장한다(#712).
 * 비교 카드는 저장해야 결과 표를 계산하므로, 저장 전 정렬은 안내 문구 높이로 놓는다. 결과 표가 그려져 커지면 여기서 맞춘다.
 * 저장 전 정렬을 못 했으면(크기 재기 시간 초과) 크기가 자리 잡은 뒤 한 번 정렬한다.
 * 그사이 사용자가 묶음의 카드를 옮겼거나 4초 안에 크기가 자리 잡지 않으면 그대로 둔다.
 */
function resettleAfterSave(placed: string[], sid: string, cid: string) {
  const key = placed.join(",");
  const used = settledSizes.get(key);
  settledSizes.delete(key);
  const posOf = () => new Map(cv.cards.filter((c) => placed.includes(c.id)).map((c) => [c.id, `${c.x},${c.y}`]));
  const startPos = posOf();
  const deadline = performance.now() + 4000;
  let prev = measuredSizes(placed);
  let stable = 0;
  const tick = () => {
    if (cv.sessionId !== sid || cv.canvasId !== cid) return;
    const pos = posOf();
    if ([...startPos].some(([id, p]) => pos.get(id) !== p)) return;  // 사용자가 옮겼거나 지웠다
    const now = measuredSizes(placed);
    stable = sameSizes(now, prev) ? stable + 1 : 0;
    prev = now;
    if (now.size === placed.length && stable >= 2 && (!used || !sameSizes(now, used))) {
      flow.updateNodeInternals(placed);
      layoutCards(placed);
      cv.flush().catch((err) => console.error(err));
      setTimeout(() => {
        if (cv.sessionId !== sid || cv.canvasId !== cid) return;
        flow.fitView({ nodes: placed, padding: 0.25, duration: 300, maxZoom: 1.1 });
      }, 200);
      return;
    }
    if (performance.now() < deadline) setTimeout(tick, 150);
  };
  setTimeout(tick, 150);
}
/** AI 카드 구성으로 새로 놓은 묶음(프롬프트 메모 포함, #677) */
function promptPlacedIds(applied: ApplyPromptLayoutResult): string[] {
  return applied.memoId ? [applied.memoId, ...applied.cardIds] : applied.cardIds;
}
/**
 * 새 묶음만 화면에 그려진 실제 크기로 자동 배치 규칙에 맞춰 다시 놓는다(#677). 저장하기 전에 부른다(#712):
 * 놓기 전 크기는 추정값이라 저장을 기다리는 동안 겹친 배치가 보이고, 저장 뒤에 놓으면 그 사이 화면을 떠났을 때 정렬이 빠진다.
 * 옮긴 자리는 settle로 같은 저장 묶음에 실리고 되돌리기 기록에는 남지 않는다(#614). 사용자가 놓은 기존 카드는 움직이지 않는다.
 *
 * @returns 정렬했으면 true. 제한 시간 안에 크기를 재지 못했거나 화면을 떠났으면 false(추정 크기 배치를 그대로 둔다)
 */
async function settlePromptPlacement(applied: ApplyPromptLayoutResult, stillSame: () => boolean): Promise<boolean> {
  const placed = promptPlacedIds(applied);
  if (!placed.length) return false;
  await nextTick();
  const measured = () => placed.every((id) => (flow.findNode(id)?.dimensions.width ?? 0) > 0);
  const deadline = performance.now() + 1500;
  while (!measured() && performance.now() < deadline) {
    await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    if (!stillSame()) return false;
  }
  if (!stillSame() || !measured()) return false;
  flow.updateNodeInternals(placed);
  settledSizes.set(placed.join(","), measuredSizes(placed));
  layoutCards(placed);
  return true;
}
// stella 아이콘 · / : 입력창을 화면 아래에 연다
function openPrompt() {
  if (cv.readOnly || !PROMPT_ENABLED) return;
  view.value = "canvas";
  if (promptOpen.value) { promptBar.value?.focusBox(); return; }
  // 진행 중에 닫았으면(세로 툴바의 [요약] 등) 진행 상태 · 취소 버튼 그대로 다시 연다. 문장 · 결과는 건드리지 않는다
  if (promptBusy.value) { promptOpen.value = true; return; }
  // 닫힌 동안 끝난 결과는 지우지 않고 그대로 보여 준다(#808). 이미 본 결과면 새로 연다
  const unseen = promptUnseen.value ? promptResult.value : null;
  promptFeedback.value = null; pendingPromptSave.value = null;
  // 새로 열면 빈 입력창으로 시작한다. 예시는 값이 아니라 흐린 힌트로만 보이고 Tab으로 채운다(#739)
  stellaRec.value = recommendPrompt(); promptText.value = "";
  promptOpen.value = true;
  showPromptResult(unseen);
}
function clearPromptFeedback() { promptFeedback.value = null; pendingPromptSave.value = null; if (promptResult.value) showPromptResult(null); }
function closePrompt(restoreFocus = true) {
  restorePromptFocus = restoreFocus && promptOpen.value;
  promptOpen.value = false;
}
function onDockAfterEnter() {
  if (!promptOpen.value && restorePromptFocus) {
    restorePromptFocus = false;
    // 포커스는 스텔라로 돌려준다. 키보드 포커스 표시는 옅은 토큰(--focus-ring-soft)으로 보인다
    promptBtn.value?.focus();
  }
}
function cancelPromptJob() {
  if (!promptCtl) return;
  promptCanceledByUser = true;
  promptCtl.abort();
  promptCtl = null;
  promptBusy.value = false;
  promptJobStatus.value = null;
  stopPromptTimer();
}
// ---- 하단 중앙바 Agent 버튼(#658): [요약](요약 Agent) | [애널리스트](애널리스트 Agent) ----
// 두 Agent는 별개이고 버튼 자리와 실행 흐름(저장 → 시작 → 폴링 → 놓기 → 저장)만 같다. 진행 · 취소 · 실패 · 회사 고르기 · 첫 전송 안내는 하단 바 위 말풍선(agentSay)이 말한다
const AI_NAME: Record<AiKind, string> = { summary: "AI 요약", analyst_view: "애널리스트 Agent" };
const AGENT_NOTE: Record<AiKind, { key: string; text: string }> = {
  summary: { key: SUMMARY_NOTE_KEY, text: EXTERNAL_AI_SUMMARY_NOTICE }, analyst_view: { key: ANALYST_NOTE_KEY, text: EXTERNAL_AI_ANALYST_NOTICE } };
const agentBusy = ref(false);
const agentKind = ref<AiKind>("summary");
const agentStatus = ref<Job["status"] | null>(null);
const agentElapsed = ref(0);
const agentFeedback = ref<PromptFeedback | null>(null);
const agentResult = ref("");
// 말풍선이 묻는 것: 첫 전송 안내 확인(확인해야 실행), 애널리스트 Agent의 대상 회사
const agentAsk = ref<{ type: "note"; kind: AiKind; company?: string } | { type: "company"; choices: string[] } | null>(null);
// regen: 카드의 다시 생성 아이콘으로 실행하는 대상(근거 카드 · 대상 카드 · 회사). 다시 생성 아이콘만 채우고, 실행이 시작되면 꺼내 쓰고 비운다(runAi).
// 하단 바 버튼은 늘 비우고 새로 시작하므로 남은 regen이 버튼 실행을 가로채지 않는다. 같은 종류의 실행에서만 쓴다(regenOf)
const regen = ref<Regen | null>(null);
const regenOf = (kind: AiKind) => regenFor(regen.value, kind);
// 카드는 놓았는데 저장에 실패함: 다시 저장은 결과를 다시 만들지 않고 저장만 한다
const aiSaveFailed = ref<{ kind: AiKind; cardId: string } | null>(null);
let agentCtl: AbortController | null = null;
let agentTimer = 0;
let agentResultTimer = 0;
let agentCanceledByUser = false;
// 실패 뒤 다시 시도가 같은 Agent · 회사(다시 생성이었으면 같은 대상 카드)로 다시 실행하도록 남긴다
let lastAi: { kind: AiKind; company?: string; regen: Regen | null } | null = null;
function stopAgentTimer() { clearInterval(agentTimer); agentTimer = 0; }
function showAgentResult(text: string) {
  agentResult.value = text;
  clearTimeout(agentResultTimer);
  if (text) agentResultTimer = window.setTimeout(() => { agentResult.value = ""; }, 4500);
}
const docOf = (id: string) => api.docs.get(id);
const agentEnabled = (kind: AiKind) => (kind === "summary" ? SUMMARY_ENABLED : ANALYST_VIEW_ENABLED);
/**
 * 버튼 상태: 두 버튼은 늘 보이고, 누를 수 없으면 그 이유(툴팁)를 돌려준다. 빈 문자열이면 누를 수 있다(비교하기 버튼과 같은 방식).
 * [요약]은 근거 카드 1장 이상, [애널리스트]는 IR · 뉴스 카드 1장 이상. 서버도 같은 조건을 다시 확인한다.
 */
const agentActions = computed(() => {
  const ids = pickedEvidence.value;
  const busy = agentBusy.value ? "Agent가 실행 중이에요" : "";
  const over = ids.length > SUMMARY_CARDS_MAX ? `카드는 ${SUMMARY_CARDS_MAX}장까지 고를 수 있어요` : "";
  return {
    summary: !SUMMARY_ENABLED ? "AI 요약은 준비 중이에요" : busy || (!ids.length ? "요약할 카드를 골라 주세요" : over),
    analyst: !ANALYST_VIEW_ENABLED ? "애널리스트 Agent는 준비 중이에요" : busy
      || (!ids.some((id) => isIrOrNewsCard(cv.cards.find((c) => c.id === id), docOf)) ? "IR 또는 뉴스 카드를 골라 주세요" : over),
  };
});
// 아이콘 버튼이라 툴팁 앞에 이름을 붙인다. 누를 수 없으면 이름 · 이유
const COMPARE_REASON = "공시 표 카드를 2장 이상 골라 주세요";
/**
 * 하단 중앙바 도구를 누른다(단축키 · 버튼 공통). 누를 수 없는 도구는 실행하지 않고, 툴팁과 같은 "이름 (단축키) · 이유"를 하단 바 위 말풍선으로 잠깐 알린다.
 * 선택 · 손 · 메모 · 자료 추가 · stella는 버튼이 직접 부른다(메모 단축키는 마우스 위치에 놓음).
 */
function pressDock(t: DockTool) {
  if (t !== "stamp") cancelAim();  // 다른 도구로 바꾸면 도장 찍을 준비를 거둔다(다음 클릭이 도장이 되지 않게)
  if (t === "select" || t === "hand") { tool.value = t; return; }
  if (t === "lens") { toggleLens(); return; }  // 보기 전용에서도 쓴다
  if (cv.readOnly) return;
  if (t === "memo") { if (cv.canEdit) addMemo(pointer ?? undefined); return; }
  if (t === "stamp") { if (cv.canEdit) { stampAim.value = null; stampMenu.value = !stampMenu.value; } return; }
  // stella 입력창이 열려 있으면(#738 세로 툴바) Agent 말풍선이 가려진다. 말풍선에 말할 일(이유 · 실행 · 묻기)은 입력창을 닫고 한다
  // 닫으면 포커스는 하단 바가 다시 그려진 뒤 스텔라 버튼으로 돌아간다(누른 세로 툴바 버튼이 사라지므로)
  if (promptOpen.value && (t === "summary" || t === "analyst" || (t === "compare" && !canCompare.value))) closePrompt();
  if (t === "compare") { if (canCompare.value) makeTable(); else showAgentResult(dockTip("compare", COMPARE_REASON)); return; }
  if (t === "summary" || t === "analyst") {
    const reason = agentActions.value[t];
    if (reason) { if (!agentBusy.value) showAgentResult(dockTip(t, reason)); return; }
    startFromDock(t === "summary" ? "summary" : "analyst_view");
  }
}
// ---- 돋보기(#741) ----
// 켜면 지금 고른 카드 한 장(있으면)부터 비춘다. 끄면 비추던 카드도 잊는다
function toggleLens() {
  stopFollowingByUser();  // 내 돋보기를 켜고 끄는 것은 직접 조작이라 따라가기를 그 자리에서 멈춘다(#965)
  lensOn.value = !lensOn.value; lensPinned.value = false;
  lensId.value = lensOn.value ? (active.value ?? (cv.selected.length === 1 ? cv.selected[0] : null)) : null;
  lensFreeAt.value = null;  // 다시 켜면 기본 자리부터
  if (lensOn.value) lensAt.value = "left";
}
// 창 자리: 기본은 캔버스 왼쪽 아래. 세로 툴바(#738)가 있으면 그 오른쪽, 하단 바 · stella 층(입력창 · 말풍선 · 고른 카드)과 가로로 겹치면 그 위,
// 오른쪽이면 배율 표시 자리 위. 비추는 카드를 가리면 반대쪽으로 옮긴다(lensSide)
const lensAt = ref<"left" | "right">("left");
const lensPos = reactive({ x: 16, y: 16, b: 16, max: 0 });
// 창 머리를 끌어 옮긴 자리(캔버스 영역 기준, #866). 있으면 위 자동 자리 대신 여기에 두고, 카드를 바꾸거나 화면을 움직여도 지킨다
const lensFreeAt = ref<{ x: number; y: number } | null>(null);
function moveLens(x: number, y: number) {
  const w = flowWrap.value?.getBoundingClientRect(); if (!w) return;
  lensFreeAt.value = { x: x - w.left, y: y - w.top };
  placeLensNow();  // 자리를 바로 맞춰 첫 움직임에서 옛 좌표로 깜빡이지 않게
}
let lensRaf = 0;
function placeLens() { if (!lensRaf) lensRaf = requestAnimationFrame(placeLensNow); }
function placeLensNow() {
  lensRaf = 0;
  const wrap = flowWrap.value, el = wrap?.querySelector<HTMLElement>(".lens:not(.lens-fade-leave-active)");
  if (!wrap || !el) return;
  const gap = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--space-4")) || 16;
  const w = wrap.getBoundingClientRect(), lw = el.offsetWidth, lh = el.offsetHeight;
  if (lensFreeAt.value) {
    const body = el.querySelector<HTMLElement>(".lens-body");
    const full = lh + (body ? body.scrollHeight - body.clientHeight : 0);  // 줄어든 창도 본래 높이로 잰다
    const at = lensFree(lensFreeAt.value, { w: lw, h: full }, { w: w.width, h: w.height }, gap);
    Object.assign(lensPos, at);  // 바란 자리(lensFreeAt)는 그대로 두어, 사이드바를 닫으면 두었던 곳으로 돌아온다
    return;
  }
  const bar = dockSide.value ? wrap.querySelector(".dock-slot.side .dockbar")?.getBoundingClientRect() : null;
  // 아래에서 피할 것: 하단 바 줄 · stella 층의 줄들(화면 고정 층이라 같은 화면 좌표)
  const below = [...document.querySelectorAll<HTMLElement>(".dock-slot:not(.side) .dock-row, .prompt-layer :is(.prompt-row, .stella-say, .selchips)")]
    .map((n) => n.getBoundingClientRect()).filter((o) => o.height > 0);
  const top = Math.max(gap, ...[...wrap.querySelectorAll<HTMLElement>(".vue-flow__panel.top:not(.dock-slot)")].map((n) => n.getBoundingClientRect().bottom - w.top + gap / 2));
  const place = (side: "left" | "right") => {
    const x = side === "left" && bar ? bar.right - w.left + gap : gap;
    const l = side === "left" ? w.left + x : w.right - x - lw;
    let b = side === "right" ? gap + 44 : gap;  // 오른쪽 아래는 배율 표시(.zoom) 자리를 비운다
    for (const o of below) if (o.left < l + lw && o.right > l) b = Math.max(b, w.bottom - o.top + gap);
    return { x, b, box: { left: l, right: l + lw, bottom: w.bottom - b, top: w.bottom - b - lh } };
  };
  const p = { left: place("left"), right: place("right") };
  const card = shownLensId.value ? wrap.querySelector(lensNodeSelector(shownLensId.value))?.getBoundingClientRect() ?? null : null;
  // 이동해 온 동안 · 돌아가는 동안은 쪽을 지킨다(#894): 창이 새로 그려지면 [돌아가기]가 자리를 옮기고 키보드 포커스를 잃는다
  const side = lensHome.value || lensReturning ? lensAt.value : lensAt.value = lensSide(lensAt.value, { left: p.left.box, right: p.right.box }, card);
  Object.assign(lensPos, { x: p[side].x, b: p[side].b, max: Math.max(160, w.height - top - p[side].b) });
}
const lensCard = computed(() => cv.cards.find((c) => c.id === shownLensId.value));
watch([lensShown, shownLensId, dockShown, promptOpen, () => stellaBox.h, () => flow.viewport.value, lpOpen, spOpen, () => cv.selected.length, () => lensCard.value && [lensCard.value.x, lensCard.value.y]],
  () => { if (lensShown.value) nextTick(placeLens); });
// 하단 바 위 말풍선의 말: 진행 > 묻기 > 실패 > 결과 순. 말할 것이 없으면 null(말풍선을 숨긴다)
const agentSay = computed(() => {
  const k = agentKind.value;
  if (agentBusy.value) return { tone: "busy", text: (k === "summary" ? summaryProgressMessage : analystViewProgressMessage)(agentStatus.value, agentElapsed.value),
    sub: `${AI_NAME[k]} · 기준: ${cv.pageQuarter} · ${formatElapsed(agentElapsed.value)}` };
  const a = agentAsk.value;
  if (a?.type === "note") return { tone: "ask", text: `${AI_NAME[a.kind]} 첫 실행이에요`, sub: AGENT_NOTE[a.kind].text };
  if (a?.type === "company") return { tone: "ask", text: "어느 회사 기준으로 볼까요?", sub: "다른 회사 카드는 비교 근거로만 써요" };
  const f = agentFeedback.value;
  if (f) return { tone: f.kind === "error" ? "error" : "warn", text: f.text, retry: f.kind === "error" ? (aiSaveFailed.value ? "다시 저장" : "다시 시도") : undefined };
  if (agentResult.value) return { tone: "info", text: agentResult.value };
  return null;
});
/**
 * Agent 버튼 · 다시 생성 아이콘: 처음이면 전송 안내를 확인받고, 애널리스트 Agent는 대상 회사를 정한 뒤 실행한다.
 * 회사는 고른 IR · 뉴스 카드의 회사가 한 곳이면 그 회사, 없거나 여러 곳이면 묻는다(다시 생성은 지난 회사 그대로).
 */
function startAgent(kind: AiKind, company?: string) {
  if (agentBusy.value || !cv.canEdit) return;
  // 다시 생성(regen)도 연동 스위치는 본다: 서버 캔버스에서 로컬 예시 실행 번호로 카드 이벤트를 보내면 서버가 거절한다
  if (!agentEnabled(kind)) { regen.value = null; agentFeedback.value = { kind: "empty", text: `${AI_NAME[kind]} 실행은 준비 중이에요. 서버 연동이 끝나면 쓸 수 있어요.` }; return; }
  if (regen.value && regen.value.kind !== kind) regen.value = null;  // 다른 Agent의 다시 생성 대상은 쓰지 않는다
  const rg = regenOf(kind);
  if (!rg && agentActions.value[kind === "summary" ? "summary" : "analyst"]) return;
  agentFeedback.value = null; showAgentResult("");
  if (!aiNoteSeen(AGENT_NOTE[kind].key)) { agentAsk.value = { type: "note", kind, company }; return; }
  if (kind === "analyst_view" && !company) {
    const cards = (rg?.sources ?? pickedEvidence.value).flatMap((id) => cv.cards.filter((c) => c.id === id));
    const choices = rg?.company ? [rg.company] : companyChoices(cards, docOf);
    if (choices.length !== 1) { agentAsk.value = { type: "company", choices: choices.length ? choices : [...listedNames.value] }; return; }
    company = choices[0];
  }
  agentAsk.value = null;
  void runAi(kind, company);
}
/** 하단 바 [요약] · [애널리스트]: 남은 다시 생성 대상 · 묻기 · 저장 실패 상태를 비우고, 누른 Agent를 고른 카드로 새로 실행한다 */
function startFromDock(kind: AiKind) {
  if (agentBusy.value) return;
  regen.value = null; agentAsk.value = null; aiSaveFailed.value = null; agentFeedback.value = null;
  startAgent(kind);
}
function confirmAgentNote() {
  const a = agentAsk.value;
  if (a?.type !== "note") return;
  markAiNoteSeen(AGENT_NOTE[a.kind].key);
  agentAsk.value = null;
  startAgent(a.kind, a.company);
}
function dismissAgent() { agentAsk.value = null; agentFeedback.value = null; regen.value = null; aiSaveFailed.value = null; }
function cancelAgent() {
  if (!agentCtl) return;
  agentCanceledByUser = true;
  agentCtl.abort();
  agentCtl = null;
  agentBusy.value = false;
  agentStatus.value = null;
  stopAgentTimer();
}
function retryAgent() {
  if (aiSaveFailed.value) return void retryAiSave();
  if (!lastAi) return;
  regen.value = lastAi.regen;
  startAgent(lastAi.kind, lastAi.company);
}
/**
 * 다시 생성(카드 하단 아이콘): 입력창을 열지 않고 바로 그 카드의 Agent를 다시 실행한다.
 * 근거는 지금 근거 선으로 이어진 카드와 지난 실행에서 쓰지 못한 카드다. 애널리스트 Agent는 지난 실행의 회사를 그대로 쓰고,
 * 근거 선을 인용한 카드에만 긋기 때문에 지난 실행에 넣었지만 인용되지 않은 고른 카드도 다시 넣는다(analystRegenerateSources).
 *
 * @param cardId 다시 생성할 AI 요약 카드 · 애널리스트 Agent 카드
 */
function regenerateAi(cardId: string) {
  if (cv.readOnly || agentBusy.value) return;
  const c = cv.cards.find((x) => x.id === cardId);
  if (c?.kind !== "summary" && c?.kind !== "analyst_view") return;
  const state = c.kind === "summary" ? summaryRuns[runIdOf(c)] : analystViewRuns[runIdOf(c)];
  const last = typeof state === "object" ? state : null;
  const base = regenerateSources(cardId, cv.cards, cv.links, last);
  const sources = c.kind === "analyst_view" ? analystRegenerateSources(base, cv.cards, last as AnalystViewRun | null) : base;
  view.value = "canvas";
  aiSaveFailed.value = null; agentAsk.value = null;
  const company = last && "company" in last ? last.company : undefined;
  if (!sources.length) { regen.value = null; agentFeedback.value = { kind: "empty", text: "근거로 쓸 카드를 하나 이상 이어 주세요." }; return; }
  regen.value = { kind: c.kind, cardId, sources, company };
  startAgent(c.kind, company);
}
function finalizeAi(kind: AiKind, cardId: string, sid: string, cid: string) {
  regen.value = null;
  aiSaveFailed.value = null;
  showAgentResult(`${AI_NAME[kind]} 카드를 만들었어요.`);
  clearSel();
  // 새 카드로 옮겨 가며 고르는 것은 앱이 하는 일이라, 그 뒤에 "방금 만든 카드" 표시를 다시 켠다(#713)
  setTimeout(() => { if (cv.sessionId === sid && cv.canvasId === cid) { flow.updateNodeInternals(); focusCard(cardId); markFresh(cardId); } }, 200);
}
/**
 * AI 카드 이벤트를 서버에 저장한다. 서버가 묶음을 거절해(4xx) 버렸으면 다시 보내도 저장되지 않으므로,
 * 화면을 서버 상태로 되돌리고 "rejected"를 돌려준다(다시 저장이 아니라 다시 실행해야 한다).
 */
async function saveAiCard(): Promise<"ok" | "retry" | "rejected"> {
  const rejected = cv.rejectedSeq;
  const saved = await cv.flush();
  if (cv.rejectedSeq === rejected) return saved ? "ok" : "retry";
  await cv.reloadFromServer();
  return "rejected";
}
const aiRejected = (kind: AiKind) => `서버가 ${AI_NAME[kind]} 카드를 받지 않아 화면을 서버 상태로 되돌렸어요. 다시 실행해 주세요.`;
const aiSaveError = (kind: AiKind) => cv.error || `${AI_NAME[kind]} 카드를 서버에 저장하지 못했습니다. 다시 저장해 주세요.`;
async function retryAiSave() {
  const f = aiSaveFailed.value;
  if (!f || agentBusy.value) return;
  const sid = cv.sessionId, cid = cv.canvasId;
  agentBusy.value = true; agentFeedback.value = null;
  try {
    const saved = await saveAiCard();
    if (cv.sessionId !== sid || cv.canvasId !== cid) return;
    if (saved === "ok") finalizeAi(f.kind, f.cardId, sid, cid);
    else if (saved === "rejected") { aiSaveFailed.value = null; agentFeedback.value = { kind: "error", text: aiRejected(f.kind) }; }
    else agentFeedback.value = { kind: "error", text: aiSaveError(f.kind) };
  } finally { agentBusy.value = false; }
}
/**
 * 요약 Agent 또는 애널리스트 Agent를 실행하고 카드를 놓는다. 두 Agent는 별개이고 흐름(저장 → 시작 → 폴링 → 놓기 → 저장)만 같다.
 * 같은 실행을 가리키는 카드가 이미 있으면(서버가 진행 중인 같은 실행을 돌려줬고 다른 탭 · 다른 사람이 먼저 놓음) 새로 놓지 않고 그 카드로 간다.
 *
 * @param company 애널리스트 의견의 대상 회사
 */
async function runAi(kind: AiKind, company?: string) {
  if (agentBusy.value || !cv.canEdit || !agentEnabled(kind) || (!regenOf(kind) && agentActions.value[kind === "summary" ? "summary" : "analyst"])) return;
  agentAsk.value = null;
  // 다시 생성 대상은 이 실행에서 꺼내 쓰고 바로 비운다(실패 · 취소 · 저장 실패 뒤에도 다음 버튼 실행을 가로채지 않게)
  const r = regenOf(kind);
  regen.value = null;
  lastAi = { kind, company, regen: r };
  const ids = [...(r?.sources ?? pickedEvidence.value)];
  if (!ids.some((id) => cv.cards.some((c) => c.id === id))) { agentFeedback.value = { kind: "error", text: "근거 카드가 캔버스에 없습니다. 카드를 다시 골라 주세요." }; return; }
  const sid = cv.sessionId, cid = cv.canvasId;

  stopFollowingByUser();
  agentFeedback.value = null;
  aiSaveFailed.value = null;
  agentKind.value = kind;
  agentBusy.value = true;
  agentStatus.value = "QUEUED";
  agentElapsed.value = 0;
  agentCanceledByUser = false;
  agentCtl?.abort();
  const ctl = agentCtl = new AbortController();
  const startedAt = Date.now();
  stopAgentTimer();
  agentTimer = window.setInterval(() => { agentElapsed.value = Math.floor((Date.now() - startedAt) / 1000); }, 1000);
  const stillSame = () => !ctl.signal.aborted && cv.sessionId === sid && cv.canvasId === cid;
  try {
    // 서버는 저장된 캔버스를 읽는다: 방금 만든 카드 · 고친 메모가 먼저 저장돼야 한다. 저장하지 못했으면 요청하지 않는다
    const synced = await cv.flush();
    if (!stillSame()) return;
    if (!synced) { agentFeedback.value = { kind: "error", text: cv.error || `캔버스 변경을 서버에 저장하지 못해 ${AI_NAME[kind]} 실행을 시작하지 않았어요. 다시 시도해 주세요.` }; return; }
    const sources = ids.map((id) => cv.cards.find((c) => c.id === id)).filter((c): c is Card => !!c);
    if (!sources.length) { agentFeedback.value = { kind: "error", text: "근거 카드가 캔버스에 없습니다. 카드를 다시 골라 주세요." }; return; }
    const opts = { signal: ctl.signal, asOfDate: cv.pageQuarter, titleOf: cv.cardTitle, allCards: cv.cards, links: cv.links,
      onProgress: (status: Job["status"]) => { if (stillSame()) agentStatus.value = status; } };
    let run: { id: string; skippedCardIds: string[]; warnings: string[] }, text: string, targets: string[];
    if (kind === "summary") {
      const s = await requestSummary(cid, sources, opts);
      if (!stillSame()) return;
      cacheSummary(s);
      // 근거 선은 쓰지 못한 카드(skippedCards)를 뺀 카드에만 긋는다(#627 계약 8.1)
      run = s; text = summaryText(s); targets = sources.filter((c) => !s.skippedCardIds.includes(c.id)).map((c) => c.id);
    } else {
      const a = await requestAnalystView(cid, sources, company ?? "", opts);
      if (!stillSame()) return;
      cacheAnalystView(a);
      // 근거 선은 결과의 evidenceCardIds 중 쓰지 못한 카드를 뺀 카드에만 긋는다(#657 D33)
      run = a; text = analystViewText(a); targets = linkTargets(a, cv.cards);
    }
    const runId = /^[1-9]\d*$/.test(run.id) ? Number(run.id) : run.id;
    const same = cv.cards.find((c) => c.kind === kind && runIdOf(c) === run.id);
    if (same) { finalizeAi(kind, same.id, sid, cid); return; }
    const alive = targets.filter((id) => cv.cards.some((c) => c.id === id));
    // 다시 생성은 같은 종류의 대상 카드에만 반영한다(다른 종류 카드에 결과를 덮어쓰지 않는다)
    let cardId = regenTarget(r, kind, cv.cards);
    if (cardId) {
      if (kind === "summary") cv.updateSummary(cardId, runId, text); else cv.updateAnalystView(cardId, runId, text);
      // 반영되지 않았으면(권한 · 카드 종류 등) 성공으로 알리지 않는다
      if (!updateApplied(cv.cards, cardId, run.id)) { agentFeedback.value = { kind: "error", text: cv.error || `${AI_NAME[kind]} 카드에 결과를 반영하지 못했어요. 다시 시도해 주세요.` }; return; }
      // 다시 생성에서 쓰지 못한 카드는 근거 선을 끊는다
      for (const l of cv.links.filter((x) => !x.memo && run.skippedCardIds.includes(x.source === cardId ? x.target : x.target === cardId ? x.source : ""))) cv.removeLink(l.id);
      // 이번 실행에서 쓴 카드 중 아직 이어지지 않은 카드는 근거 선을 긋는다. 이미 이어진 카드는 addLink가 건너뛴다
      for (const id of alive) cv.addLink(id, cardId);
    } else {
      const rect = (c: Card) => { const s = nodeSize(c.id, c.kind); return { x: c.x, y: c.y, width: s.width, height: s.height }; };
      const near = (alive.length ? alive : ids).flatMap((id) => cv.cards.filter((c) => c.id === id));
      const pos = placeBeside(near.map(rect), cv.cards.map(rect), defaultCardSize(kind));
      cardId = kind === "summary" ? cv.addSummary(runId, text, alive, pos) : cv.addAnalystView(runId, text, alive, pos);
    }
    if (!cardId) { agentFeedback.value = { kind: "error", text: cv.error || `${AI_NAME[kind]} 카드를 캔버스에 놓지 못했습니다.` }; return; }
    // 카드를 놓은 뒤에는 취소해도 되돌리지 않는다. 저장에 실패하면 다시 저장(aiSaveFailed)으로 같은 카드를 저장한다
    // 실패 뒤 다시 시도해도 카드가 하나 더 생기지 않게, 다시 시도의 대상을 놓은 카드로 바꿔 둔다
    lastAi = { kind, company, regen: { kind, cardId, sources: ids, company } };
    const saved = await saveAiCard();
    if (cv.sessionId !== sid || cv.canvasId !== cid) return;
    if (saved === "rejected") { lastAi = { kind, company, regen: r }; agentFeedback.value = { kind: "error", text: aiRejected(kind) }; return; }
    if (saved === "retry") {
      aiSaveFailed.value = { kind, cardId };
      agentFeedback.value = { kind: "error", text: aiSaveError(kind) };
      return;
    }
    finalizeAi(kind, cardId, sid, cid);
    if (run.skippedCardIds.length || run.warnings.length) showAgentResult(run.warnings[0] || `카드 ${run.skippedCardIds.length}장은 근거로 쓰지 못했습니다.`);
  } catch (err) {
    if (agentCanceledByUser || !stillSame()) return;
    agentFeedback.value = { kind: "error", text: kind === "summary" ? summaryErrorMessage(err) : analystViewErrorMessage(err) };
  } finally {
    if (agentCtl === ctl) {
      agentCtl = null;
      agentBusy.value = false;
      agentStatus.value = null;
      stopAgentTimer();
    }
  }
}
async function submitPrompt() {
  if (promptBusy.value || !cv.canEdit) return;
  if (!PROMPT_ENABLED) { promptFeedback.value = { kind: "empty", text: "AI 카드 구성은 준비 중이에요. 서버 연동이 끝나면 쓸 수 있어요." }; return; }
  const text = promptText.value.trim();
  if (!text || text.length > 500) return;

  stopFollowingByUser();
  pendingPromptSave.value = null;
  promptFeedback.value = null;
  promptBusy.value = true;
  promptJobStatus.value = "QUEUED";
  promptElapsed.value = 0;
  promptCanceledByUser = false;
  promptCtl?.abort();
  const ctl = promptCtl = new AbortController();
  const startedAt = Date.now();
  stopPromptTimer();
  promptTimer = window.setInterval(() => {
    promptElapsed.value = Math.floor((Date.now() - startedAt) / 1000);
  }, 1000);

  const sid = cv.sessionId;
  const cid = cv.canvasId;
  const stillSame = () => !ctl.signal.aborted && cv.sessionId === sid && cv.canvasId === cid;
  let held = false;

  try {
    const plan = await requestPromptLayout(cid, text, {
      signal: ctl.signal,
      pageQuarter: cv.pageQuarter,
      onProgress: (p) => { if (stillSame()) promptJobStatus.value = p.status; },
    });
    if (!stillSame()) return;
    if (!plan.cards.length) {
      promptOpen.value = true;
      promptFeedback.value = {
        kind: "empty",
        text: plan.warnings[0]
          || (plan.asOfDate
            ? `기준(${plan.asOfDate}) 이전에 입력과 맞는 자료를 찾지 못했습니다.`
            : "입력과 맞는 자료를 찾지 못했습니다."),
      };
      return;
    }

    // 놓기부터 정렬까지 자동 저장을 미루고 아래 flush 한 번으로 보낸다. 결과(성공 · 다시 저장)는 이 흐름이 처리한다(#712)
    cv.holdAutoFlush();
    held = true;
    const applied = await applyPromptLayout(cv, plan, {
      existingRects: () => cv.cards.map((c) => {
        const s = nodeSize(c.id, c.kind);
        return { x: c.x, y: c.y, width: s.width, height: s.height };
      }),
      isStillValid: stillSame,
    });
    if (!stillSame()) return;

    if (!applied.cardIds.length) {
      promptOpen.value = true;
      promptFeedback.value = {
        kind: "error",
        text: "응답에 포함된 자료를 캔버스에 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.",
      };
      return;
    }

    await settlePromptPlacement(applied, stillSame);
    if (!stillSame()) return;
    const saved = await cv.flush();
    if (!stillSame()) return;
    if (!saved) {
      pendingPromptSave.value = {
        plan,
        ...applied,
        retryableFlush: cv.error.includes("연결하지 못했습니다") || cv.queue.length > 0,
      };
      promptOpen.value = true;
      promptFeedback.value = {
        kind: "error",
        text: cv.error || "배치한 카드를 서버에 저장하지 못했습니다. 다시 저장해 주세요.",
      };
      return;
    }

    finalizePromptPlacement(plan, applied, sid, cid);
  } catch (err) {
    if (promptCanceledByUser || !stillSame()) return;
    promptOpen.value = true;
    promptFeedback.value = { kind: "error", text: promptLayoutErrorMessage(err) };
  } finally {
    if (held) cv.releaseAutoFlush();
    if (promptCtl === ctl) {
      promptCtl = null;
      promptBusy.value = false;
      promptJobStatus.value = null;
      stopPromptTimer();
    }
  }
}
async function retryPromptAction() {
  const pending = pendingPromptSave.value;
  if (!pending) {
    await submitPrompt();
    return;
  }
  if (promptBusy.value || !cv.canEdit) return;
  const sid = cv.sessionId;
  const cid = cv.canvasId;
  const stillSame = () => cv.sessionId === sid && cv.canvasId === cid;
  let held = false;

  promptBusy.value = true;
  promptFeedback.value = null;
  try {
    if (pending.retryableFlush) {
      const saved = await cv.flush();
      if (!stillSame()) return;
      if (!saved) {
        promptFeedback.value = {
          kind: "error",
          text: cv.error || "배치한 카드를 서버에 저장하지 못했습니다. 다시 저장해 주세요.",
        };
        return;
      }
      finalizePromptPlacement(pending.plan, pending, sid, cid);
      return;
    }
    // 4xx 거절로 묶음이 버려진 경우: 서버 상태로 정리한 뒤 같은 배치안을 다시 적용·저장한다
    if (SYNC_MODE === "server") await cv.reloadFromServer();
    if (!stillSame()) return;
    cv.holdAutoFlush();  // 다시 놓기부터 정렬까지 한 번에 저장한다(#712)
    held = true;
    const applied = await applyPromptLayout(cv, pending.plan, {
      existingRects: () => cv.cards.map((c) => {
        const s = nodeSize(c.id, c.kind);
        return { x: c.x, y: c.y, width: s.width, height: s.height };
      }),
      isStillValid: stillSame,
    });
    if (!stillSame()) return;
    await settlePromptPlacement(applied, stillSame);
    if (!stillSame()) return;
    const saved = await cv.flush();
    if (!stillSame()) return;
    if (!saved) {
      pendingPromptSave.value = {
        plan: pending.plan,
        ...applied,
        retryableFlush: cv.error.includes("연결하지 못했습니다") || cv.queue.length > 0,
      };
      promptFeedback.value = {
        kind: "error",
        text: cv.error || "배치한 카드를 서버에 저장하지 못했습니다. 다시 저장해 주세요.",
      };
      return;
    }
    finalizePromptPlacement(pending.plan, applied, sid, cid);
  } finally {
    if (held) cv.releaseAutoFlush();
    promptBusy.value = false;
  }
}

async function loadExample() {
  const ex = api.meta.example; if (!ex || !cv.canEdit) return;
  const same = sameCanvas(cv.sessionId);
  cv.clear();
  const ids: string[] = [];
  for (const e of ex.cards) {
    const t = await api.table(e.table_id);
    if (!same()) return;
    const cols = e.cols ?? t.cols.map((_, i) => i);
    ids.push(cv.addTableCard(e.table_id, e.rows ?? t.rows.map((r) => r.r), cols, e.vcol ?? cols[0]));
  }
  const cmpIds: (string | null)[] = [];
  for (const group of ex.compares) {
    for (const c of cv.cards) if (c.kind === "table") c.checked = group.includes(ids.indexOf(c.id));
    cmpIds.push(cv.createCompare());
  }
  for (const i of ex.charts ?? []) if (cmpIds[i]) cv.openCharts.add(cmpIds[i]!);
  const key: Record<string, string> = {};
  ex.cards.forEach((e, i) => (key[e.table_id] ??= ids[i]));
  for (const d of ex.docs) key[d] = cv.addDocCard(d);
  ex.memos.forEach((m, i) => (key[`memo:${i}`] = cv.addMemo(m.text, { x: 0, y: 0 }, m.author)));
  for (const [s, t] of ex.links) if (key[s] && key[t]) cv.addLink(key[s], key[t]);
  setTimeout(() => same() && arrange(), 500); // ponytail: 이벤트 전송(150ms)과 비교 결과 렌더 뒤 배치하도록 고정 지연
}
// 휴지통 메뉴: 전체 지우기 / 근거 부족 지우기(최신 분석에서 근거 부족(bad)으로 지적한 카드만 지움)
const trashOpen = ref(false);
const flaggedIds = computed(() => Object.keys(cv.flags).filter((id) => cv.flags[id].some((f) => f.level === "bad")));
function clearAll() { trashOpen.value = false; if (cv.cards.length && confirm("캔버스의 카드를 모두 지울까요?")) cv.clear(); }
function clearFlagged() {
  trashOpen.value = false;
  const ids = flaggedIds.value; if (!ids.length) return;
  if (confirm(`AI가 근거 부족으로 지적한 카드 ${ids.length}장을 지울까요?`)) { for (const id of ids) cv.remove(id); clearSel(); }
}

const zoom = computed(() => Math.round(flow.viewport.value.zoom * 100));
const showZoom = ref(false);
const editingZoom = ref(false);
const zoomDraft = ref(0);
const zoomInput = ref<HTMLInputElement>();
let zoomTimer: ReturnType<typeof setTimeout>;
function flashZoom() {
  showZoom.value = true;
  clearTimeout(zoomTimer);
  if (!editingZoom.value) zoomTimer = setTimeout(() => { showZoom.value = false; }, 950);
}
watch(zoom, () => {
  flashZoom();
});
onUnmounted(() => clearTimeout(zoomTimer));

function editZoom() {
  clearTimeout(zoomTimer);
  zoomDraft.value = zoom.value;
  editingZoom.value = true;
  nextTick(() => {
    zoomInput.value?.focus();
    zoomInput.value?.select();
  });
}

function finishZoomEdit(apply: boolean) {
  if (!editingZoom.value) return;
  const percent = zoomInput.value?.valueAsNumber ?? NaN;
  editingZoom.value = false;
  if (apply && Number.isFinite(percent)) {
    stopFollowingByUser();
    flow.zoomTo(Math.min(200, Math.max(20, percent)) / 100, { duration: 150 });
  }
  flashZoom();
}
// 트랙패드 핀치(ctrl+wheel)는 어디서든 브라우저 화면 확대를 막고 캔버스만 확대. 빈 캔버스는 Vue Flow가 처리하고,
// 카드의 스크롤 영역(.nowheel)은 Vue Flow가 건너뛰므로 커서 위치를 기준으로 직접 확대
function pinch(e: WheelEvent) {
  if (!e.ctrlKey) return;
  e.preventDefault();
  const t = e.target as Element, el = t.closest?.(".flow");
  if (!el || !t.closest(".nowheel")) return;
  const { x, y, zoom: z0 } = flow.viewport.value, r = el.getBoundingClientRect();
  const z = Math.min(2, Math.max(0.2, z0 * 2 ** (-e.deltaY * 0.02))), px = e.clientX - r.left, py = e.clientY - r.top;
  stopFollowingByUser();
  flow.setViewport({ x: px - (px - x) * z / z0, y: py - (py - y) * z / z0, zoom: z });
}
// Safari 핀치(gesture 이벤트): 캔버스 밖에서만 막음. 캔버스 안은 통과시켜야 Safari 15+가 ctrl+wheel을 보내 위 pinch가 캔버스만 확대
// ponytail: gesture만 보내는 Safari 14 이하는 캔버스 안 핀치가 화면을 확대함, 지원이 필요하면 gesturechange의 scale로 직접 확대
const noGesture = (e: Event) => { if (!(e.target as Element).closest?.(".flow")) e.preventDefault(); };
// 입력 중이거나 창(모달 · 달력 등 role=dialog) 안에 포커스가 있으면 캔버스 단축키(삭제 등)를 막는다(#553)
const typing = () => !!(document.activeElement as HTMLElement | null)?.closest("input,textarea,select,[contenteditable],[role=dialog]");

// ---- 서버 모드: 다른 사람 커서와 접속자 (docs/backend/api-spec.md 5.6) ----
const realtime = SYNC_MODE === "server";
/** 다른 사람 커서를 화면 좌표로 바꾼다(캔버스 좌표 × 확대 + 이동). 사람마다 색을 고정한다. */
const remoteCursors = computed(() => {
  const { x: vx, y: vy, zoom: z } = flow.viewport.value;
  return Object.entries(cv.cursors).map(([id, c]) => ({
    id, left: c.x * z + vx, top: c.y * z + vy, color: cv.toneOf(Number(id)).color, label: cv.nameOf(Number(id)),
    following: Number(id) === cv.followingUserId,
  }));
});
// ---- 협업자 화면 따라가기(#244, #637): 내 화면 알리기 · 대상 화면 맞추기 · 끝내기는 useCollaboratorFollow ----
const { onFollowStart, unfollow, stopByUser: stopFollowingByUser } = useCollaboratorFollow(flow, view, realtime,
  () => (lensOn.value ? lensId.value : null));
function zoomOutCanvas() { stopFollowingByUser(); flow.zoomOut({ duration: 150 }); }
function fitCanvas() { stopFollowingByUser(); flow.fitView({ padding: 0.1, duration: 300 }); }
function zoomInCanvas() { stopFollowingByUser(); flow.zoomIn({ duration: 150 }); }
/** 내 마우스 위치를 캔버스 좌표로 바꿔 보낸다(보내는 빈도는 연결 쪽에서 50ms로 제한). */
let pointer: { x: number; y: number } | null = null;  // 캔버스 위 마지막 마우스 위치(화면 좌표). / 키 메모 위치
function onPointerMove(e: MouseEvent) {
  pointer = (e.target as Element).closest?.(".flow") ? { x: e.clientX, y: e.clientY } : null;
  if (!resizingCard.value) cardResizeCursor.value = cardResizeEdge(e)?.cursor;
  if (!realtime) return;
  const p = flow.screenToFlowCoordinate({ x: e.clientX, y: e.clientY });
  cv.sendCursor(p.x, p.y);
}
function onCanvasLeave() {
  pointer = null;
  if (!resizingCard.value) cardResizeCursor.value = undefined;
}
/** 지금 고른 카드들: Shift로 여러 장 고른 것, 없으면 누른 카드 하나 */
const pickedIds = () => cv.selected.length ? cv.selected : active.value ? [active.value] : [];
// ---- 도구: 선택(V) = 빈 곳 끌기로 상자 선택(Shift면 더하기), 손(H) = 빈 곳 끌기로 화면 이동 ----
// 선택 도구에서도 Space+끌기 · 가운데/오른쪽 버튼 끌기로 화면 이동. 휠은 두 도구 모두 확대 · 축소
// Space는 Vue Flow 기본 처리(panActivationKeyCode)를 끄고 spaceDown으로 직접 다룸: Vue Flow는 입력창 안의 keyup을 무시해 Space 상태가 남음
// 상자는 Vue Flow 선택 기능을 꺼 두었으므로(카드 선택은 cv.selected로 직접 관리) 직접 그림
// 기본 도구는 손(H): 캔버스를 둘러보는 일이 가장 잦다. 손으로도 카드를 누르고 끌 수 있다
const tool = ref<"select" | "hand">("hand");
// ---- 도장(#245): [도장] 메뉴에서 고르면 찍을 준비(stampAim), 캔버스를 누른 자리에 찍는다. Esc · 오른쪽 클릭이면 취소 ----
const stampMenu = ref(false);
// 툴바가 자리를 옮기면(#738) 열어 둔 도장 메뉴는 닫는다(새 자리에서 저절로 다시 열리지 않게)
watch(dockMode, () => { stampMenu.value = false; });
const stampAim = ref<StampKind | null>(null);
// ---- stella 말 걸기(#740): 하단 바 stella 별 위 말풍선이 할 수 있는 일을 차례로 알린다 ----
// 작업을 방해하지 않게 조용히 할 때: 캔버스가 아니거나 · 보기 전용 · AI 준비 중 · stella 입력창이 열렸거나 진행 중 · 툴바가 세로 ·
// 하단 바 위 Agent 말풍선 · 고른 카드 목록 · 돋보기 · 도장 메뉴/찍을 준비 · 별에 마우스를 올림(툴팁) · 입력 중 · 화면이 숨겨짐
const chatIdx = ref(0);
const chatShow = ref(false);
const chatHover = ref(false);
const chatTyping = ref(false);
const pageHidden = ref(typeof document !== "undefined" && document.hidden);
const chatQuiet = computed(() => view.value !== "canvas" || !cv.canvasId || cv.readOnly || !PROMPT_ENABLED || promptOpen.value || promptBusy.value
  || dockMode.value !== "bottom" || !!agentSay.value || showPicked.value || lensShown.value || stampMenu.value || !!stampAim.value
  || chatHover.value || chatTyping.value || pageHidden.value);
let chatTimer = 0;
/** 다음 박자: show면 delay 뒤 말하고 CHAT_SHOW_MS 뒤 그치며, 그친 뒤 CHAT_REST_MS 쉬고 다음 문구로 */
function chatStep(show: boolean, delay: number) {
  clearTimeout(chatTimer);
  chatTimer = window.setTimeout(() => {
    if (chatQuiet.value) return;
    // 닫힌 동안 끝난 결과가 있으면(#808) 그 알림을 열어 볼 때까지 띄워 둔다
    if (show) { chatShow.value = true; if (!promptUnseen.value) chatStep(false, CHAT_SHOW_MS); return; }
    chatShow.value = false;
    chatIdx.value = (chatIdx.value + 1) % STELLA_CHATTER.length;
    chatStep(true, CHAT_REST_MS);
  }, delay);
}
// 조용해지면 바로 그치고, 다시 한가해지면 잠시(CHAT_FIRST_MS) 뒤 지금 문구부터 다시 말한다
watch(chatQuiet, (quiet) => { clearTimeout(chatTimer); chatShow.value = false; if (!quiet) chatStep(true, promptUnseen.value ? 0 : CHAT_FIRST_MS); }, { immediate: true });
// 결과 알림이 새로 생기거나 사라지면 말풍선을 지금 문구로 다시 시작한다
watch(promptUnseen, (u) => { clearTimeout(chatTimer); chatShow.value = false; if (!chatQuiet.value) chatStep(true, u ? 0 : CHAT_FIRST_MS); });
const onChatFocus = () => { chatTyping.value = typing(); };
const onChatVisible = () => { pageHidden.value = document.hidden; };
onMounted(() => { document.addEventListener("focusin", onChatFocus); document.addEventListener("focusout", onChatFocus); document.addEventListener("visibilitychange", onChatVisible); });
onUnmounted(() => { clearTimeout(chatTimer); document.removeEventListener("focusin", onChatFocus); document.removeEventListener("focusout", onChatFocus); document.removeEventListener("visibilitychange", onChatVisible); });
const aimAt = ref<{ x: number; y: number } | null>(null);  // 미리 보기 위치(화면 좌표, .flow 기준)
const aimSrc = computed(() => (stampAim.value ? stampSrc(cv.toneOf(cv.user?.id ?? -1).character, stampAim.value) : ""));
const aimSrcset = computed(() => (stampAim.value ? stampSrcset(cv.toneOf(cv.user?.id ?? -1).character, stampAim.value) : ""));
const aimSize = computed(() => STAMP_SIZE * flow.viewport.value.zoom);
function aimMove(e: PointerEvent) {
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  aimAt.value = { x: e.clientX - r.left, y: e.clientY - r.top };
}
const aimEl = useTemplateRef<HTMLElement>("aimEl");
function cancelAim() { stampAim.value = null; aimAt.value = null; }
/** 고른 도장을 화면 좌표(clientX/Y) 자리에 가운데 맞춰 찍는다. 직접 편집이라 따라가기는 멈춘다 */
function placeStamp(clientX: number, clientY: number) {
  const kind = stampAim.value; if (!kind) return;
  cancelAim();
  stopFollowingByUser();
  const p = flow.screenToFlowCoordinate({ x: clientX, y: clientY });
  cv.addStamp(kind, { x: Math.round(p.x - STAMP_SIZE / 2), y: Math.round(p.y - STAMP_SIZE / 2) });
}
function pickStamp(k: StampKind) {
  stampAim.value = k; aimAt.value = null;
  nextTick(() => aimEl.value?.focus());  // 키보드로도 이어서 자리를 고르게
}
function aimDown(e: PointerEvent) {
  if (!stampAim.value) return;
  e.preventDefault(); e.stopPropagation();
  if (e.button !== 0) { cancelAim(); return; }  // 오른쪽 · 가운데 클릭은 취소만
  placeStamp(e.clientX, e.clientY);
}
// 키보드: 방향키로 미리 보기를 10px(Shift 50px)씩 옮기고 Enter · Space로 찍는다. 처음 누르면 화면 가운데에서 시작. Esc 취소는 전역 단축키가 한다
function aimKey(e: KeyboardEvent) {
  const el = aimEl.value; if (!el || !stampAim.value) return;
  const r = el.getBoundingClientRect();
  const at = aimAt.value ?? { x: r.width / 2, y: r.height / 2 };
  const dir = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, number[]>)[e.key];
  if (dir && !e.altKey && !e.metaKey && !e.ctrlKey) {
    e.preventDefault(); e.stopPropagation();
    const step = e.shiftKey ? 50 : 10;
    aimAt.value = { x: Math.min(r.width, Math.max(0, at.x + dir[0] * step)), y: Math.min(r.height, Math.max(0, at.y + dir[1] * step)) };
  } else if (e.key === "Enter" || e.key === " ") {
    e.preventDefault(); e.stopPropagation();
    placeStamp(r.left + at.x, r.top + at.y);
  } else if (e.key === "Delete" || e.key === "Backspace") e.stopPropagation();  // 고른 카드가 지워지지 않게
}
const spaceDown = ref(false);
let boxed = false;
const onPaneClick = () => { cancelClickConnect(); if (!boxed) clearSel(); };
const box = ref<{ x0: number; y0: number; x: number; y: number } | null>(null);
const boxStyle = computed(() => { const b = box.value; if (!b) return {};
  return { left: Math.min(b.x0, b.x) + "px", top: Math.min(b.y0, b.y) + "px", width: Math.abs(b.x - b.x0) + "px", height: Math.abs(b.y - b.y0) + "px" }; });
function boxStart(e: PointerEvent) {
  if (tool.value !== "select" || spaceDown.value || e.button !== 0 || !(e.target as Element).classList?.contains("vue-flow__pane")) return;
  const add = e.shiftKey;
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  box.value = { x0: x, y0: y, x, y };
  const move = (m: PointerEvent) => { if (box.value) Object.assign(box.value, { x: m.clientX - r.left, y: m.clientY - r.top }); };
  const up = () => {
    window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
    const b = box.value; box.value = null;
    if (!b || (Math.abs(b.x - b.x0) < 4 && Math.abs(b.y - b.y0) < 4)) return;  // 거의 안 움직였으면 빈 곳 클릭(선택 해제)으로 둠. 가로 · 세로로 얇게 훑는 상자는 선택
    boxed = true; setTimeout(() => { boxed = false; });  // 상자를 놓은 직후 오는 빈 곳 클릭이 방금 고른 것을 지우지 않게
    const p = flow.screenToFlowCoordinate({ x: Math.min(b.x0, b.x) + r.left, y: Math.min(b.y0, b.y) + r.top });
    const q = flow.screenToFlowCoordinate({ x: Math.max(b.x0, b.x) + r.left, y: Math.max(b.y0, b.y) + r.top });
    const hit = flow.getIntersectingNodes({ x: p.x, y: p.y, width: q.x - p.x, height: q.y - p.y }, true).map((n) => n.id);
    if (!hit.length && add) return;
    selLink.value = null;
    cv.selected = add ? [...new Set([...pickedIds(), ...hit])] : hit;
    active.value = cv.selected.length === 1 ? cv.selected[0] : null;
  };
  window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
}
// Space: 누를 때는 입력 중이 아닐 때만 켜고, 뗄 때는 항상 끔(누른 채 입력창으로 옮겨도 손 상태가 남지 않게)
// 마우스로 누른 캔버스 버튼에 포커스가 남아 있으면 Space가 그 버튼을 다시 누르지 않게 막음
// (Tab 등 키보드로 옮긴 포커스는 그대로 Space로 눌림. :focus-visible은 키를 누르는 순간 켜져서 쓸 수 없음)
let pressedButton: Element | null = null;
const rememberPressed = (e: PointerEvent) => { pressedButton = (e.target as Element).closest?.(".flow-wrap button") ?? null; };
const mouseFocusedButton = () => !!pressedButton && document.activeElement === pressedButton;
const trackSpace = (e: KeyboardEvent) => {
  if (e.code !== "Space") return;
  if (e.type === "keyup") { spaceDown.value = false; return; }
  if (dashPreview.value || cv.docOverlay || cv.overlay.tableId) return;
  if (mouseFocusedButton()) e.preventDefault();
  if (!typing()) spaceDown.value = true;
};
const resetSpace = () => { spaceDown.value = false; };
const key = (e: KeyboardEvent) => {
  if (!cv.canvasId) return;  // 홈에서는 페이지 단축키 없음
  if (dashPreview.value || cv.docOverlay || cv.overlay.tableId) return;  // 미리보기 · 문서 보고서 · 원본 표 창이 열린 동안 캔버스 단축키 중지
  // 하단 중앙바 글자 단축키(#658): V 선택, H 손, Z 돋보기(#741), M 메모, C 비교, S 요약, A 애널리스트. 입력 중 · 한글 조합 중 · 조합 키와 함께면 누르지 않는다
  const dock = view.value === "canvas" ? dockShortcut(e, typing()) : null;
  if (dock) { e.preventDefault(); pressDock(dock); }
  // L: 자동 배치(#854). 카드 전체가 움직이므로 모달이 떠 있을 때도 막는다. ⌘Z 한 번으로 되돌아간다
  const arrangeKey = view.value === "canvas" && arrangeShortcut(e, typing()) && !document.querySelector('[aria-modal="true"]');
  if (arrangeKey && cv.canEdit && cv.cards.length) { e.preventDefault(); arrange(); }
  // ⌘Z: 내 조작 되돌리기, ⌘⇧Z: 다시 실행(#614). 입력 중이면 브라우저 기본 글자 되돌리기
  const undoAct = undoShortcut(e, typing());
  if (undoAct && view.value === "canvas") { e.preventDefault(); cv[undoAct](); }
  // ⌘S: 왼쪽 사이드바 열기 · 닫기(#620). 캔버스 화면에서만, 브라우저 '페이지 저장'은 막음. 모달(새 페이지 · 검토 기준 · 튜토리얼 등)이 떠 있거나 키를 누르고 있으면(반복) 토글하지 않음
  const sidebarAct = view.value === "canvas" ? leftSidebarShortcutAction(e, !!document.querySelector('[aria-modal="true"]')) : null;
  if (sidebarAct) { e.preventDefault(); if (sidebarAct === "toggle") lpOpen.value = !lpOpen.value; }
  // ⌘K: 오른쪽 사이드바(자료 검색) 열기 · 닫기
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && !cv.readOnly) {
    e.preventDefault();
    if (view.value === "canvas" && spOpen.value) {
      // 초점이 패널 안에 있었으면 패널과 함께 사라지므로 열기 버튼으로 옮긴다. 밖에 있었으면 그대로 둔다(#855)
      if (document.activeElement?.closest(".spanel")) closeSearch(); else spOpen.value = false;
    } else {
      view.value = "canvas";
      // 열기 버튼에 초점이 있었으면 버튼이 사라지므로 패널 안 닫기 버튼으로 옮긴다
      if (document.activeElement?.closest(".float.fr")) openSearchAtEdge(); else openSearch();
    }
  }
  // / 또는 ⌘/(Ctrl+/): 하단 AI 프롬프트 입력창 열기 · 닫기 (#528)
  if ((e.key === "/" || e.code === "Slash") && !e.altKey && !cv.readOnly && PROMPT_ENABLED) {
    if ((e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      if (view.value === "canvas" && promptOpen.value) closePrompt(true);
      else openPrompt();
    } else if (!typing() && view.value === "canvas") {
      e.preventDefault();
      openPrompt();
    }
  }
  // Shift+1: 전체 맞추기, Shift+2: 고른 카드에 맞추기 (e.code라 자판 배열과 무관)
  if (e.shiftKey && !e.metaKey && !e.ctrlKey && !e.altKey && (e.code === "Digit1" || e.code === "Digit2") && view.value === "canvas" && !typing()) {
    e.preventDefault();
    if (e.code === "Digit1") fitCanvas();
    else if (pickedIds().length) { stopFollowingByUser(); flow.fitView({ nodes: pickedIds(), padding: 0.3, duration: 300, maxZoom: 1.1 }); }
  }
  // Alt+방향키: 고른 카드를 10px씩 옮김 (Shift를 함께 누르면 50px)
  const dir = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, number[]>)[e.key];
  if (dir && e.altKey && cv.canEdit && view.value === "canvas" && !typing() && pickedIds().length) {
    e.preventDefault(); stopFollowingByUser();
    const step = e.shiftKey ? 50 : 10;
    for (const id of pickedIds()) { const c = cv.cards.find((k) => k.id === id); if (c) cv.move(id, c.x + dir[0] * step, c.y + dir[1] * step); }
  }
  // Delete · Backspace: 고른 선 끊기 또는 고른 카드(단일·다중) 삭제 (순수 대시보드 근거 표는 단독 삭제 불가)
  if ((e.key === "Delete" || e.key === "Backspace") && cv.canEdit && view.value === "canvas" && !typing() && !cv.overlay.tableId && !infoOpen.value && !preview.value) {
    if (link.value && linkOwn.value) {
      e.preventDefault(); cv.removeLink(link.value.id); selLink.value = null;
    } else if (pickedIds().length) {
      e.preventDefault();
      // 대시보드와 순수 근거 표를 함께 골라 지울 때 대시보드를 먼저 지워 근거 표도 같이 정리되게 정렬
      const ordered = [...pickedIds()].sort((a, b) => {
        const ka = cv.cards.find((c) => c.id === a)?.kind === "table" ? 1 : 0;
        const kb = cv.cards.find((c) => c.id === b)?.kind === "table" ? 1 : 0;
        return ka - kb;
      });
      for (const id of ordered) if (!cv.isPureDashEvidenceTable(id)) cv.remove(id);
      if (active.value && !cv.cards.some((c) => c.id === active.value)) active.value = null;
    }
  }
  if (e.key === "Escape" && !typing()) {
    if (stampAim.value) { cancelAim(); return; }
    if (cancelClickConnect()) return;
    if (promptOpen.value) closePrompt();
    else if (infoOpen.value) infoRef.value?.close();
    else if (cv.followingUserId != null) unfollow();
    else clearSel();
  }
};
// 다른 페이지(세션)를 열면 화면을 그 페이지에 맞춘다
watch(() => cv.canvasId, (id) => { stampMenu.value = false; lensOn.value = false; lensId.value = null; lensPinned.value = false; lensFreeAt.value = null; cancelAim(); cancelAgent(); regen.value = null; agentAsk.value = null; aiSaveFailed.value = null; agentFeedback.value = null; cancelClickConnect(); resetOpenedGroups(id); resizeShift.clear(); clearSel(); tool.value = "hand"; infoOpen.value = false; view.value = "canvas"; run.value = { n: 0, userInput: "" }; preview.value = null; stopReport(); reportSession.value = null; reportSessions.value = []; reportError.value = ""; reportLoading.value = false; flagGo.value = null; spOpen.value = false;
  cancelPromptJob(); promptOpen.value = false; promptText.value = ""; promptFeedback.value = null; pendingPromptSave.value = null; showPromptResult(null);
  setTimeout(() => flow.fitView({ padding: 0.1, duration: 300 }), 300); });
// 캔버스 화면으로 돌아오면 Vue Flow 크기를 다시 맞춤 (숨겨져 있는 동안 크기가 0)
watch(view, (v) => {
  if (v === "canvas") nextTick(() => { fitSp(); flow.updateNodeInternals(); });
  else closePrompt(false);
});
watch(() => cv.canvasId, () => nextTick(fitSp));
// 열어 둔 페이지에 대한 권한이 사라지면(정보 창에서 내 권한 삭제 등) 홈으로
watch(() => !realtime && !!cv.canvasId && !cv.meta, (lost) => { if (lost) { infoOpen.value = false; cv.goHome(true); } });
// 화면 상태 ↔ 주소 hash(#360). 화면을 옮기면 기록을 쌓고, 뒤로가기·앞으로가기·새로고침은 주소에서 화면을 맞춘다
const route = (): Route => ({ canvasId: cv.canvasId, view: view.value, homePage: cv.homePage });
let routed = false, applying = false;  // routed: 로그인 뒤 첫 화면을 연 다음부터 기록. applying: 주소를 화면에 반영하는 중(중간 상태를 기록하지 않음)
let navSeq = 0;  // 주소 반영 차례. 뒤로가기를 빠르게 여러 번 누르면 늦게 끝난 앞 차례는 탭 · 주소를 건드리지 않는다
async function applyRoute(r: Route) {
  const n = ++navSeq, stale = () => n !== navSeq;
  applying = true;
  try {
    if (r.canvasId && cv.canOpen(r.canvasId)) await cv.open(r.canvasId);
    else if (cv.canvasId) await cv.goHome();
    if (stale()) return;
    await nextTick();  // 캔버스가 바뀌면 위 watch가 탭을 캔버스로 되돌리므로 그 뒤에 맞춘다
    if (stale()) return;
    if (cv.canvasId && r.view === "report") void openReports();
    else if (cv.canvasId && r.view === "analysis") view.value = "analysis";
    else if (cv.canvasId) view.value = "canvas";
    else cv.homePage = SYNC_MODE === "server" && cv.user?.role === "ADMIN" ? r.homePage : "pages";  // 회원 · 적재 · 대상 회사 · AI 설정은 관리자만
    await nextTick();
    if (stale()) return;
    sync(route(), true);  // 열 수 없는 주소였으면 실제 화면 주소로 고쳐 쓴다
  } finally { if (!stale()) { applying = false; routed = !!cv.user; } }  // 기록 시작은 가장 최근 반영이 끝난 때
}
watch(() => cv.user?.id, async (id) => {
  routed = false; applying = false; navSeq++;  // 진행 중인 주소 반영은 무효
  if (id == null) { sync(parse(""), true); return; }  // 로그아웃: 보던 화면 주소를 남기지 않는다
  void applyRoute(parse(location.hash));  // 로그인·새로고침: 주소가 가리키는 화면으로. 끝나면 routed를 켠다
});
watch(() => [cv.canvasId, cv.homePage, view.value], () => {
  const replace = cv.kickedOut; cv.kickedOut = false;  // 밀려난 전환에서 한 번만 쓰고 비운다(주소 반영 중이어도)
  if (!routed || applying) return;
  sync(route(), replace);
});
// 로그인 뒤 첫 화면을 복원하는 중이어도 받는다. 새 차례가 진행 중인 복원을 무효로 만든다(navSeq)
const onPop = () => { if (cv.user) void applyRoute(parse(location.hash)); };
onMounted(() => { nextTick(fitSp);
  cv.restoreUser();
  window.addEventListener("popstate", onPop); window.addEventListener("keydown", key);
  window.addEventListener("keydown", trackSpace); window.addEventListener("pointerdown", rememberPressed, true); window.addEventListener("keyup", trackSpace); window.addEventListener("blur", resetSpace);
  window.addEventListener("wheel", pinch, { passive: false, capture: true });
  document.addEventListener("gesturestart", noGesture); document.addEventListener("gesturechange", noGesture); (window as unknown as Record<string, unknown>).__aiSelfCheck = () => selfCheck(api.analysis); });
onUnmounted(() => { window.removeEventListener("popstate", onPop);
  cancelPromptJob(); clearTimeout(promptNoticeTimer);
  window.removeEventListener("keydown", key);
  window.removeEventListener("keydown", trackSpace); window.removeEventListener("pointerdown", rememberPressed, true); window.removeEventListener("keyup", trackSpace); window.removeEventListener("blur", resetSpace); window.removeEventListener("wheel", pinch, { capture: true });
  document.removeEventListener("gesturestart", noGesture); document.removeEventListener("gesturechange", noGesture); });
// 분기는 지문(sig)에 넣지 않는다(넣으면 저장된 분석 지문이 모두 어긋남). 분기 변경은 따로 비교한다
</script>

<template>
  <div v-if="!cv.user && cv.restoring" class="auth-restoring" aria-busy="true" aria-label="로그인 정보를 확인하는 중" />
  <LoginView v-else-if="!cv.user" />
  <template v-else>
  <template v-if="!cv.canvasId">
  <HomeView />
  <!-- 홈에서도 오류를 보인다(없는 · 권한 없는 캔버스로 밀려난 안내, 목록 · 지우기 실패 등, #360) -->
  <NoticeBanner v-if="cv.error" variant="toast" tone="error" class="home-err" dismissible @dismiss="cv.error = ''">
    {{ cv.error }}
  </NoticeBanner>
  </template>
  <template v-else>
  <!-- 페이지 정보 창이 열린 동안 뒤 화면은 Tab으로도 갈 수 없게 한다(창을 거치지 않고 홈으로 가 쓰던 이름을 잃지 않게, #931) -->
  <div class="bar" :inert="infoOpen">
    <h1 class="logo"><button class="home" title="홈 (모든 페이지)" aria-label="홈으로" @click="cv.goHome()"><Logo /></button></h1>
    <CanvasTitle :info-open="infoOpen" @info="(left) => { infoLeft = left; infoOpen = true; }" />
    <QuarterPicker v-if="cv.isOwner" trigger-class="asof" />
    <span v-else class="asof" title="기준 시점: 이 시점 이전에 발행된 자료만 예측에 씀">{{ displayQuarter(cv.pageQuarter) }}</span>
    <div class="acts">
      <PresenceMenu v-if="realtime && cv.present.length" @follow="onFollowStart" @unfollow="unfollow" />
      <!-- 화면 전환: 캔버스(사용자) / 보고서(AI, #832) -->
      <div class="vsw" role="tablist" aria-label="페이지 화면">
        <button role="tab" :aria-selected="view === 'canvas'" @click="view = 'canvas'">캔버스</button>
        <button role="tab" :aria-selected="view === 'report'" @click="openReports">보고서</button>
      </div>
      <!-- 생성하기: 메모와 이어진 카드 묶음마다 보고서. 보기 권한 · 근거 묶음이 없으면 비활성 + 이유.
           설명은 감싼 span의 title: 헤더 오른쪽이 가로 스크롤이라 data-tip 말풍선이 잘리고, 비활성 버튼은 브라우저에 따라 title이 뜨지 않음 -->
      <span class="anwrap" :title="gen.tip">
        <button class="primary anbtn" :disabled="!gen.ready" :aria-expanded="!!preview" :aria-label="gen.ready ? undefined : `생성하기 (${gen.tip})`" @click="onGenerateClick">생성하기</button>
      </span>
      <ReportPreviewDialog v-if="preview" :bundles="reportBundles.bundles" :left-out="reportBundles.leftOut" :busy="preview.busy" :error="preview.error"
        @submit="onGenerate" @cancel="preview = null" />
    </div>
  </div>
  <div class="main" :inert="infoOpen">
    <FollowFrame v-if="cv.followingUser" :name="cv.followingUser.name" :color="cv.followingUser.color" @stop="unfollow" />
    <div v-if="cv.followNotice && !cv.error" class="followbar notice follow-toast" role="status" aria-live="polite">
      <span>{{ cv.followNotice }}</span>
      <button type="button" @click="cv.clearFollowNotice()">닫기</button>
    </div>

    <!-- 캔버스 화면 (숨겨도 Vue Flow 상태 유지) -->
    <div v-show="view === 'canvas'" ref="cview" class="cview">
      <LeftPanel v-if="lpOpen"
        @focus="focusCard" @link="focusLink" @close="lpOpen = false" />
      <div ref="flowWrap" class="flow-wrap" :class="{ ro: cv.readOnly, linking, hand: tool === 'hand' || spaceDown, 'card-resize-cursor': cardResizeCursor, following: cv.followingUser != null }"
        :style="{ '--sp-w': spW ? spW + 'px' : undefined, '--iz': Math.min(4, 100 / zoom), '--card-resize-cursor': cardResizeCursor, '--stella-h': dockSide ? stellaBox.h + 'px' : undefined }"
        @pointerdown.capture="resizeCard" @pointerdown="boxStart" @dragover.prevent @drop.prevent="onDrop" @mousemove="onPointerMove" @mouseleave="onCanvasLeave">
        <!-- 사이드바 열기 · 접기. 왼쪽은 캔버스 가장자리에 붙어 열린 패널 너비를 따라가고, 오른쪽은 열리면 패널 안 닫기 버튼이 같은 자리를 이어받는다(#855) -->
        <button type="button" class="float fl" :class="{ open: lpOpen }" :data-tip="lpOpen ? '사이드바 접기 (⌘S)' : '근거 카드 · 메모 보기 (⌘S)'" :aria-label="lpOpen ? '왼쪽 사이드바 접기' : '왼쪽 사이드바 보기'" @click="lpOpen = !lpOpen">
          <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M7.5 3.5v13" /></svg></button>
        <button v-if="!spOpen" type="button" class="float fr" data-tip="자료 검색 보기" aria-label="오른쪽 사이드바 보기" @click="openSearchAtEdge">
          <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="3.5" width="15" height="13" rx="2" /><path d="M12.5 3.5v13" /></svg></button>
        <VueFlow id="canvas" class="flow" :nodes-draggable="!cv.readOnly" :nodes-connectable="!cv.readOnly" :connection-mode="ConnectionMode.Loose" :nodes="nodes" :edges="edges" :min-zoom="0.2" :max-zoom="2" :default-edge-options="{ type: 'default' }" :delete-key-code="null"
          :elements-selectable="false" :selection-key-code="null" :multi-selection-key-code="null"
          :connection-radius="40" :edges-updatable="!cv.readOnly" :pan-on-drag="tool === 'hand' || spaceDown ? true : [1, 2]" :pan-activation-key-code="null"
          @node-drag-start="onNodeDragStart" @node-drag="onDrag" @node-drag-stop="onDragStop" @edge-click="onEdgeClick" @edge-double-click="onEdgeDblClick" @node-click="onNodeClick" @pane-click="onPaneClick">
          <template #node-table="p"><TableNode v-bind="p" /></template>
          <template #node-compare="p"><CompareNode v-bind="p" /></template>
          <template #node-doc="p"><DocNode v-bind="p" /></template>
          <template #node-memo="p"><MemoNode v-bind="p" /></template>
          <template #node-summary="p"><SummaryNode v-bind="p" /></template>
          <template #node-analyst_view="p"><AnalystViewNode v-bind="p" /></template>
          <template #node-dash="p"><DashNode v-bind="p" /></template>
          <template #node-chart="p"><CompareNode v-bind="p" /></template>
          <template #edge-link="p"><LinkEdge v-bind="p" /></template>
          <template #zoom-pane><StampLayer /></template>
          <!-- 빈 캔버스 안내(가운데 흰 안내창): 사이드바가 닫혀 있으면 자료 추가 버튼, 열려 있으면 끌어다 올리라는 문구.
               Vue Flow 안에 두어 캔버스 도구 패널(z 5) 아래에 깔린다 — 세로 툴바(#738)의 툴팁 · 도장 메뉴를 가리지 않게 -->
          <div v-if="!cv.cards.length && cv.canEdit" class="canvas-empty"><div class="cebox">
            <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 13V3M6 7l4-4 4 4M4 13v3h12v-3" /></svg>
            <p>{{ spOpen ? "자료를 캔버스로 끌어다 올리세요" : "자료를 추가하세요" }}</p>
            <button v-if="!spOpen" class="btn fill" @click="openSearch">자료 추가</button>
          </div></div>
          <Panel v-if="cv.error" position="top-center" class="err-panel">
            <NoticeBanner variant="toast" tone="error" dismissible @dismiss="cv.error = ''">
              {{ cv.error }}
            </NoticeBanner>
          </Panel>
          <!-- 연결 정보와 메모 입력 -->
          <Panel v-else-if="link" position="top-center" class="linkbar">
            <div class="lhead">
              <div class="lend"><span class="tag" :data-k="cardFamily(link.source)" :data-cc="cardCompany(link.source)">{{ cardKind(link.source) }}</span><b :title="cv.cardTitle(link.source)">{{ cv.cardTitle(link.source) }}</b></div>
              <span class="arr" aria-label="에서">→</span>
              <div class="lend"><span class="tag" :data-k="cardFamily(link.target)" :data-cc="cardCompany(link.target)">{{ cardKind(link.target) }}</span><b :title="cv.cardTitle(link.target)">{{ cv.cardTitle(link.target) }}</b></div>
              <span class="hbtns"><button v-if="cv.canEdit && linkOwn" aria-label="연결 해제" title="연결 해제" @click="cv.removeLink(link.id); selLink = null">✕</button></span>
            </div>
            <!-- 연필 · 휴지통은 메모에 붙는다. 휴지통은 메모만 지우고 연결은 남긴다 -->
            <div v-if="(cv.canEdit || link.memo) && !linkNoMemo" class="lmrow">
              <MemoEditor ref="linkEditor" :key="`${link.id}:${linkEdit}:${linkMemoRev}`" :text="link.memo" :readonly="cv.readOnly || !linkOwn" :edit-now="linkEdit" :autofocus="linkEdit" placeholder="메모" @save="(t) => cv.setLinkMemo(link!.id, t)" />
              <span v-if="cv.canEdit && linkOwn && link.memo && linkEditor && !linkEditor.editing" class="lmacts">
                <button aria-label="메모 수정" title="수정" @click="linkEditor.edit()">
                  <svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-linejoin="round" aria-hidden="true"><path d="M13.5 3.5l3 3L7 16H4v-3z" /></svg></button>
                <button aria-label="메모 삭제" title="메모 삭제" @click="removeLinkMemo(link.id)">
                  <svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6h12M8 6V4.5h4V6M6 6l.8 10h6.4L14 6M8.5 9v4.5M11.5 9v4.5" /></svg></button>
              </span>
            </div>
          </Panel>
          <!-- 자동 배치와 휴지통 -->
          <Panel v-if="!cv.readOnly" position="top-left" class="tools canvas-organize">
            <button :disabled="!cv.cards.length" aria-label="자동 배치" aria-keyshortcuts="L" data-tip="카드 자동 배치 (L)" @click="arrange">
              <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="7" width="5" height="6" rx="1" /><rect x="12.5" y="2.5" width="5" height="5" rx="1" /><rect x="12.5" y="12.5" width="5" height="5" rx="1" /><path d="M7.5 10h2.5m0-5v10m0-10h2.5m-2.5 10h2.5" /></svg>
            </button>
            <div class="trash">
              <button class="tbtn" :disabled="!cv.cards.length" :aria-expanded="trashOpen" data-tip="지우기" aria-label="지우기" @click="trashOpen = !trashOpen">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 6h12M8 6V4.5h4V6M6 6l.8 10h6.4L14 6M8.5 9v4.5M11.5 9v4.5" /></svg></button>
              <div v-if="trashOpen" class="tmenu" role="menu">
                <button role="menuitem" @click="clearAll">전체 지우기<small>카드 {{ cv.cards.length }}장</small></button>
                <button role="menuitem" :disabled="!flaggedIds.length" @click="clearFlagged">근거 부족 지우기<small>{{ flaggedIds.length ? `근거 부족 카드 ${flaggedIds.length}장` : "지적한 카드 없음" }}</small></button>
              </div>
            </div>
          </Panel>
          <Panel position="top-right" class="tools">
            <div class="seg edge-style" role="group" aria-label="연결선 모양">
              <button aria-label="곡선" data-tip="곡선" :aria-pressed="edgeStyle === 'curve'" @click="edgeStyle = 'curve'">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 15c9 0 5-10 14-10" /></svg>
              </button>
              <button aria-label="직각" data-tip="직각" :aria-pressed="edgeStyle === 'step'" @click="edgeStyle = 'step'">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 15h7V5h7" /></svg>
              </button>
            </div>
            <div class="seg" role="group" aria-label="표시 단위">
              <button :aria-pressed="cv.unit === 'raw'" @click="cv.unit = 'raw'">원본</button>
              <button :aria-pressed="cv.unit === 'eok'" @click="cv.unit = 'eok'">억원</button>
            </div>
          </Panel>
          <!-- 하단 도구 (피그마처럼): 선택 · 손 · 자료 추가 · 메모 + 오른쪽 스텔라(AI 입력). 입력창은 아래 prompt-layer에 뜬다(#528, #553).
               AI 입력창이 열리면 툴바는 숨지 않고 캔버스 왼쪽에 세로로 옮겨 함께 쓴다(#738) -->
          <Panel :position="DOCK_POS[dockShown]" class="dock-slot" :class="{ side: dockSide }">
            <!-- 위에서 아래로: Agent 안내(반투명 패널) → 고른 카드 목록(두 장 이상, 알약 상자 없이 그라데이션 블러 위에) → 하단 바(#628 · #689). stella 입력창이 열려 있으면 목록은 그 층에서 말풍선 위에 보인다 -->
            <!-- Agent 말풍선(#658): stella 말풍선과 같은 모양. 진행 · 취소, 첫 전송 안내 확인, 회사 고르기, 실패 · 다시 시도, 결과를 말한다 -->
            <div v-if="agentSay && !promptOpen && !dockSide && !cv.readOnly" class="stella-say agent-say" :data-tone="agentSay.tone" :role="agentSay.tone === 'error' ? 'alert' : 'status'" aria-live="polite" aria-label="Agent 안내">
              <p>{{ agentSay.text }}</p>
              <small v-if="agentSay.sub">{{ agentSay.sub }}</small>
              <div v-if="agentBusy || agentAsk || agentFeedback" class="agent-acts">
                <template v-if="agentAsk?.type === 'company'"><button v-for="c in agentAsk.choices" :key="c" type="button" class="stella-retry" @click="startAgent('analyst_view', c)">{{ c }}</button></template>
                <!-- 첫 전송 안내: 대화 상자 관례대로 [취소][계속(주 버튼)] -->
                <button v-if="agentAsk?.type === 'note'" type="button" class="stella-retry" @click="dismissAgent">취소</button>
                <button v-if="agentAsk?.type === 'note'" type="button" class="stella-retry primary" @click="confirmAgentNote">계속</button>
                <button v-if="agentSay.retry" type="button" class="stella-retry" @click="retryAgent">{{ agentSay.retry }}</button>
                <button v-if="agentBusy" type="button" class="stella-retry" @click="cancelAgent">취소</button>
                <button v-else-if="agentAsk?.type !== 'note'" type="button" class="stella-retry" @click="dismissAgent">{{ agentFeedback ? "닫기" : "취소" }}</button>
              </div>
            </div>
            <SelectionChips v-if="showPicked && !dockSide && (!promptOpen || cv.readOnly)" :items="pickedItems" @unpick="unpick" />
            <!-- 자리가 바뀌면 key가 바뀌어 제자리에서 사라진 뒤 새 자리에 나타난다(out-in, 패널은 onDockBeforeEnter가 옮김). 버튼 구성 · 동작은 그대로 -->
            <Transition name="dock-morph" mode="out-in" @before-enter="onDockBeforeEnter" @after-enter="onDockAfterEnter">
              <div :key="dockMode" :data-mode="dockMode" class="dock-row" :class="{ side: dockMode !== 'bottom' }">
              <div class="dockbar">
                <button :data-tip="dockTip('select')" aria-label="선택" :aria-keyshortcuts="DOCK_TOOLS.select.aria" :aria-pressed="tool === 'select'" @click="tool = 'select'">
                  <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 3l10 6.5-4.6 1.1L8.2 15z" /></svg></button>
                <button :data-tip="dockTip('hand')" aria-label="손" :aria-keyshortcuts="DOCK_TOOLS.hand.aria" :aria-pressed="tool === 'hand'" @click="tool = 'hand'">
                  <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 10V4.5a1.2 1.2 0 0 1 2.4 0V9M9.4 8.5V3.6a1.2 1.2 0 0 1 2.4 0V9M11.8 8.8V4.6a1.2 1.2 0 0 1 2.4 0v6.2c0 3-2 5.2-4.8 5.2-2 0-3.2-1-4.3-2.7L3.6 11a1.2 1.2 0 0 1 2-1.3L7 11.5" /></svg></button>
                <!-- 돋보기(#741): 켜고 끄는 보기 도구라 선택 · 손 옆에 둔다. 보기 전용에서도 쓴다 -->
                <button :data-tip="dockTip('lens')" aria-label="돋보기" :aria-keyshortcuts="DOCK_TOOLS.lens.aria" :aria-pressed="lensOn" @click="pressDock('lens')">
                  <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5" /><path d="M12.3 12.3L16.5 16.5" /></svg></button>
                <i v-if="!cv.readOnly" class="dsep" aria-hidden="true" />
                <button v-if="!cv.readOnly" :data-tip="dockTip('add')" aria-label="자료 추가" :aria-keyshortcuts="DOCK_TOOLS.add.aria" @click="openSearch">
                  <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12" /></svg></button>
                <button v-if="!cv.readOnly" :data-tip="dockTip('memo')" aria-label="메모" :aria-keyshortcuts="DOCK_TOOLS.memo.aria" @click="addMemo()">
                  <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 3.5h12v9l-4 4H4z" /><path d="M12 16.5v-4h4" /></svg></button>
                <StampPicker v-if="!cv.readOnly" v-model:open="stampMenu" :aiming="stampAim" @pick="pickStamp" />
                <!-- 비교(나란히 놓인 카드 두 장): 공시 표 카드를 2장 이상 골랐을 때만 켜진다. 꺼져 있어도 Tab으로 닿아 이유(툴팁 · aria-description)를 알 수 있고, 누르면 말풍선으로 이유를 알린다 -->
                <button v-if="!cv.readOnly" class="dock-compare" :data-tip="dockTip('compare', canCompare ? '' : COMPARE_REASON)"
                  aria-label="비교" :aria-keyshortcuts="DOCK_TOOLS.compare.aria" :aria-description="canCompare ? undefined : COMPARE_REASON" :aria-disabled="canCompare ? undefined : 'true'" @click="pressDock('compare')">
                  <svg viewBox="0 0 20 20" v-html="KIND_ICON.compare" aria-hidden="true"></svg></button>
                <!-- Agent 버튼(#658): [요약](요약 Agent) · [애널리스트](애널리스트 Agent). 비교하기와 같은 구역에 나란히 둔 아이콘 버튼(구분선 없음).
                     늘 보이고, 조건이 안 맞으면 비교하기처럼 aria-disabled + 툴팁 이유(낭독기에는 aria-description) -->
                <button v-if="!cv.readOnly" class="dock-agent" :data-tip="dockTip('summary', agentActions.summary)" :aria-disabled="agentActions.summary ? 'true' : undefined"
                  aria-label="요약" :aria-keyshortcuts="DOCK_TOOLS.summary.aria" :aria-description="agentActions.summary || undefined" @click="pressDock('summary')">
                  <svg viewBox="0 0 20 20" v-html="KIND_ICON.summary" aria-hidden="true"></svg></button>
                <button v-if="!cv.readOnly" class="dock-agent" :data-tip="dockTip('analyst', agentActions.analyst)" :aria-disabled="agentActions.analyst ? 'true' : undefined"
                  aria-label="애널리스트" :aria-keyshortcuts="DOCK_TOOLS.analyst.aria" :aria-description="agentActions.analyst || undefined" @click="pressDock('analyst')">
                  <svg viewBox="0 0 20 20" v-html="KIND_ICON.analyst" aria-hidden="true"></svg></button>
              </div>
              <!-- AI 입력 버튼은 하단바 오른쪽에 따로 띄운 털실 별 캐릭터(#553). 원 없이 윤곽선을 입힌 그림만 -->
              <!-- 닫힌 동안 끝난 결과 알림(#808)을 낭독기에 한 번 읽힌다: 빈 영역을 늘 두고 글만 채워야 리더가 놓치지 않는다 -->
              <span class="sr" role="status">{{ promptUnseen ? STELLA_DONE_CHAT : "" }}</span>
              <!-- stella 말 걸기(#740): 별 위 말풍선. 낭독기에는 읽히지 않게 숨기고(되풀이 안내가 되지 않게), 누르면 stella 입력창을 연다 -->
              <span v-if="!cv.readOnly && dockMode === 'bottom'" class="star-wrap" @pointerenter="chatHover = true" @pointerleave="chatHover = false">
              <Transition name="star-chat">
                <span v-if="chatShow && promptUnseen" key="done" class="star-chat" aria-hidden="true" @click="openPrompt">{{ STELLA_DONE_CHAT }}</span>
                <span v-else-if="chatShow" :key="chatIdx" class="star-chat" aria-hidden="true" @click="openPrompt">{{ STELLA_CHATTER[chatIdx] }}</span>
              </Transition>
              <button ref="promptBtn" class="ai-star" :class="{ busy: promptBusy }" :disabled="!PROMPT_ENABLED" :data-tip="dockTip('stella', PROMPT_ENABLED ? '' : 'AI 서버 연동을 준비 중이에요')" aria-label="stella" :aria-keyshortcuts="DOCK_TOOLS.stella.aria" @click="openPrompt">
                <img :src="stellaImg" alt="" draggable="false" /></button>
              </span>
            </div>
            </Transition>
          </Panel>
          <!-- 다른 사람 커서: 눌리지 않는 층으로 띄움 -->
          <div v-if="box" class="selbox" :style="boxStyle" aria-hidden="true" />
          <!-- 도장 찍을 준비(#245): 캔버스 전체를 덮어 누른 자리에 찍는다. 카드 위에도 찍힌다 -->
          <div v-if="stampAim" ref="aimEl" class="stamp-aim" role="application" tabindex="0"
            :aria-label="`${STAMP_NAMES[stampAim]} 도장을 찍을 자리를 누르세요. 키보드는 방향키로 옮기고 Enter로 찍어요. Esc로 취소`"
            @pointermove="aimMove" @pointerleave="aimAt = null" @pointerdown="aimDown" @keydown="aimKey" @contextmenu.prevent>
            <img v-if="aimAt" class="stamp-ghost" :src="aimSrc" :srcset="aimSrcset" :sizes="`${Math.round(aimSize)}px`" alt="" draggable="false"
              :style="{ left: aimAt.x + 'px', top: aimAt.y + 'px', width: aimSize + 'px', height: aimSize + 'px' }" />
          </div>
          <div v-if="realtime" class="cursors" aria-hidden="true">
            <div v-for="c in remoteCursors" :key="c.id" class="cursor" :class="{ following: c.following }" :style="{ left: c.left + 'px', top: c.top + 'px', ...toneStyle(c.color) }">
              <svg width="14" height="18" viewBox="0 0 14 18"><path d="M1 1l12 7-5 1.5L5.5 17z" /></svg><span>{{ c.label }}</span>
            </div>
          </div>
          <Panel v-if="showZoom" position="bottom-right" class="zoom">
            <input v-if="editingZoom" ref="zoomInput" class="zoom-input" type="number" inputmode="decimal"
              :value="zoomDraft" aria-label="배율 입력 (%)" @pointerdown.stop
              @blur="finishZoomEdit(true)" @keydown.enter.prevent="finishZoomEdit(true)" @keydown.esc.stop.prevent="finishZoomEdit(false)" />
            <button v-else type="button" :aria-label="`배율 ${zoom}%, 클릭하여 변경`" @click="editZoom">{{ zoom }}%</button>
          </Panel>
        </VueFlow>
        <!-- 돋보기 창(#741): 캔버스 여백에 띄우는 보기 전용 창. 자리는 placeLens가 정한다 -->
        <Transition name="lens-fade">
        <CardLens v-if="lensShown" :key="lensAt" :id="shownLensId" :kind="lensCard ? cardKind(lensCard.id) : ''" :title="lensCard ? cv.cardTitle(lensCard.id) : ''" :root="flowWrap" :pinned="lensPinned" :away="!!lensHome"
          :by="followLensId && cv.followingUser ? { name: cv.followingUser.name, color: cv.followingUser.color } : null"
          :class="lensFreeAt ? 'at-free' : `at-${lensAt}`" :style="{ '--lens-x': lensPos.x + 'px', '--lens-y': lensPos.y + 'px', '--lens-b': lensPos.b + 'px', '--lens-max': lensPos.max ? lensPos.max + 'px' : undefined }"
          @close="toggleLens" @go="lensGo" @back="lensBack" @pin="lensPinned = !lensPinned" @move="moveLens" @resize="lensFreeAt && placeLens()" />
        </Transition>
      </div>
      <div v-if="spOpen" class="sresize" role="separator" aria-orientation="vertical" aria-label="자료 검색 폭 조정" title="끌어서 폭 조정" @pointerdown.prevent="resizeSp" />
      <SourcePanel :open="spOpen" :style="spW ? { width: spW + 'px' } : undefined" @close="closeSearch" @add="(items) => place(items, center(300, 200))" />
      <!-- AI 입력창 층: 화면 아래에 캔버스 바탕색 그라데이션을 깔고 입력창을 띄운다(#553). 화면 고정 층이되 가로 범위는 캔버스 영역에 맞춰(stellaBox)
           사이드바가 열리고 닫혀도 입력창 · 말풍선이 캔버스 가운데에 온다(#738) -->
      <Transition name="prompt-layer" :duration="{ enter: 1220, leave: 320 }">
        <div v-if="promptOpen && !cv.readOnly && view === 'canvas'" ref="promptLayer" class="prompt-layer" :style="{ left: stellaBox.left + 'px', right: stellaBox.right + 'px', '--say-max': stellaBox.sayMax ? stellaBox.sayMax + 'px' : undefined }">
          <div class="prompt-scrim" aria-hidden="true" />
          <!-- 위에서부터: 고른 카드 목록 → stella 말풍선(화면 가로 가운데) → [stella · 입력창 · 닫기]. 서로 겹치지 않게 한 줄씩 쌓는다 -->
          <SelectionChips v-if="showPicked" :items="pickedItems" @unpick="unpick" />
          <!-- 말풍선: 질문 · 추천 · 진행 · 결과 · 오류를 모두 여기서 말한다. 스크린리더에도 알린다 -->
          <Transition name="ph-swap" mode="out-in">
            <div id="stella-say" :key="stella.text" class="stella-say" :class="{ list: !!stella.lines }" :data-tone="stella.tone" :role="stella.tone === 'error' ? 'alert' : 'status'" aria-live="polite" aria-label="stella의 말">
              <!-- 제목 줄: 결과면 왼쪽에 완료 표시, 오른쪽 끝에 기준일 배지 -->
              <div class="stella-head">
                <svg v-if="stella.tone === 'info'" class="stella-done" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M8.6 12.2l2.3 2.3 4.5-4.7" /></svg>
                <p>{{ stella.text }}</p>
                <small v-if="stella.meta" class="stella-meta"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5.5" width="16" height="14.5" rx="2.5" /><path d="M4 10h16M8.5 3.5v3.5M15.5 3.5v3.5" /></svg>{{ stella.meta }}</small>
              </div>
              <!-- 결과: 제목 아래 연결 목록(출발 → 도착, 앞 3개), [이유 보기]로 항목마다 이유와 나머지 항목을 펼친다 -->
              <template v-if="stella.lines">
                <ul id="stella-lines" class="stella-links">
                  <li v-for="(l, i) in sayLines" :key="i">
                    <span class="lk"><template v-if="l.from"><span class="lk-from">{{ l.from }}</span><svg class="lk-arrow" viewBox="0 0 20 20" role="img" aria-label="에서"><path d="M4 10h11M11 6l4 4-4 4" /></svg><span class="lk-to">{{ l.to }}</span></template><template v-else>{{ l.label }}</template></span>
                    <span v-if="sayMore" class="lk-why">{{ l.reason }}</span>
                  </li>
                </ul>
                <button type="button" class="stella-more" :aria-expanded="sayMore" aria-controls="stella-lines" @click="sayMore = !sayMore">
                  {{ sayMore ? "이유 접기" : sayHidden > 0 ? `이유 · 나머지 ${sayHidden}개 보기` : "이유 보기" }}<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6 8l4 4 4-4" /></svg>
                </button>
              </template>
              <small v-if="stella.sub" :aria-hidden="promptBusy ? 'true' : undefined">{{ stella.sub }}</small>
              <!-- 외부 AI 전송 안내: 이 브라우저에서 처음 한 번만 말한다 -->
              <small v-if="stella.note" class="stella-note">{{ stella.note }}</small>
              <button v-if="stella.retry" type="button" class="stella-retry" @click="retryPromptAction">{{ stella.retry }}</button>
            </div>
          </Transition>
          <!-- stella는 입력창 왼쪽에 나란히, 닫기 ×는 입력창 밖 오른쪽에 둔다 -->
          <!-- 결과를 말하는 동안 입력창이 비어 있으면 흐리게 쉰다(올리면 또렷, 글을 쓰면 결과가 걷히며 깨어남. 입력은 늘 가능) -->
          <div class="prompt-row" :class="{ rest: promptResting }">
            <img class="prompt-star" :class="{ busy: promptBusy }" :src="stellaImg" alt="" draggable="false" />
            <CanvasPromptBar
              ref="promptBar"
              v-model:prompt="promptText"
              :busy="promptBusy"
              :hint="stellaRec.hint"
              described-by="stella-say"
              @submit="submitPrompt"
              @cancel-job="cancelPromptJob"
              @close="closePrompt"
              @clear-feedback="clearPromptFeedback"
            />
            <button type="button" class="prompt-x" aria-label="AI 입력창 닫기" title="닫기 (Esc)" @click="closePrompt(true)">
              <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 5.5l9 9M14.5 5.5l-9 9" /></svg></button>
          </div>
        </div>
      </Transition>
    </div>

    <!-- 분석 화면: 캔버스가 바뀌면 key로 새로 만들어 다른 페이지 결과가 섞이지 않게 -->
    <AnalysisView v-show="view === 'analysis'" :key="cv.canvasId" :run="run" :flag="flagGo" @cite="focusCite" @card="focusCard" />
    <ReportView v-show="view === 'report'" :session="reportSession" :sessions="reportSessions" :loading="reportLoading" :error="reportError"
      :card-title="cv.cardTitle" :canvas-name="cv.canvasName" @open="openReport" @card="focusCard" />
  </div>
  <DashPreviewDialog v-if="dashPreview" :target="dashPreview" :live-card-id="dashPreviewLiveCardId"
    @close="dashPreview = null" @jump="jumpFromDashPreview" />
  <DocOverlay :doc-id="cv.docOverlay?.docId ?? null" :initial-unit-id="cv.docOverlay?.unitId" :initial-view="cv.docOverlay?.view" @close="cv.openDocReport(null)" />
  <SourceOverlay :table-id="cv.overlay.tableId" :match="cv.overlay.match" :card-id="cv.overlay.cardId"
    @close="cv.openSource(null)" @add="onAdd" />
  <PageInfo v-if="infoOpen" ref="infoRef" :left="infoLeft" @close="infoOpen = false" />
  </template>
  <NewCanvasDialog v-if="cv.creating" />
  </template>
</template>
