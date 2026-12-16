package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.List;

/**
 * ai 서비스에 둘러보기 연간 애널리스트 Agent 실행을 요청하는 계약(#669, ai-contract 2.20).
 *
 * <p>고른 카드·캔버스가 없다. 기준 시점(그해 12월 31일)·허용 문서·판은 research가 정하고 job-shell이 {@code JobContext}로
 * 고정한다. 허용 문서는 그 판의 그 회사 공용 문서 중 기준 시점 이전 발행이다.
 *
 * @param analystInsightRunId 연간 실행 번호. 멱등 키
 * @param asOfDate            기준 시점. 그해 12월 31일
 * @param company             대상 회사({@code SKT}·{@code KT}·{@code LGU+})
 * @param year                연도
 * @param dataVersion         실행할 때의 활성 재무 데이터 판
 * @param allowedDocuments    근거로 허용된 문서. 0개 허용
 */
public record AnalystInsightRequest(
        @NotBlank String analystInsightRunId,
        @NotNull LocalDate asOfDate,
        @NotBlank String company,
        int year,
        @NotNull @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @JsonInclude(JsonInclude.Include.NON_NULL) List<AgentCompany> companies,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<AnalystInsightRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public AnalystInsightRequest(String analystInsightRunId, LocalDate asOfDate, String company, int year, DataVersionRef dataVersion, List< AllowedDocument> allowedDocuments, List<AgentCompany> companies) {
        this(analystInsightRunId, asOfDate, company, year, dataVersion, allowedDocuments, companies, null);
    }

    @Override
    public AnalystInsightRequest withLlm(LlmRef llm) {
        return new AnalystInsightRequest(analystInsightRunId, asOfDate, company, year, dataVersion, allowedDocuments, companies, llm);
    }

    /** 회사 목록 없이 만든다(#917 이전 모양). agent는 회사 목록이 없으면 지금 표로 동작한다. */
    public AnalystInsightRequest(String analystInsightRunId, LocalDate asOfDate, String company, int year, DataVersionRef dataVersion, List<AllowedDocument> allowedDocuments) {
        this(analystInsightRunId, asOfDate, company, year, dataVersion, allowedDocuments, null);
    }

}
