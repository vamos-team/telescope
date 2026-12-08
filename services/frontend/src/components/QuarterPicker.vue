<script setup lang="ts">
// 소유자의 기준 시점 바꾸기: 분기 드롭다운 + 확인 창(#617). 헤더 칩과 페이지 정보창이 함께 쓴다. trigger-class 등은 PeriodPicker로 넘어간다
import PeriodPicker from "./PeriodPicker.vue";
import { useCanvas, QUARTERS } from "../stores/canvas";
import { displayQuarter } from "../local/period";

const cv = useCanvas();
const options = QUARTERS.map((q) => ({ value: q, label: q }));
function pick(q: string) {
  const from = cv.pageQuarter;
  if (q === from) return;
  if (confirm(`기준 시점을 ${displayQuarter(from)}에서 ${displayQuarter(q)}로 바꿀까요?\n이후 분석·질문 생성·카드 구성은 새 기준 시점으로 실행됩니다. 지난 결과는 그대로 남습니다. 공유받은 사람 모두에게 반영됩니다.`)) cv.changeQuarter(q);
}
</script>

<template>
  <PeriodPicker align="left" :model-value="cv.pageQuarter" :label="cv.pageQuarter" :options="options"
    aria-label="기준 시점 바꾸기" title="기준 시점: 이 시점 이전에 발행된 자료만 예측에 씀 · 눌러서 바꾸기" @update:model-value="pick" />
</template>
