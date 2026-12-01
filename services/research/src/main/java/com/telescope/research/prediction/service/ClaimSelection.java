package com.telescope.research.prediction.service;

import java.util.List;
import java.util.Map;

/**
 * 검토 결과에서 질문 생성에 넘길 주장을 고른다(analysis.md A10). 근거 확인은 분석 결과를 저장할 때 이미 거쳤으므로,
 * 여기서는 "ID가 있고, 판정이 충분이고, 남은 근거가 1개 이상"만 본다. 정리 글({@code note})·전체 평가({@code overall})는 넘기지 않는다.
 * 인사이트 사실은 ai 확인 전까지 넘기지 않는다(#219 댓글 3, A20).
 */
final class ClaimSelection {

    static final String SUFFICIENT = "충분";

    private ClaimSelection() {
    }

    /** 근거가 충분한 주장. 없으면 빈 목록(부르는 쪽이 거절한다). */
    static List<Map<String, Object>> supportedClaims(Map<String, Object> review) {
        if (review == null || !(review.get("claims") instanceof List<?> claims)) {
            return List.of();
        }
        return claims.stream()
                .filter(c -> c instanceof Map<?, ?>)
                .map(ClaimSelection::asMap)
                .filter(c -> c.get("id") instanceof String id && !id.isBlank())  // 넘긴 주장을 기록·가리킬 수 있어야 한다
                .filter(c -> SUFFICIENT.equals(c.get("verdict")))
                .filter(c -> c.get("evidence") instanceof List<?> evidence && !evidence.isEmpty())
                .toList();
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asMap(Object o) {
        return (Map<String, Object>) o;
    }
}
