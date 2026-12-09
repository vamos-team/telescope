<script setup lang="ts">
// 카드 머리의 회사 태그(#689). 자료 검색 · 왼쪽 패널과 같은 CompanyTag(회사색, 종류색과 따로)를 그대로 쓴다
import { computed } from "vue";
import { api } from "../../api";
import { tryTable } from "../../local/server";
import { panelOf } from "../../local/dashboard";
import { useCanvas } from "../../stores/canvas";
import CompanyTag from "../CompanyTag.vue";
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
  <span v-if="tags.length" class="kco"><CompanyTag v-for="t in tags" :key="t.label" :company="t.label" /></span>
</template>
