<script setup lang="ts">
// 공통 알림 · 경고 · 오류 배너 (#496): 정보(info) · 주의(warn) · 오류(error) 단계와 inline · bar · toast 형태를 통일
import { noticeAriaLive, noticeRole, type NoticeTone, type NoticeVariant } from "./noticeBanner";

const props = withDefaults(defineProps<{
  tone?: NoticeTone;
  variant?: NoticeVariant;
  title?: string;
  dismissible?: boolean;
  dismissLabel?: string;
}>(), {
  tone: "info",
  variant: "inline",
  dismissible: false,
  dismissLabel: "닫기",
});

const emit = defineEmits<{ dismiss: [] }>();
</script>

<template>
  <div class="nbanner" :class="`nbanner--${props.variant}`" :data-tone="props.tone" :role="noticeRole(props.tone)" :aria-live="noticeAriaLive(props.tone)">
    <svg v-if="props.tone === 'warn'" class="nb-ico" viewBox="0 0 20 20" aria-hidden="true">
      <path d="M10 3.2l7.2 12.8H2.8z" /><path d="M10 8v3.6M10 14v.1" />
    </svg>
    <svg v-else-if="props.tone === 'error'" class="nb-ico" viewBox="0 0 20 20" aria-hidden="true">
      <circle cx="10" cy="10" r="7.5" /><path d="M10 6.5v4.5M10 13.8v.1" />
    </svg>
    <svg v-else class="nb-ico" viewBox="0 0 20 20" aria-hidden="true">
      <circle cx="10" cy="10" r="7.5" /><path d="M10 9v4.5M10 6.5v.1" />
    </svg>
    <div class="nb-body">
      <b v-if="props.title" class="nb-title">{{ props.title }}</b>
      <span class="nb-text"><slot /></span>
    </div>
    <div v-if="$slots.actions || props.dismissible" class="nb-acts">
      <slot name="actions" />
      <button v-if="props.dismissible" type="button" class="nb-close" @click="emit('dismiss')">{{ props.dismissLabel }}</button>
    </div>
    <small v-if="$slots.sub" class="nb-sub"><slot name="sub" /></small>
  </div>
</template>
