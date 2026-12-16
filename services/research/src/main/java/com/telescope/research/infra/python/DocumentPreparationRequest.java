package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;

/**
 * ai 서비스에 자료 준비를 요청하는 계약({@code docs/backend/ai-contract.md} 2.15).
 *
 * @param documentId 준비 대상 문서 식별자
 * @param documentVersionId 준비 대상 문서 버전 식별자
 * @param fileStorageKey {@link com.telescope.research.infra.storage.FileStorage#store}가 반환한 원본 파일 키
 * @param title 문서 제목(파일명에서 확장자를 뺀 것)
 * @param publishedDate 발행일. 준비 결과 파일에 남아 분석의 기준 시점 확인에 쓰인다(#431)
 */
public record DocumentPreparationRequest(
        @NotBlank String documentId,
        @NotBlank String documentVersionId,
        @NotBlank String fileStorageKey,
        @NotBlank String title,
        @NotNull LocalDate publishedDate,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<DocumentPreparationRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public DocumentPreparationRequest(String documentId, String documentVersionId, String fileStorageKey, String title, LocalDate publishedDate) {
        this(documentId, documentVersionId, fileStorageKey, title, publishedDate, null);
    }

    @Override
    public DocumentPreparationRequest withLlm(LlmRef llm) {
        return new DocumentPreparationRequest(documentId, documentVersionId, fileStorageKey, title, publishedDate, llm);
    }

}
