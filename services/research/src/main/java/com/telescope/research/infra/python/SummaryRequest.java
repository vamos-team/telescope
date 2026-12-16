package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.List;

/**
 * ai 서비스에 정리 실행을 요청하는 계약(#630, ai-contract 2.18, docs/ai/agent-summary.md 7.2).
 *
 * <p>기준 시점·허용 문서·판은 research가 정하고 job-shell이 {@code JobContext}로 고정한다. 지시({@code instruction})는 범위를 바꾸지 못한다.
 *
 * @param summaryRunId     정리 실행 번호. 멱등 키
 * @param asOfDate         기준 시점. 캔버스 분기의 마지막 날
 * @param instruction      정리 방식 지시. 정리 Agent 재설계(#660, #663) 뒤로는 보내지 않는다({@code null})
 * @param selectedCardIds  근거로 고른 카드 ID. 모두 {@code canvas.cards}에 있다
 * @param dataVersion      활성 재무 데이터 판. 없으면 {@code null}
 * @param allowedDocuments 근거로 허용된 문서(분석과 같은 규칙). 0개 허용
 * @param canvas           실행할 때의 캔버스 상태. 비교·차트 카드의 원본 표와 고른 카드 사이의 연결을 agent가 찾는다
 */
public record SummaryRequest(
        @NotBlank String summaryRunId,
        @NotNull LocalDate asOfDate,
        String instruction,
        @NotEmpty List<@NotBlank String> selectedCardIds,
        @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @NotNull @Valid AnalysisRequest.CanvasSnapshot canvas,
        @JsonInclude(JsonInclude.Include.NON_NULL) List<AgentCompany> companies,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<SummaryRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public SummaryRequest(String summaryRunId, LocalDate asOfDate, String instruction, List< String> selectedCardIds, DataVersionRef dataVersion, List< AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas, List<AgentCompany> companies) {
        this(summaryRunId, asOfDate, instruction, selectedCardIds, dataVersion, allowedDocuments, canvas, companies, null);
    }

    @Override
    public SummaryRequest withLlm(LlmRef llm) {
        return new SummaryRequest(summaryRunId, asOfDate, instruction, selectedCardIds, dataVersion, allowedDocuments, canvas, companies, llm);
    }

    /** 회사 목록 없이 만든다(#917 이전 모양). agent는 회사 목록이 없으면 지금 표로 동작한다. */
    public SummaryRequest(String summaryRunId, LocalDate asOfDate, String instruction, List<String> selectedCardIds, DataVersionRef dataVersion, List<AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas) {
        this(summaryRunId, asOfDate, instruction, selectedCardIds, dataVersion, allowedDocuments, canvas, null);
    }

}
