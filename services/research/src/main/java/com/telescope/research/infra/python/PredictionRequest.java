package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * ai 서비스에 예상 질문 생성을 요청하는 계약(ai-contract 2.14 {@code PREDICTION}).
 * 검토 결과를 실어 보내 agent가 따로 찾지 않게 한다.
 *
 * @param predictionRunId  예측 실행 번호. 멱등 키(C8)
 * @param analysisRunId    근거가 되는 분석 실행 번호
 * @param asOfDate         기준 시점. 분석과 같다
 * @param dataVersion      활성 재무 데이터 판. 없으면 {@code null}
 * @param allowedDocuments 분석과 같은 허용 문서 스냅샷
 * @param review           분석 결과의 {@code review} 그대로
 */
public record PredictionRequest(
        @NotBlank String predictionRunId,
        @NotBlank String analysisRunId,
        @NotNull LocalDate asOfDate,
        @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @NotNull Map<String, Object> review,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<PredictionRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public PredictionRequest(String predictionRunId, String analysisRunId, LocalDate asOfDate, DataVersionRef dataVersion, List< AllowedDocument> allowedDocuments, Map<String, Object> review) {
        this(predictionRunId, analysisRunId, asOfDate, dataVersion, allowedDocuments, review, null);
    }

    @Override
    public PredictionRequest withLlm(LlmRef llm) {
        return new PredictionRequest(predictionRunId, analysisRunId, asOfDate, dataVersion, allowedDocuments, review, llm);
    }

}
