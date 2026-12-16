package com.telescope.research.infra.python;

/**
 * LLM 연결 확인 결과(#986).
 *
 * @param ok      호출에 성공했는지
 * @param message 실패 사유(공급자 오류 종류·메시지, 키는 ai가 가린 값). 성공이면 {@code null}
 */
public record LlmTestResult(boolean ok, String message) {
}
