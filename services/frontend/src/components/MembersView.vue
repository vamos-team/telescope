<script setup lang="ts">
// 회원 관리(관리자, #230): 승인 대기 회원을 따로 모아 보고 버튼으로 승인한다. 전체 회원 목록도 본다.
// 규약은 backend api-spec 3.6. 승인 알림은 없으므로 승인한 사람에게는 따로 알려 준다
import { computed, onMounted, ref, watch } from "vue";
import { useCanvas } from "../stores/canvas";
import { approveMember, authErrorMessage, fetchMembers, type Member } from "../sync/http";
import { SyncError } from "../sync/outbox";
import NoticeBanner from "./NoticeBanner.vue";

const cv = useCanvas();
const members = ref<Member[]>([]);
const loading = ref(true), err = ref(""), done = ref("");
const approving = ref<number | null>(null);
const tab = ref<"pending" | "all">("pending");
const pending = computed(() => members.value.filter((m) => m.status === "PENDING"));
// 왼쪽 메뉴 `회원 관리` 옆 숫자를 목록과 맞춘다(승인하면 바로 줄어듦)
watch(pending, (p) => { if (!loading.value) cv.pendingMembers = p.length; });
const shown = computed(() => (tab.value === "pending" ? pending.value : members.value));

const ROLE = { ADMIN: "관리자", USER: "사용자" } as const;
const STATUS = { PENDING: "승인 대기", APPROVED: "승인됨" } as const;
/** 가입 시각(서버는 시간대 표기 없는 한국 시간) → 2026.11.30 14:05 */
const joined = (t: string) => t.slice(0, 16).replace(/-/g, ".").replace("T", " ");

function message(e: unknown) {
  if (e instanceof SyncError && e.code === "A004") return "관리자만 회원 관리를 볼 수 있습니다. 다시 로그인해 보세요.";
  return authErrorMessage(e);
}

async function load() {
  loading.value = true; err.value = "";
  try {
    members.value = await fetchMembers();
    cv.pendingMembers = pending.value.length;
    if (!pending.value.length && tab.value === "pending") tab.value = "all";
  } catch (e) { err.value = message(e); } finally { loading.value = false; }
}

async function approve(m: Member) {
  if (approving.value !== null) return;
  approving.value = m.id; err.value = ""; done.value = "";
  try {
    const updated = await approveMember(m.id);
    members.value = members.value.map((x) => (x.id === updated.id ? updated : x));
    done.value = `${updated.name}(${updated.employeeNo}) 님을 승인했습니다. 이제 로그인할 수 있습니다.`;
  } catch (e) { err.value = message(e); } finally { approving.value = null; }
}

onMounted(load);
</script>

<template>
  <section class="members" aria-labelledby="members-title">
    <header>
      <h1 id="members-title">회원 관리</h1>
      <button class="ghost" :disabled="loading" @click="load">새로고침</button>
    </header>
    <div class="seg" role="tablist" aria-label="회원 목록 보기">
      <button role="tab" :aria-selected="tab === 'pending'" @click="tab = 'pending'">승인 대기 <small>{{ pending.length }}</small></button>
      <button role="tab" :aria-selected="tab === 'all'" @click="tab = 'all'">전체 <small>{{ members.length }}</small></button>
    </div>
    <NoticeBanner v-if="done" tone="info">{{ done }}</NoticeBanner>
    <NoticeBanner v-if="err" tone="error">{{ err }}</NoticeBanner>
    <p v-if="loading" class="none">불러오는 중…</p>
    <p v-else-if="!shown.length && !err" class="none">{{ tab === "pending" ? "승인을 기다리는 회원이 없습니다." : "회원이 없습니다." }}</p>
    <table v-else-if="shown.length">
      <thead><tr><th>사번</th><th>이름</th><th>부서</th><th>직무</th><th>역할</th><th>상태</th><th>가입</th><th><span class="sr">승인</span></th></tr></thead>
      <tbody>
        <tr v-for="m in shown" :key="m.id" :data-status="m.status">
          <td>{{ m.employeeNo }}</td><td><b>{{ m.name }}</b></td><td>{{ m.dept ?? "—" }}</td><td>{{ m.job ?? "—" }}</td>
          <td>{{ ROLE[m.role] }}</td>
          <td><span class="badge" :data-status="m.status">{{ STATUS[m.status] }}</span></td>
          <td>{{ joined(m.createdAt) }}</td>
          <td>
            <button v-if="m.status === 'PENDING'" class="primary" :disabled="approving !== null"
              :aria-label="`${m.name} 승인`" @click="approve(m)">{{ approving === m.id ? "승인 중…" : "승인" }}</button>
          </td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
