package com.telescope.research.infra.canvas;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.List;
import java.util.Map;

/**
 * canvas 서비스가 돌려준 분석용 캔버스 상태({@code GET /internal/v1/canvases/{id}/snapshot}).
 * 카드·연결은 모양을 canvas 서비스가 정하므로 해석하지 않고 그대로 담는다. 사람은 사용자 ID다.
 *
 * @param quarter  캔버스 분기 (예: "2026년 1분기")
 * @param lastSeq  카드·연결과 같은 시점의 마지막 편집 번호
 * @param warnings 일부를 복원하지 못한 이유. 분석을 진행할지는 호출한 쪽이 정한다
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record CanvasSnapshotResponse(
        Long canvasId,
        String quarter,
        long lastSeq,
        List<Map<String, Object>> cards,
        List<Map<String, Object>> links,
        List<String> warnings
) {
}
