package com.telescope.canvas.canvas.dto;

import com.fasterxml.jackson.annotation.JsonIgnore;

import java.util.UUID;

/**
 * 보고 있는 영역에 함께 싣는 돋보기 상태(#966, canvas.md 17장 V5). 따라가는 사람이 상대가 돋보기로 비추는 카드를 같이 본다.
 * 돋보기를 끄면 화면이 이 칸을 비워(null) 보낸다. 저장하지 않고 중계만 한다.
 *
 * @param cardId 돋보기로 비추는 카드(서버 캔버스 카드 ID, UUID). 카드가 있는지·볼 수 있는지는 받는 화면이 확인한다
 */
public record ViewportLens(String cardId) {

    /** 카드 ID가 UUID 모양인지. 아니면 컨트롤러가 이 칸만 버린다. 응답 JSON에는 싣지 않는다. */
    @JsonIgnore
    public boolean isValid() {
        if (cardId == null || cardId.length() != 36) {
            return false;
        }
        try {
            UUID.fromString(cardId);
            return true;
        } catch (IllegalArgumentException e) {
            return false;
        }
    }
}
