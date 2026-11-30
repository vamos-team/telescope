<script setup lang="ts">
// 헤더 접속자 영역: 현재 로그인한 협업자 목록을 확인하고 따라갈 사용자를 선택한다(#244)
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import { useCanvas } from "../stores/canvas";

const emit = defineEmits<{ follow: [userId: number] }>();
const cv = useCanvas();

const open = ref(false);
const btn = ref<HTMLButtonElement | null>(null);
const pop = ref<HTMLElement | null>(null);
const pos = ref({ top: 56, right: 20 });

const collaborators = computed(() => cv.onlineCollaborators);
const othersCount = computed(() => collaborators.value.filter((c) => !c.isMe).length);
const following = computed(() => cv.followingUser);

function updatePos() {
  const r = btn.value?.getBoundingClientRect();
  if (!r) return;
  pos.value = { top: Math.round(r.bottom + 8), right: Math.max(12, Math.round(window.innerWidth - r.right)) };
}

function toggle() {
  if (open.value) {
    close(true);
    return;
  }
  open.value = true;
  nextTick(() => {
    updatePos();
    pop.value?.querySelector<HTMLElement>('[role="menuitem"], .x')?.focus();
  });
}

function close(restoreFocus = false) {
  if (!open.value) return;
  open.value = false;
  if (restoreFocus) nextTick(() => btn.value?.focus());
}

function selectUser(id: number, isMe: boolean) {
  if (isMe) return;
  if (cv.followingUserId === id) {
    cv.stopFollowing();
    close(true);
    return;
  }
  const ok = cv.startFollowing(id);
  close(true);
  if (ok) emit("follow", id);
}

function onKey(e: KeyboardEvent) {
  if (e.key === "Escape" && open.value) {
    e.stopPropagation();
    close(true);
  }
}

watch(open, (v) => {
  if (v) {
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("resize", updatePos);
  } else {
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("resize", updatePos);
  }
});

watch(() => cv.canvasId, () => close(false));
onUnmounted(() => {
  window.removeEventListener("keydown", onKey, true);
  window.removeEventListener("resize", updatePos);
});
</script>

<template>
  <button
    ref="btn"
    type="button"
    class="presence"
    :data-following="!!following"
    :aria-expanded="open"
    aria-haspopup="menu"
    :title="collaborators.map((c) => c.name).join(', ')"
    @click="toggle"
  >
    <template v-if="following">
      <i class="pdot" :style="{ background: following.color }" aria-hidden="true" />
      <span>{{ following.name }} 따라가는 중</span>
    </template>
    <template v-else>
      <span>접속 {{ collaborators.length }}명</span>
    </template>
    <svg class="pchev" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 4.5 6 7.5 9 4.5" /></svg>
  </button>

  <Teleport to="body">
    <div v-if="open" class="presence-bg" @click.self="close(true)">
      <section ref="pop" class="presence-pop" role="menu" aria-label="접속 중인 협업자" :style="{ top: pos.top + 'px', right: pos.right + 'px' }">
        <header>
          <h2>접속 중인 협업자 <b>{{ collaborators.length }}</b></h2>
          <button type="button" class="x" aria-label="닫기" @click="close(true)">✕</button>
        </header>
        <p v-if="!othersCount" class="pempty">현재 함께 접속한 협업자가 없습니다.</p>
        <ul class="plist">
          <li v-for="c in collaborators" :key="c.id">
            <div v-if="c.isMe" class="prow me">
              <span class="pav" :style="{ '--c': c.color }">{{ c.name[0] }}</span>
              <span class="pname"><b>{{ c.name }}</b><small>나</small></span>
            </div>
            <button
              v-else
              type="button"
              role="menuitem"
              class="prow"
              :class="{ active: c.isFollowing, nocursor: !c.hasCursor }"
              @click="selectUser(c.id, c.isMe)"
            >
              <span class="pav" :style="{ '--c': c.color }">{{ c.name[0] }}</span>
              <span class="pname">
                <b>{{ c.name }}</b>
                <small>{{ c.isFollowing ? "따라가는 중 · 눌러서 종료" : c.hasCursor ? "눌러서 위치 따라가기" : "커서 위치 대기 중" }}</small>
              </span>
              <span class="pbadge" :class="{ on: c.isFollowing, wait: !c.hasCursor }">
                {{ c.isFollowing ? "종료" : c.hasCursor ? "따라가기" : "대기" }}
              </span>
            </button>
          </li>
        </ul>
      </section>
    </div>
  </Teleport>
</template>
