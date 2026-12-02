package com.telescope.research.datasync.dto;

import java.util.List;
import java.util.Set;

/** 재무 판은 성공했지만 공용 문서 적재에 확인이 필요한 부분. 예외 원문·원본 경로는 담지 않는다. */
public record DataSyncWarnings(List<String> failedSteps, int rawOnly, int parsePending) {

    private static final Set<String> STEPS = Set.of("documents", "dart_documents", "repair", "prelim_documents");

    public DataSyncWarnings {
        failedSteps = List.copyOf(failedSteps);
        if (!STEPS.containsAll(failedSteps) || rawOnly < 0 || parsePending < 0) {
            throw new IllegalArgumentException("문서 적재 경고 형식이 올바르지 않습니다.");
        }
    }
}
