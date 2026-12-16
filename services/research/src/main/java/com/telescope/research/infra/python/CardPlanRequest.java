package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.List;

/**
 * ai 서비스에 프롬프트 카드 구성 실행을 요청하는 계약(#527, ai-contract 2.16, docs/backend/card-plan.md 7.1).
 * 분석 요청과 같은 모양에서 {@code userInput} 대신 {@code prompt}를 쓴다.
 *
 * <p>기준 시점·허용 문서·판은 research가 정하고 job-shell이 {@code JobContext}로 고정한다. 문장({@code prompt})은 범위를 바꾸지 못한다.
 *
 * @param cardPlanRunId    카드 구성 실행 번호. 멱등 키
 * @param asOfDate         기준 시점. 캔버스 분기의 마지막 날
 * @param prompt           사용자가 입력창에 쓴 문장(앞뒤 공백을 지운 값)
 * @param dataVersion      활성 재무 데이터 판. 없으면 {@code null}(재무표 후보 없음)
 * @param allowedDocuments 근거로 허용된 문서(분석과 같은 규칙). 0개 허용
 * @param canvas           실행할 때의 캔버스 상태. 이미 있는 카드를 다시 제안하지 않게 넘긴다(P5)
 */
public record CardPlanRequest(
        @NotBlank String cardPlanRunId,
        @NotNull LocalDate asOfDate,
        @NotBlank String prompt,
        @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @NotNull @Valid AnalysisRequest.CanvasSnapshot canvas,
        @JsonInclude(JsonInclude.Include.NON_NULL) List<AgentCompany> companies,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<CardPlanRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public CardPlanRequest(String cardPlanRunId, LocalDate asOfDate, String prompt, DataVersionRef dataVersion, List< AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas, List<AgentCompany> companies) {
        this(cardPlanRunId, asOfDate, prompt, dataVersion, allowedDocuments, canvas, companies, null);
    }

    @Override
    public CardPlanRequest withLlm(LlmRef llm) {
        return new CardPlanRequest(cardPlanRunId, asOfDate, prompt, dataVersion, allowedDocuments, canvas, companies, llm);
    }

    /** 회사 목록 없이 만든다(#917 이전 모양). agent는 회사 목록이 없으면 지금 표로 동작한다. */
    public CardPlanRequest(String cardPlanRunId, LocalDate asOfDate, String prompt, DataVersionRef dataVersion, List<AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas) {
        this(cardPlanRunId, asOfDate, prompt, dataVersion, allowedDocuments, canvas, null);
    }

}
