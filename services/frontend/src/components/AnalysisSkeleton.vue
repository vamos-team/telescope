<script setup lang="ts">
// 분석 탭 로딩 스켈레톤(#495): 검토 내역 · 애널리스트 질문 · 세션 목록 초기 로딩의 실제 섹션 구조를 미리 보여 준다.
import SkeletonBlock from "./SkeletonBlock.vue";
import { formatElapsed } from "./analysisLoading";

defineProps<{
  mode: "review" | "questions" | "list-sidebar" | "list-body";
  message?: string;
  elapsedSec?: number;
}>();
</script>

<template>
  <!-- 왼쪽 세션 목록 스켈레톤 -->
  <div v-if="mode === 'list-sidebar'" class="askel-list" aria-busy="true" aria-label="분석 목록을 불러오는 중">
    <div v-for="i in 3" :key="i" class="askel-li" aria-hidden="true">
      <SkeletonBlock width="62%" height="14px" />
      <SkeletonBlock width="48%" height="11px" />
      <div class="askel-tags">
        <SkeletonBlock width="56px" height="20px" radius="6px" />
        <SkeletonBlock width="52px" height="20px" radius="6px" />
      </div>
    </div>
  </div>

  <!-- 분석 목록 초기 로딩 본문 스켈레톤 -->
  <div v-else-if="mode === 'list-body'" class="rep">
    <article class="doc">
      <div class="askel">
        <div class="askel-status">
          <span class="askel-dot" aria-hidden="true" />
          <b>{{ message || "분석 목록을 불러오는 중…" }}</b>
        </div>
        <div class="askel-body" aria-busy="true" aria-label="분석 목록을 불러오는 중">
          <div class="dtop" aria-hidden="true">
            <SkeletonBlock width="180px" height="30px" radius="var(--r-md)" />
            <div class="meta">
              <SkeletonBlock width="220px" height="14px" />
            </div>
          </div>
          <section class="askel-sec" aria-hidden="true">
            <SkeletonBlock width="110px" height="20px" />
            <SkeletonBlock :lines="2" height="15px" last-width="78%" />
            <div class="askel-tbl">
              <div class="askel-trow head">
                <SkeletonBlock width="70%" height="12px" />
                <SkeletonBlock width="60%" height="12px" />
                <SkeletonBlock width="60%" height="12px" />
                <SkeletonBlock width="60%" height="12px" />
              </div>
              <div v-for="r in 3" :key="r" class="askel-trow">
                <SkeletonBlock width="55%" height="13px" />
                <SkeletonBlock width="45%" height="13px" />
                <SkeletonBlock width="45%" height="13px" />
                <SkeletonBlock width="45%" height="13px" />
              </div>
            </div>
          </section>
        </div>
      </div>
    </article>
  </div>

  <!-- 검토 내역 스켈레톤 (1. 총평 · 2. 근거 검토 · 3. AI 인사이트 · 4. 보완하면 좋을 근거) -->
  <div v-else-if="mode === 'review'" class="askel">
    <div class="askel-status">
      <span class="askel-dot" aria-hidden="true" />
      <b>{{ message || "캔버스의 카드 · 연결 · 메모를 정리하는 중…" }}</b>
      <small v-if="elapsedSec && elapsedSec > 0">{{ formatElapsed(elapsedSec) }} 경과</small>
    </div>

    <div class="askel-body" aria-busy="true" aria-label="검토 내역을 생성하는 중">
      <section class="askel-sec">
        <h2>1. 총평</h2>
        <SkeletonBlock :lines="2" height="15px" last-width="76%" />
        <div class="askel-tbl" aria-hidden="true">
          <div class="askel-trow head">
            <SkeletonBlock width="65%" height="12px" />
            <SkeletonBlock width="50%" height="12px" />
            <SkeletonBlock width="55%" height="12px" />
            <SkeletonBlock width="55%" height="12px" />
          </div>
          <div v-for="r in 3" :key="r" class="askel-trow">
            <SkeletonBlock width="58%" height="14px" />
            <SkeletonBlock width="38%" height="14px" />
            <SkeletonBlock width="38%" height="14px" />
            <SkeletonBlock width="38%" height="14px" />
          </div>
        </div>
      </section>

      <section class="askel-sec">
        <h2>2. 근거 검토</h2>
        <div v-for="i in 2" :key="i" class="askel-card" aria-hidden="true">
          <div class="askel-card-h">
            <SkeletonBlock width="120px" height="16px" />
            <SkeletonBlock width="62px" height="22px" radius="6px" />
            <SkeletonBlock class="right" width="96px" height="26px" radius="8px" />
          </div>
          <SkeletonBlock :lines="2" height="15px" last-width="82%" />
          <SkeletonBlock width="84px" height="12px" />
          <SkeletonBlock :lines="2" height="13px" last-width="70%" />
          <div class="askel-aip">
            <SkeletonBlock width="120px" height="12px" />
            <SkeletonBlock style="margin-top:8px" width="88%" height="14px" />
          </div>
        </div>
      </section>

      <section class="askel-sec">
        <h2>3. AI 인사이트</h2>
        <div class="askel-card" aria-hidden="true">
          <SkeletonBlock width="46%" height="17px" />
          <SkeletonBlock :lines="3" height="14px" last-width="72%" />
          <div class="askel-aip">
            <SkeletonBlock width="72px" height="12px" />
            <SkeletonBlock style="margin-top:8px" :lines="2" height="14px" last-width="80%" />
          </div>
        </div>
      </section>

      <section class="askel-sec">
        <h2>4. 보완하면 좋을 근거</h2>
        <SkeletonBlock :lines="2" height="15px" last-width="64%" />
      </section>
    </div>
  </div>

  <!-- 애널리스트 질문 스켈레톤 (투자 요지 · 기준 재무 요약 · 핵심 쟁점 · 예상 질문) -->
  <div v-else class="askel">
    <div class="askel-status">
      <span class="askel-dot" aria-hidden="true" />
      <b>{{ message || "근거가 충분한 주장을 모으는 중…" }}</b>
      <small v-if="elapsedSec && elapsedSec > 0">{{ formatElapsed(elapsedSec) }} 경과</small>
    </div>

    <div class="askel-body" aria-busy="true" aria-label="애널리스트 질문을 생성하는 중">
      <section class="askel-sec">
        <h2>투자 요지</h2>
        <SkeletonBlock :lines="3" height="15px" last-width="74%" />
      </section>

      <section class="askel-sec">
        <h2>기준 재무 요약</h2>
        <div class="askel-tbl" aria-hidden="true">
          <div class="askel-trow head">
            <SkeletonBlock width="60%" height="12px" />
            <SkeletonBlock width="50%" height="12px" />
            <SkeletonBlock width="65%" height="12px" />
            <SkeletonBlock width="45%" height="12px" />
          </div>
          <div v-for="r in 3" :key="r" class="askel-trow">
            <SkeletonBlock width="68%" height="14px" />
            <SkeletonBlock width="44%" height="14px" />
            <SkeletonBlock width="48%" height="14px" />
            <SkeletonBlock width="56px" height="20px" radius="4px" />
          </div>
        </div>
      </section>

      <section class="askel-sec">
        <h2>핵심 쟁점</h2>
        <div v-for="i in 2" :key="i" class="askel-card" aria-hidden="true">
          <SkeletonBlock width="42%" height="16px" />
          <SkeletonBlock :lines="2" height="14px" last-width="84%" />
          <div class="askel-tags">
            <SkeletonBlock width="64px" height="20px" radius="4px" />
            <SkeletonBlock width="64px" height="20px" radius="4px" />
          </div>
        </div>
      </section>

      <section class="askel-sec">
        <h2>예상 질문</h2>
        <div v-for="i in 3" :key="i" class="askel-card" aria-hidden="true">
          <div class="askel-tags">
            <SkeletonBlock width="28px" height="16px" />
            <SkeletonBlock width="76px" height="22px" radius="6px" />
            <SkeletonBlock width="68px" height="22px" radius="6px" />
          </div>
          <SkeletonBlock width="86%" height="18px" />
          <SkeletonBlock :lines="2" height="14px" last-width="72%" />
          <div class="askel-tags">
            <SkeletonBlock width="70px" height="20px" radius="4px" />
            <SkeletonBlock width="70px" height="20px" radius="4px" />
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
