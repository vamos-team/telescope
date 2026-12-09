package com.telescope.canvas.canvas.service;

import com.telescope.common.web.RequestSource;

import java.util.Map;

/**
 * 카드를 만든 경로(#571, canvas.md D31). 카드 {@code props}(JSON)에 두고, 응답에서는 다른 카드 필드와 같은 높이로 나간다.
 *
 * <ul>
 *   <li>{@code createdSource}: 카드를 만든 묶음을 보낸 곳({@link RequestSource}, {@code web}·{@code stela})</li>
 *   <li>{@code cardPlanRunId}: 화면이 카드 구성 배치안으로 놓은 카드면 그 실행 번호, 아니면 {@code null}</li>
 * </ul>
 * 둘 다 표시용이다. 이 기능 전에 만든 카드에는 값이 없으므로 읽을 때 {@code web}·{@code null}로 채운다.
 */
final class CardOrigin {

    static final String CREATED_SOURCE = "createdSource";
    static final String CARD_PLAN_RUN_ID = "cardPlanRunId";

    private CardOrigin() {
    }

    /** 응답용 카드 필드에 만든 경로가 없으면(예전 카드) 기본값을 채운다. */
    static void fillDefaults(Map<String, Object> view) {
        view.putIfAbsent(CREATED_SOURCE, RequestSource.WEB);
        view.putIfAbsent(CARD_PLAN_RUN_ID, null);
    }
}
