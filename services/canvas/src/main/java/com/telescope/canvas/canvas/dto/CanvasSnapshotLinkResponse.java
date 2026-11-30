package com.telescope.canvas.canvas.dto;

import java.util.UUID;

/** 분석용 캔버스 상태의 연결 하나. 열기 응답의 연결과 같고, 선 메모 작성자는 ID만 담는다. */
public record CanvasSnapshotLinkResponse(
        UUID id,
        UUID source,
        UUID target,
        String memo,
        int memoVersion,
        Long memoBy
) {
}
