// 한글 등 조합형 입력(IME) 보호(#981). Safari(WebKit)는 조합 중인 글자를 선택 범위처럼 다루고,
// 조합을 끝내는 Enter · Tab의 keydown을 isComposing: false, keyCode 229로 보낸다. Chrome은 isComposing: true로 보낸다.

/** 조합 중이거나 조합을 끝내는 키인지. 이런 키로는 실행 · 저장 · 채우기를 하지 않는다 */
export function isImeKey(e: Pick<KeyboardEvent, "isComposing" | "keyCode">): boolean {
  return e.isComposing || e.keyCode === 229;
}

/**
 * 입력창 값이 바뀌었을 때 커서 · 높이를 다시 맞출지. 조합 중이면 건드리지 않고(조합이 끝날 때 한 번 맞춘다),
 * 사용자가 방금 친 값이면 이미 그 자리에 커서가 있으므로 건너뛴다. 추천 문장 · Tab 힌트처럼 바깥에서 바뀐 값만 맞춘다.
 */
export function changedFromOutside(value: string, typed: string | null, composing: boolean): boolean {
  return !composing && value !== typed;
}
