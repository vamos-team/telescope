package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.PositiveOrZero;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * ai 서비스에 분석(근거 점검) 실행을 요청하는 계약(ai-contract 2.14 {@code ANALYSIS}).
 *
 * <p>{@code asOfDate}, {@code allowedDocuments}는 루트 AGENTS.md의 "허용 문서 범위와 기준 시점은 서버가 강제한다"
 * 원칙에 따라 research가 정해 넘긴다. job-shell이 {@code JobContext}로 고정해 파이프라인이 바꾸지 못한다.
 *
 * @param analysisRunId    분석 실행 번호. 멱등 키(C8)
 * @param asOfDate         기준 시점. 캔버스 분기의 마지막 날(C2)
 * @param userInput        이번 실행에만 쓰는 검토 기준. 없으면 {@code null}(C3)
 * @param dataVersion      활성 재무 데이터 판. 없으면 {@code null}(C4)
 * @param allowedDocuments 근거로 허용된 문서. 0개 허용(C5)
 * @param canvas           분석할 캔버스 상태
 */
public record AnalysisRequest(
        @NotBlank String analysisRunId,
        @NotNull LocalDate asOfDate,
        String userInput,
        @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @NotNull @Valid CanvasSnapshot canvas,
        @JsonInclude(JsonInclude.Include.NON_NULL) List<AgentCompany> companies,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<AnalysisRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public AnalysisRequest(String analysisRunId, LocalDate asOfDate, String userInput, DataVersionRef dataVersion, List< AllowedDocument> allowedDocuments, CanvasSnapshot canvas, List<AgentCompany> companies) {
        this(analysisRunId, asOfDate, userInput, dataVersion, allowedDocuments, canvas, companies, null);
    }

    @Override
    public AnalysisRequest withLlm(LlmRef llm) {
        return new AnalysisRequest(analysisRunId, asOfDate, userInput, dataVersion, allowedDocuments, canvas, companies, llm);
    }

    /** 회사 목록 없이 만든다(#917 이전 모양). agent는 회사 목록이 없으면 지금 표로 동작한다. */
    public AnalysisRequest(String analysisRunId, LocalDate asOfDate, String userInput, DataVersionRef dataVersion, List<AllowedDocument> allowedDocuments, CanvasSnapshot canvas) {
        this(analysisRunId, asOfDate, userInput, dataVersion, allowedDocuments, canvas, null);
    }


    /**
     * 분석할 때의 캔버스 상태. 캔버스 열기 응답의 카드·연결을 그대로 싣는다.
     *
     * @param canvasId 캔버스 식별자
     * @param lastSeq  이 상태의 마지막 편집 순번. 어느 상태를 분석했는지 남긴다
     * @param quarter  캔버스 분기(예: "2026년 1분기")
     * @param cards    카드 목록(모양은 canvas 서비스가 정함)
     * @param links    연결 목록(모양은 canvas 서비스가 정함)
     */
    public record CanvasSnapshot(
            @NotNull @Positive Long canvasId,
            @NotNull @PositiveOrZero Long lastSeq,
            @NotBlank String quarter,
            @NotNull List<Map<String, Object>> cards,
            @NotNull List<Map<String, Object>> links
    ) {
    }
}
