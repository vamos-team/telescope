// 협업자 화면 따라가기(Follow, #637). 서버 모드에서만 켠다.
// - 내 화면: 캔버스에 보이는 영역이 바뀌면 다른 사람에게 알린다(보내는 빈도 · 같은 값 거르기는 연결 쪽, sync/realtime.ts).
// - 따라가기: 고른 사람이 보고 있는 영역을 내 창 크기에 맞춰 맞추고, 그 사람이 움직이면 계속 맞춘다.
//   영역을 아직 못 받았으면 그 사람 커서를 가운데로 둔다(영역을 보내지 않는 예전 화면과 섞여 있을 때).
// - 끝내기: 중지 버튼 · Esc(unfollow)는 따라가기 전 내 화면으로 돌아간다. 직접 드래그 · 확대 · 편집(stopByUser)이나
//   대상이 나감 · 연결 끊김은 지금 자리에 멈춘다.
// - 프로그램이 옮긴 화면은 onMoveStart의 event가 없어 "직접 조작"으로 보지 않는다(Vue Flow 동작).
// - 따라가는 중에는 내 창 영역 대신 대상 영역을 그대로 알린다(sharedRect). 창 비율이 다른 두 사람이 서로 따라가도
//   영역이 점점 커지지 않고, A→B→C처럼 이어 따라가도 C가 A의 화면을 본다.
// - 돋보기 상태(#965)도 영역에 함께 알린다. 따라가는 중에는 대상의 돋보기를 그대로 넘긴다(sharedLens, 영역과 같은 규칙).
//   대상이 돋보기로 비추는 카드를 띄우는 것은 App이 followingUser.lens로 한다.
import { onUnmounted, watch, type Ref } from "vue";
import type { VueFlowStore } from "@vue-flow/core";
import { useCanvas } from "../stores/canvas";
import { fitRect, sharedLens, sharedRect, visibleRect, type FlowViewport } from "../sync/viewportSync";

/** 캔버스 확대 허용 범위(App.vue의 VueFlow min-zoom · max-zoom과 같게) */
export const FOLLOW_MIN_ZOOM = 0.2;
export const FOLLOW_MAX_ZOOM = 2;
/** 처음 맞출 때(또는 캔버스 화면으로 돌아올 때)와 따라가는 중 움직임을 맞출 때의 애니메이션 시간(ms) */
const JUMP_MS = 300;
const TRACK_MS = 120;
/** 자동 종료 안내를 닫는 시간(ms) */
const NOTICE_MS = 5000;

/**
 * @param ownLens 내 돋보기로 비추는 카드 ID(돋보기를 껐거나 비추는 카드가 없으면 null, #965)
 */
export function useCollaboratorFollow(flow: VueFlowStore, view: Ref<"canvas" | "report" | "analysis">, enabled: boolean,
                                      ownLens: () => string | null = () => null) {
  const cv = useCanvas();
  /** 따라가기 전 내 화면. 중지 버튼 · Esc로 끝낼 때 돌아간다. 다른 사람으로 바꿔 따라가도 처음 값을 유지한다 */
  let home: FlowViewport | null = null;
  /** 이번 종료가 "내 화면으로 돌아가기"인지 */
  let restoreOnStop = false;
  /** 지금 대상에 한 번이라도 맞췄는지. 처음은 천천히(JUMP_MS), 이후는 짧게(TRACK_MS) 맞춘다 */
  let settled = false;
  let raf = 0;
  let noticeTimer = 0;

  const size = () => ({ width: flow.dimensions.value.width, height: flow.dimensions.value.height });

  // ---- 내 화면 알리기 ----
  if (enabled) {
    watch([() => flow.viewport.value, () => flow.dimensions.value.width, () => flow.dimensions.value.height,
      () => cv.followingUser?.viewport, () => cv.followingUser?.lens, ownLens], () => {
      // 캔버스가 숨겨져 크기가 0이고 따라가는 영역도 없으면 보내지 않는다
      const rect = sharedRect(cv.followingUser?.viewport ?? null, visibleRect(flow.viewport.value, size()));
      const lens = sharedLens(cv.followingUserId != null, cv.followingUser?.lens ?? null, ownLens());
      if (rect) cv.sendViewport({ ...rect, lens });
    }, { deep: true });
  }

  // ---- 대상 화면에 맞추기 ----
  function apply() {
    const target = cv.followingUser;
    if (!target || view.value !== "canvas") return;
    const duration = settled ? TRACK_MS : JUMP_MS;
    if (target.viewport) {
      const next = fitRect(target.viewport, size(), FOLLOW_MIN_ZOOM, FOLLOW_MAX_ZOOM);
      if (!next) return;
      flow.setViewport(next, { duration });
    } else if (target.cursor) {
      flow.setCenter(target.cursor.x, target.cursor.y, { zoom: flow.viewport.value.zoom, duration });
    } else {
      return;  // 받은 것이 없으면 기다린다(받는 대로 맞춤)
    }
    settled = true;
  }
  /** 같은 프레임에 여러 값이 바뀌어도 한 번만 맞춘다 */
  function schedule() {
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(apply);
  }
  watch(() => cv.followingUser?.viewport, schedule, { deep: true });
  watch(() => cv.followingUser?.cursor, () => { if (!cv.followingUser?.viewport) schedule(); }, { deep: true });
  watch([() => flow.dimensions.value.width, () => flow.dimensions.value.height], schedule);
  watch(view, (v) => {
    if (v !== "canvas") return;
    settled = false;  // 분석 화면에서 돌아오면 그 사이 움직인 만큼 다시 천천히 맞춘다
    schedule();
  });
  // 시작 · 종료를 바뀌는 즉시 처리한다(sync). 한 틱 안에 "중지 → 다시 따라가기"가 겹쳐도 돌아가기 표시가 다음 종료로 새지 않는다
  watch(() => cv.followingUserId, (id, prev) => {
    cancelAnimationFrame(raf);
    if (id != null) {
      if (prev == null) home = { ...flow.viewport.value };
      settled = false;
      schedule();
      return;
    }
    if (restoreOnStop && home) flow.setViewport(home, { duration: JUMP_MS });
    restoreOnStop = false;
    home = null;
  }, { flush: "sync" });

  // 직접 드래그 · 휠 · 터치로 캔버스를 움직이면 그 자리에서 멈춘다(프로그램이 옮긴 화면은 event가 없다)
  flow.onMoveStart(({ event }) => {
    if (event && cv.followingUserId != null) stopByUser();
  });

  watch(() => cv.followNotice, (msg) => {
    clearTimeout(noticeTimer);
    if (msg) noticeTimer = window.setTimeout(() => { cv.clearFollowNotice(); }, NOTICE_MS);
  });

  onUnmounted(() => {
    cancelAnimationFrame(raf);
    clearTimeout(noticeTimer);
  });

  /** 접속자 메뉴에서 따라가기를 시작한 뒤: 분석 화면이면 캔버스로 돌아온다(맞추기는 화면 전환을 보고 한다). */
  function onFollowStart() {
    view.value = "canvas";
  }
  /** 중지 버튼 · Esc: 따라가기 전 내 화면으로 돌아간다. */
  function unfollow() {
    if (cv.followingUserId == null) return;
    restoreOnStop = true;
    cv.stopFollowing();
  }
  /** 직접 화면을 옮기거나 편집을 시작할 때: 지금 자리에 멈춘다. */
  function stopByUser() {
    if (cv.followingUserId == null) return;
    cv.stopFollowing();  // 예약된 맞추기는 followingUserId 감시가 바로 취소한다
  }

  return { onFollowStart, unfollow, stopByUser };
}
