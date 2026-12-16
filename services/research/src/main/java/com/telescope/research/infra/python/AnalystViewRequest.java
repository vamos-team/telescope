package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.List;

/**
 * ai 서비스에 애널리스트 의견 실행을 요청하는 계약(#657, ai-contract 2.19).
 *
 * <p>기준 시점·허용 문서·판은 research가 정하고 job-shell이 {@code JobContext}로 고정한다. 대상 회사·고른 카드·캔버스는
 * payload에만 있다. 예측모델 입력(재무 격자)이 판에서 나오므로 판은 반드시 있다.
 *
 * @param analystViewRunId 애널리스트 의견 실행 번호. 멱등 키
 * @param asOfDate         기준 시점. 캔버스 분기의 마지막 날
 * @param company          대상 회사({@code SKT}·{@code KT}·{@code LGU+})
 * @param selectedCardIds  고른 카드 ID. 모두 {@code canvas.cards}에 있다
 * @param dataVersion      활성 재무 데이터 판
 * @param allowedDocuments 근거로 허용된 문서(분석과 같은 규칙). 0개 허용
 * @param canvas           실행할 때의 캔버스 상태
 */
public record AnalystViewRequest(
        @NotBlank String analystViewRunId,
        @NotNull LocalDate asOfDate,
        @NotBlank String company,
        @NotEmpty List<@NotBlank String> selectedCardIds,
        @NotNull @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @NotNull @Valid AnalysisRequest.CanvasSnapshot canvas,
        @JsonInclude(JsonInclude.Include.NON_NULL) List<AgentCompany> companies,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<AnalystViewRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public AnalystViewRequest(String analystViewRunId, LocalDate asOfDate, String company, List< String> selectedCardIds, DataVersionRef dataVersion, List< AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas, List<AgentCompany> companies) {
        this(analystViewRunId, asOfDate, company, selectedCardIds, dataVersion, allowedDocuments, canvas, companies, null);
    }

    @Override
    public AnalystViewRequest withLlm(LlmRef llm) {
        return new AnalystViewRequest(analystViewRunId, asOfDate, company, selectedCardIds, dataVersion, allowedDocuments, canvas, companies, llm);
    }

    /** 회사 목록 없이 만든다(#917 이전 모양). agent는 회사 목록이 없으면 지금 표로 동작한다. */
    public AnalystViewRequest(String analystViewRunId, LocalDate asOfDate, String company, List<String> selectedCardIds, DataVersionRef dataVersion, List<AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas) {
        this(analystViewRunId, asOfDate, company, selectedCardIds, dataVersion, allowedDocuments, canvas, null);
    }

}
