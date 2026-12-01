package com.telescope.canvas.canvas.dto;

import java.util.List;
import java.util.Map;

/**
 * 분석용 캔버스 상태(내부 API). 카드·연결은 캔버스 열기 응답과 같은 모양이고, 사람은 이름·부서 없이 ID만 담는다.
 *
 * @param quarter  캔버스 분기 (예: "2026년 1분기"). 기준 시점은 research가 계산한다
 * @param lastSeq  이 상태에 반영된 마지막 이벤트 번호. 카드·연결과 같은 시점에 읽는다
 * @param warnings 일부를 복원하지 못한 이유. 분석을 진행할지는 호출한 쪽이 정한다
 */
public record CanvasSnapshotResponse(
        Long canvasId,
        String quarter,
        long lastSeq,
        List<Map<String, Object>> cards,
        List<CanvasSnapshotLinkResponse> links,
        List<String> warnings
) {
}
