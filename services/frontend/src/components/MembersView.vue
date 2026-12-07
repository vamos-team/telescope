<script setup lang="ts">
// 회원 관리(관리자, #230): 승인 대기 회원을 따로 모아 보고 버튼으로 승인 · 거절한다. 전체 회원 목록에서 일반 회원을 강퇴한다(#517).
// 규약은 backend api-spec 3.6. 승인 · 거절 · 강퇴 알림은 없으므로 당사자에게는 따로 알려 준다.
// 거절 · 강퇴는 행을 지우지 않고 상태만 바뀌며, 당사자는 같은 사번으로 다시 가입 신청할 수 있다(#515)
// 다시 신청한 회원은 `재신청`으로 표시하고, 강퇴 후 재신청이면 예전 페이지 · 공유를 이어받으므로 승인 전에 한 번 묻는다(#536)
import { computed, onMounted, ref, watch } from "vue";
import { useCanvas } from "../stores/canvas";
import { approveMember, authErrorMessage, fetchMembers, rejectMember, removeMember, type Member } from "../sync/http";
import { SyncError } from "../sync/outbox";
import NoticeBanner from "./NoticeBanner.vue";
import { approveConfirm, formatJoined, isReapplied, reappliedHint, sortByApplied } from "./memberRows";

const cv = useCanvas();
const members = ref<Member[]>([]);
const loading = ref(true), err = ref(""), done = ref("");
/** 처리 중인 회원과 동작. 한 번에 하나만 처리한다 */
const busy = ref<{ id: number; action: Action } | null>(null);
const tab = ref<"pending" | "all">("pending");
// 승인 대기는 최근 신청순(재신청 시각 기준)으로 다시 정렬한다(#536 리뷰)
const pending = computed(() => sortByApplied(members.value.filter((m) => m.status === "PENDING")));
// 왼쪽 메뉴 `회원 관리` 옆 숫자를 목록과 맞춘다(승인하면 바로 줄어듦)
watch(pending, (p) => { if (!loading.value) cv.pendingMembers = p.length; });
const shown = computed(() => (tab.value === "pending" ? pending.value : members.value));

const ROLE = { ADMIN: "관리자", USER: "사용자" } as const;
const STATUS = { PENDING: "승인 대기", APPROVED: "승인됨", REJECTED: "거절됨", REMOVED: "강퇴됨" } as const;
/** 강퇴할 수 있는 회원: 승인된 일반 회원이고 본인이 아님(관리자는 서버도 막는다, A010) */
const removable = (m: Member) => m.status === "APPROVED" && m.role === "USER" && m.id !== cv.user?.id;
/** 줄마다 보일 버튼: 승인 대기는 승인 · 거절, 강퇴할 수 있는 회원은 강퇴. 거절 · 강퇴된 회원은 재신청을 기다린다 */
const actionsOf = (m: Member): Action[] => (m.status === "PENDING" ? ["approve", "reject"] : removable(m) ? ["remove"] : []);

function message(e: unknown) {
  if (e instanceof SyncError && e.code === "A004") return "관리자만 회원 관리를 볼 수 있습니다. 다시 로그인해 보세요.";
  if (e instanceof SyncError && e.code === "A010") return "회원 상태가 바뀌어 처리하지 못했습니다. 새로고침 후 다시 확인해 주세요.";
  return authErrorMessage(e);
}

type Action = "approve" | "reject" | "remove";
const ACTIONS: Record<Action, { call: (id: number) => Promise<Member>; label: string; doing: string;
  confirm?: (m: Member) => string | undefined; done: (m: Member) => string }> = {
  approve: { call: approveMember, label: "승인", doing: "승인 중…", confirm: approveConfirm,
    done: (m) => `${who(m)} 님을 승인했습니다. 이제 로그인할 수 있습니다.` },
  reject: { call: rejectMember, label: "거절", doing: "거절 중…",
    confirm: (m) => `${who(m)} 님의 가입을 거절할까요? 같은 사번으로 다시 신청할 수 있습니다.`,
    done: (m) => `${who(m)} 님의 가입을 거절했습니다.` },
  remove: { call: removeMember, label: "강퇴", doing: "강퇴 중…",
    confirm: (m) => `${who(m)} 님을 강퇴할까요? 더 이상 로그인할 수 없습니다. 만든 페이지와 메모는 남습니다.`,
    done: (m) => `${who(m)} 님을 강퇴했습니다.` },
};
const who = (m: Member) => `${m.name}(${m.employeeNo})`;

async function load() {
  loading.value = true; err.value = "";
  try {
    members.value = await fetchMembers();
    cv.pendingMembers = pending.value.length;
    if (!pending.value.length && tab.value === "pending") tab.value = "all";
  } catch (e) { err.value = message(e); } finally { loading.value = false; }
}

async function act(m: Member, action: Action) {
  if (busy.value !== null) return;
  const a = ACTIONS[action];
  const question = a.confirm?.(m);
  if (question && !confirm(question)) return;
  busy.value = { id: m.id, action }; err.value = ""; done.value = "";
  try {
    const updated = await a.call(m.id);
    members.value = members.value.map((x) => (x.id === updated.id ? updated : x));
    done.value = a.done(updated);
  } catch (e) { err.value = message(e); } finally { busy.value = null; }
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
      <thead><tr><th>사번</th><th>이름</th><th>부서</th><th>직무</th><th>역할</th><th>상태</th><th>가입</th><th><span class="sr">처리</span></th></tr></thead>
      <tbody>
        <tr v-for="m in shown" :key="m.id" :data-status="m.status">
          <td>{{ m.employeeNo }}</td><td><b>{{ m.name }}</b></td><td>{{ m.dept ?? "—" }}</td><td>{{ m.job ?? "—" }}</td>
          <td>{{ ROLE[m.role] }}</td>
          <td><span class="badge" :data-status="m.status">{{ STATUS[m.status] }}</span>
            <span v-if="isReapplied(m)" class="reapplied" :title="reappliedHint(m)">재신청</span></td>
          <td>{{ formatJoined(m.createdAt) }}
            <small v-if="isReapplied(m)" class="re-at">재신청 {{ formatJoined(m.reappliedAt!) }}</small></td>
          <td><div class="acts">
            <template v-for="action in actionsOf(m)" :key="action">
              <button :class="action === 'approve' ? 'primary' : 'danger'" :disabled="busy !== null"
                :aria-label="`${m.name} ${ACTIONS[action].label}`" @click="act(m, action)">
                {{ busy?.id === m.id && busy.action === action ? ACTIONS[action].doing : ACTIONS[action].label }}</button>
            </template>
          </div></td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
