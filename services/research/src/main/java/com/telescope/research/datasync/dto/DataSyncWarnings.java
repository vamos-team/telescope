package com.telescope.research.datasync.dto;

import java.util.List;
import java.util.Set;

/**
 * 재무 판은 성공했지만 공용 문서 적재에 확인이 필요한 부분. 예외 원문·원본 경로는 담지 않는다.
 *
 * @param failedSteps        실패한 단계. 공용 문서(documents·dart_documents·repair·prelim_documents)와 판의 뉴스·시세(news·market, #506)
 * @param rawOnly            원본 글만 넣은 문서 수
 * @param parsePending       다시 시도를 기다리는 수
 * @param notReadyDocuments  준비되지 않아(저장 확인 실패 등) 판에 넣지 않은 공용 문서(#288). 이 값이 생기기 전의 이력은
 *                           비어 있어 빈 목록으로 읽는다
 * @param versionKept        공시·IR 적재가 모두 실패해 새 판으로 바꾸지 않고 지금 판을 유지했는지(#339). 이전 이력은 {@code false}
 */
public record DataSyncWarnings(List<String> failedSteps, int rawOnly, int parsePending,
                               List<NotReadyDocument> notReadyDocuments, Boolean versionKept) {

    private static final Set<String> STEPS = Set.of("documents", "dart_documents", "repair", "prelim_documents",
            "news", "market");

    public DataSyncWarnings {
        failedSteps = List.copyOf(failedSteps);
        notReadyDocuments = notReadyDocuments == null ? List.of() : List.copyOf(notReadyDocuments);
        versionKept = Boolean.TRUE.equals(versionKept);
        if (!STEPS.containsAll(failedSteps) || rawOnly < 0 || parsePending < 0) {
            throw new IllegalArgumentException("문서 적재 경고 형식이 올바르지 않습니다.");
        }
    }

    /**
     * 판에 넣지 않은 공용 문서 하나. 사유는 적재기가 정한 짧은 코드(예: {@code stored_count_mismatch},
     * {@code load_failed:ValueError})만 싣고, 모양이 다르면 {@code unknown}으로 바꾼다(예외 원문·경로를 싣지 않는다).
     *
     * @param documentKey 문서 키. 없을 수 있다
     * @param docVersion  내용 버전. 적재 전에 실패하면 없다
     * @param docType     문서 종류
     * @param reason      사유 코드
     */
    public record NotReadyDocument(String documentKey, String docVersion, String docType, String reason) {
    }
}
