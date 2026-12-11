package com.telescope.canvas.canvas.dto;

/**
 * 다른 사람에게 보내는 보고 있는 영역(`/topic/canvases/{id}/viewports`, #636). 캔버스 좌표의 사각형이고 저장하지 않는다.
 * 보낸 사람에게도 가므로 화면은 `user.id`가 자기면 무시한다(커서와 같다).
 * {@code lens}는 보낸 사람의 돋보기 상태다(#966). 돋보기를 껐거나 예전 화면·예전 파드가 보냈으면 null이다.
 */
public record ViewportMessage(UserRef user, double x, double y, double width, double height, ViewportLens lens) {

    /** 돋보기 없이 만든다. */
    public ViewportMessage(UserRef user, double x, double y, double width, double height) {
        this(user, x, y, width, height, null);
    }
}
