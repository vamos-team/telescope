package com.telescope.canvas.canvas.dto;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonIgnore;

import java.util.Map;
import java.util.UUID;

/**
 * 보고 있는 영역에 함께 싣는 돋보기 상태(#966, canvas.md 17장 V5). 따라가는 사람이 상대가 돋보기로 비추는 카드를 같이 본다.
 * 돋보기를 끄면 화면이 이 칸을 비워(null) 보낸다. 저장하지 않고 중계만 한다.
 *
 * @param cardId 돋보기로 비추는 카드(서버 캔버스 카드 ID, UUID). 카드가 있는지·이 캔버스의 카드인지·볼 수 있는지는 받는 화면이 확인한다
 */
public record ViewportLens(String cardId) {

    /**
     * JSON의 {@code lens} 칸을 읽는다. 객체가 아니거나 {@code cardId}가 글자가 아니면 빈 카드 ID로 만들어 {@link #isValid()}에서
     * 걸러지게 한다. 모양이 틀린 돋보기 때문에 영역 메시지 전체의 변환이 실패하지 않게 한다(영역은 그대로 중계, #966).
     */
    @JsonCreator(mode = JsonCreator.Mode.DELEGATING)
    static ViewportLens from(Object raw) {
        if (raw instanceof Map<?, ?> map && map.get("cardId") instanceof String cardId) {
            return new ViewportLens(cardId);
        }
        return new ViewportLens(null);
    }

    /**
     * 카드 ID가 표준 UUID 모양(8-4-4-4-12, 36자)인지. 아니면 컨트롤러가 이 칸만 버린다. 응답 JSON에는 싣지 않는다.
     * {@code UUID.fromString}은 그룹 길이가 틀린 값도 받으므로, 다시 글자로 바꾼 값과 같은지까지 본다(대소문자는 무시).
     */
    @JsonIgnore
    public boolean isValid() {
        if (cardId == null || cardId.length() != 36) {
            return false;
        }
        try {
            return UUID.fromString(cardId).toString().equalsIgnoreCase(cardId);
        } catch (IllegalArgumentException e) {
            return false;
        }
    }
}
