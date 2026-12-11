// 화면 이벤트(snake_case, 목업 계산 엔진과 같은 형식) ↔ 서버 이벤트(camelCase) 변환과 서버 메시지 타입.
// 화면 안에서는 목업(local/server.ts)이 비교·태그·컨텍스트를 계산하므로 기존 형식을 그대로 쓰고,
// 서버로 보낼 때만 규약(docs/backend/api-spec.md 5장) 형식으로 바꾼다.
import type { CanvasEvent } from "../api";

/** 서버 이벤트 한 건. 필드는 camelCase. */
export type ServerEvent = { type: string; [k: string]: unknown };

/** 글 버전. text는 메모 카드 본문, memo는 카드 메모·선 메모. */
export interface TextVersions { text?: number; memo?: number }

/** POST /canvases/{id}/events 성공 응답의 data. */
export interface EventsResponse { lastSeq: number; firstChangedLayer: string | null; textVersions: Record<string, TextVersions> }

/** 409 K003 응답의 data: 지금 서버에 저장된 글. */
export interface TextConflict { targetId: string; field: "text" | "memo"; text: string | null; version: number }

/**
 * 서버 응답·실시간 메시지의 사람(backend api-spec 4장, #149). 이름·부서는 서버가 채운다.
 * 사용자가 없으면(삭제 등) name·dept는 null이다.
 */
export interface UserRef { id: number; name?: string | null; dept?: string | null }

/** /topic/canvases/{id}/events: 커밋된 이벤트 묶음. */
export interface EventsMessage {
  firstSeq: number; lastSeq: number; requestId: string; author: UserRef;
  events: ServerEvent[]; textVersions: Record<string, TextVersions>;
  /** 묶음을 보낸 곳 web · stela(표시용, backend api-spec 5.5). 비어 있으면 web */
  source?: string;
}

/** 카드를 만든 경로(#569, 표시용). stela(stella 에이전트)가 만들었거나 AI 카드 구성 실행 번호가 있을 때만 값을 둔다. */
export interface CardOrigin { createdSource?: "stela"; cardPlanRunId?: number }

/** 서버 값(카드 필드 또는 메시지 source · 이벤트 cardPlanRunId)을 카드 경로로 바꾼다. 값이 없거나 web · 0 이하면 비운다. */
export function cardOrigin(source: unknown, planRunId: unknown): CardOrigin {
  return {
    ...(source === "stela" ? { createdSource: "stela" as const } : {}),
    ...(typeof planRunId === "number" && Number.isInteger(planRunId) && planRunId > 0 ? { cardPlanRunId: planRunId } : {}),
  };
}

/** /topic/canvases/{id}/cursors. 보낸 사람도 받으므로 자기 것은 무시한다. */
export interface CursorMessage { user: UserRef; x: number; y: number }

/** 캔버스 좌표의 보이는 사각형(왼쪽 위 + 크기). /app/canvases/{id}/viewport로 보낸다(#636). */
export interface ViewportRect { x: number; y: number; width: number; height: number }

/**
 * 영역에 함께 싣는 돋보기 상태(#965, 서버 #966 · canvas.md 17장 V5). 돋보기를 켜고 카드를 비추는 중이면 그 카드 ID,
 * 끄거나 비추는 카드가 없으면 null. 서버는 UUID 모양이 아니면 이 칸만 버리고 영역은 보낸다.
 */
export interface ViewportLens { cardId: string }
/** 다른 사람에게 알리는 영역과 돋보기 상태 */
export interface SharedViewport extends ViewportRect { lens: ViewportLens | null }

/**
 * /topic/canvases/{id}/viewports. 다른 사람이 보고 있는 영역. 보낸 사람도 받으므로 자기 것은 무시한다(#636).
 * `lens`는 예전 서버 · 예전 파드를 거치면 칸이 없을 수 있어 없으면 돋보기 없음으로 본다(#965).
 */
export interface ViewportMessage extends ViewportRect { user: UserRef; lens?: ViewportLens | null }

/** /topic/canvases/{id}/presence. */
export interface PresenceMessage { type: "join" | "leave"; user: UserRef }

/** /user/queue/canvases: 나에게만 오는 알림. */
export interface CanvasNotice { type: "revoked" | "deleted" | "role_changed"; canvasId: number; role?: "owner" | "edit" | "view" }

const TO_SERVER: Record<string, string> = {
  card_id: "cardId", table_id: "tableId", doc_id: "docId", link_id: "linkId",
  concept_id: "conceptId", compare_id: "compareId", base_version: "baseVersion",
};
const TO_LOCAL: Record<string, string> = Object.fromEntries(Object.entries(TO_SERVER).map(([k, v]) => [v, k]));
/** 화면에만 있는 필드. 작성자는 서버가 토큰으로 정한다. */
const LOCAL_ONLY = new Set(["author"]);
/** 카드를 새로 만드는 이벤트. 서버에 위치(x, y)를 함께 보낸다. */
/** 시각화 카드는 create_compare(view: "chart")로 만든다. */
export const ADD_TYPES = new Set(["add_card", "add_doc", "add_dash", "add_memo", "create_compare", "add_summary", "add_analyst_view"]);

/**
 * 화면 이벤트를 서버 이벤트로 바꾼다.
 *
 * @param pos 새 카드면 그 카드의 지금 위치(서버에 저장해 다시 열 때 같은 자리에 둔다)
 */
export function toServerEvent(e: CanvasEvent, pos?: { x: number; y: number }): ServerEvent {
  const out: ServerEvent = { type: e.type };
  for (const [k, v] of Object.entries(e)) {
    if (k === "type" || LOCAL_ONLY.has(k)) continue;
    out[TO_SERVER[k] ?? k] = v;
  }
  if (pos && ADD_TYPES.has(e.type)) {
    out.x ??= pos.x;
    out.y ??= pos.y;
  }
  return out;
}

/** 서버 이벤트(다른 사람의 변경)를 화면 이벤트 형식으로 바꾼다. */
export function fromServerEvent(e: ServerEvent): CanvasEvent {
  const out: CanvasEvent = { type: e.type };
  for (const [k, v] of Object.entries(e)) {
    if (k === "type") continue;
    out[TO_LOCAL[k] ?? k] = v;
  }
  return out;
}

/**
 * 글을 고치는 이벤트면 대상과 글 종류를 돌려준다. 기준 버전을 붙이고 충돌을 고를 때 쓴다.
 * 메모 카드 본문(edit_memo) → text, 카드 메모(set_card_memo)·선 메모(set_link_memo) → memo.
 */
export function textTarget(e: CanvasEvent): { id: string; field: "text" | "memo" } | null {
  if (e.type === "edit_memo") return { id: String(e.card_id), field: "text" };
  if (e.type === "set_card_memo") return { id: String(e.card_id), field: "memo" };
  if (e.type === "set_link_memo") return { id: String(e.link_id), field: "memo" };
  return null;
}
