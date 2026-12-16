package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.time.LocalDate;
import java.util.List;

/**
 * ai 서비스에 보고서 한 편(묶음 하나)을 요청하는 계약(#830, ai-contract 2.21).
 *
 * <p>기준 시점·허용 문서·판은 research가 정하고 job-shell이 {@code JobContext}로 고정한다. 판이 없어도 보낸다(참고 의견만
 * 못 받는다). 묶음 카드는 모두 {@code canvas.cards}에 있고 메모가 한 장 이상 있다.
 *
 * @param reportRunId      묶음 실행 번호. 멱등 키
 * @param asOfDate         기준 시점. 캔버스 분기의 마지막 날
 * @param dataVersion      활성 재무 데이터 판. 없으면 null
 * @param allowedDocuments 근거로 허용된 문서(분석과 같은 규칙). 0개 허용
 * @param canvas           생성할 때의 캔버스 상태
 * @param bundleCardIds    묶음 카드 ID(스냅샷 차례). 많아야 200장
 * @param bundleName       묶음 이름(첫 메모 첫 줄 40자 + …)
 */
public record ReportRequest(
        @NotBlank String reportRunId,
        @NotNull LocalDate asOfDate,
        @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @NotNull @Valid AnalysisRequest.CanvasSnapshot canvas,
        @NotEmpty @Size(max = 200) List<@NotBlank String> bundleCardIds,
        @NotBlank @Size(max = 41) String bundleName,
        @JsonInclude(JsonInclude.Include.NON_NULL) List<AgentCompany> companies,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<ReportRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public ReportRequest(String reportRunId, LocalDate asOfDate, DataVersionRef dataVersion, List< AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas, List< String> bundleCardIds, String bundleName, List<AgentCompany> companies) {
        this(reportRunId, asOfDate, dataVersion, allowedDocuments, canvas, bundleCardIds, bundleName, companies, null);
    }

    @Override
    public ReportRequest withLlm(LlmRef llm) {
        return new ReportRequest(reportRunId, asOfDate, dataVersion, allowedDocuments, canvas, bundleCardIds, bundleName, companies, llm);
    }

    /** 회사 목록 없이 만든다(#917 이전 모양). agent는 회사 목록이 없으면 지금 표로 동작한다. */
    public ReportRequest(String reportRunId, LocalDate asOfDate, DataVersionRef dataVersion, List<AllowedDocument> allowedDocuments, AnalysisRequest.CanvasSnapshot canvas, List<String> bundleCardIds, String bundleName) {
        this(reportRunId, asOfDate, dataVersion, allowedDocuments, canvas, bundleCardIds, bundleName, null);
    }

}
