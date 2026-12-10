<script setup lang="ts">
// 캔버스 연결선(사용자 실선 · 근거 점선 공용):
// - 실시간 노드 위치·크기에서 각 변의 정중앙 좌표를 직접 계산해 출발·도착 점과 항상 100% 일치시킨다.
// - curve(곡선): 출발·도착 점을 잇는 베지어 곡선(getBezierPath). 카드를 피해 돌아가지 않는다(#839).
// - step(직각): 장애물을 피해 돌아가며 45도 라운드로 꺾이는 경로(routeStepEdge)
import { computed } from "vue";
import { BaseEdge, EdgeLabelRenderer, getBezierPath, getSmoothStepPath, useVueFlow, type EdgeProps } from "@vue-flow/core";
import { memberOf } from "../../stores/canvas";
import { bezierLabelPoint, handleAnchor, routeStepEdge, type EdgeRouteMode, type Rect, type Side } from "../edgeRouting";

const props = defineProps<EdgeProps<{ memo?: string; by?: string; style?: EdgeRouteMode; onOpen?: (id: string) => void }>>();
const { findNode, getNodes } = useVueFlow("canvas");

const routed = computed(() => {
  const mode: EdgeRouteMode = props.data?.style ?? "curve";
  const sPos = props.sourcePosition as Side;
  const tPos = props.targetPosition as Side;

  const sn = findNode(props.source);
  const tn = findNode(props.target);
  const [sx, sy] = sn && sn.dimensions.width > 0 && sn.dimensions.height > 0
    ? handleAnchor({ x: sn.computedPosition.x, y: sn.computedPosition.y, w: sn.dimensions.width, h: sn.dimensions.height }, sPos)
    : [props.sourceX, props.sourceY];
  const [tx, ty] = tn && tn.dimensions.width > 0 && tn.dimensions.height > 0
    ? handleAnchor({ x: tn.computedPosition.x, y: tn.computedPosition.y, w: tn.dimensions.width, h: tn.dimensions.height }, tPos)
    : [props.targetX, props.targetY];

  const rects = (): Rect[] => getNodes.value.map((n) => ({
    id: n.id,
    x: n.computedPosition.x,
    y: n.computedPosition.y,
    w: n.dimensions.width || 400,
    h: n.dimensions.height || 300,
  }));

  if (mode === "step") {
    const res = routeStepEdge({
      sx, sy, sourcePos: sPos,
      tx, ty, targetPos: tPos,
      obstacles: rects(),
      sourceId: props.source,
      targetId: props.target,
      margin: 16,
      stub: 36,
      borderRadius: 24,
    });
    if (res) return [res.path, res.labelX, res.labelY] as const;
    const fallback = getSmoothStepPath({
      sourceX: sx, sourceY: sy, sourcePosition: props.sourcePosition,
      targetX: tx, targetY: ty, targetPosition: props.targetPosition,
      borderRadius: 24,
    });
    return [fallback[0], fallback[1], fallback[2]] as const;
  }

  const bezier = getBezierPath({
    sourceX: sx, sourceY: sy, sourcePosition: props.sourcePosition,
    targetX: tx, targetY: ty, targetPosition: props.targetPosition,
  });
  if (!props.data?.memo) return [bezier[0], bezier[1], bezier[2]] as const;
  // 메모 버튼은 카드 위 층이라, 곡선 가운데가 사이 카드 안이면 카드 밖의 가까운 점으로 옮긴다
  const others = rects().filter((r) => r.id !== props.source && r.id !== props.target);
  const [lx, ly] = bezierLabelPoint(sx, sy, sPos, tx, ty, tPos, others);
  return [bezier[0], lx, ly] as const;
});
const who = computed(() => props.data?.by ?? "");
const m = computed(() => memberOf(who.value));
</script>

<template>
  <BaseEdge :id="id" :path="routed[0]" :marker-end="markerEnd" :style="style" :interaction-width="24" />
  <EdgeLabelRenderer v-if="data?.memo">
    <button type="button" class="eav nodrag nopan" :style="{ transform: `translate(-50%, -50%) translate(${routed[1]}px, ${routed[2]}px) scale(var(--iz, 1))` }"
      :data-tip="`${who}${m ? ' · ' + m.dept : ''}: ${data.memo}`" :aria-label="`${who} 메모: ${data.memo}`" @click.stop="data.onOpen?.(id)">
      <svg viewBox="0 0 20 20" aria-hidden="true">
        <path d="M4.5 3.5h11a1 1 0 0 1 1 1v7.6L12.6 16H4.5a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z" />
        <path d="M12.5 16v-3.5a.5.5 0 0 1 .5-.5h3.5M7 8h6M7 11h4" />
      </svg>
    </button>
  </EdgeLabelRenderer>
</template>
