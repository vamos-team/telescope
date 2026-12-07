package com.telescope.research.datasync.dto;

import java.util.List;
import java.util.Set;

/**
 * 재무 판은 성공했지만 공용 문서 적재에 확인이 필요한 부분. 예외 원문·원본 경로는 담지 않는다.
 *
 * @param failedSteps        실패한 단계. 공용 문서(documents·dart_documents·repair·prelim_documents), 판의 뉴스·시세(news·market, #506)
 *                           와 수시공시·선(disclosures·links, #512)
 * @param rawOnly            원본 글만 넣은 문서 수
 * @param parsePending       다시 시도를 기다리는 수
 * @param notReadyDocuments  준비되지 않아(저장 확인 실패 등) 판에 넣지 않은 공용 문서(#288). 이 값이 생기기 전의 이력은
 *                           비어 있어 빈 목록으로 읽는다
 * @param versionKept        새 판으로 바꾸지 않고 지금 판을 유지했는지. 이전 이력은 {@code false}
 * @param keptReason         판을 유지한 이유. {@code documents_failed}: 공시·IR 적재가 모두 실패(#339, S20),
 *                           {@code unchanged}: 단계별 입력이 모두 지난 판과 같음(#487, S22). 유지하지 않았으면 {@code null}.
 *                           이 값이 생기기 전 이력의 판 유지는 이유가 하나뿐이라 {@code documents_failed}로 읽는다
 */
public record DataSyncWarnings(List<String> failedSteps, int rawOnly, int parsePending,
                               List<NotReadyDocument> notReadyDocuments, Boolean versionKept, String keptReason) {

    /** 판을 유지한 이유: 공시·IR 적재가 모두 실패(S20). */
    public static final String KEPT_DOCUMENTS_FAILED = "documents_failed";
    /** 판을 유지한 이유: 단계별 입력이 모두 지난 판과 같음(S22). */
    public static final String KEPT_UNCHANGED = "unchanged";

    private static final Set<String> STEPS = Set.of("documents", "dart_documents", "repair", "prelim_documents",
            "news", "market", "disclosures", "links");
    private static final Set<String> KEPT_REASONS = Set.of(KEPT_DOCUMENTS_FAILED, KEPT_UNCHANGED);

    public DataSyncWarnings {
        failedSteps = List.copyOf(failedSteps);
        notReadyDocuments = notReadyDocuments == null ? List.of() : List.copyOf(notReadyDocuments);
        versionKept = Boolean.TRUE.equals(versionKept);
        if (!versionKept) {
            keptReason = null;
        } else if (keptReason == null) {
            keptReason = KEPT_DOCUMENTS_FAILED;
        }
        if (!STEPS.containsAll(failedSteps) || rawOnly < 0 || parsePending < 0
                || (keptReason != null && !KEPT_REASONS.contains(keptReason))) {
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
