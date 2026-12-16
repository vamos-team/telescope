package com.telescope.research.aisetting.dto;

/**
 * 연결 확인 결과(#986).
 *
 * @param ok      호출에 성공했는지
 * @param message 실패 사유(공급자 오류 종류·메시지. 키는 가린 값). 성공이면 {@code null}
 */
public record AiSettingTestResponse(boolean ok, String message) {
}
