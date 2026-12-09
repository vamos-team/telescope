<script setup lang="ts">
// 카드 머리 종류 칩 옆의 회사 태그(#689). 색은 회사색(왼쪽 패널 · 자료 검색의 .co-tag[data-co])이고 종류색과 따로다
import { computed } from "vue";
import { api } from "../../api";
import { tryTable } from "../../local/server";
import { panelOf } from "../../local/dashboard";
import { useCanvas } from "../../stores/canvas";
import { cardCompanies, companyTags, dashCompany, type CardLike, type CompanyDeps } from "../cardCompany";

// card: 화면 카드. evidence: AI 요약처럼 근거 카드들의 회사를 모을 때. company: 애널리스트처럼 실행 결과가 회사를 줄 때
const props = defineProps<{ card?: CardLike; evidence?: CardLike[]; company?: string }>();
const cv = useCanvas();
const deps: CompanyDeps = {
  table: (id) => tryTable(id)?.company,
  doc: (id) => api.docs.get(id)?.company,
  dash: (id) => { const p = panelOf(id); return p ? dashCompany(p) : undefined; },
  card: (id) => cv.cards.find((c) => c.id === id),
};
const tags = computed(() => companyTags([
  ...(props.company ? [props.company] : []),
  ...(props.card ? cardCompanies(props.card, deps) : []),
  ...(props.evidence ?? []).flatMap((c) => cardCompanies(c, deps)),
]));
</script>

<template>
  <span v-if="tags.length" class="kco"><span v-for="t in tags" :key="t.label" class="co-tag sm" :data-co="t.co">{{ t.label }}</span></span>
</template>
