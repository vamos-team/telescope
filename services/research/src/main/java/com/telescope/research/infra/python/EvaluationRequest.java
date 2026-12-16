package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.Map;

/**
 * ai 서비스에 예측 평가를 요청하는 계약(ai-contract 2.14 {@code EVALUATION}, docs/ai/agent-evaluation.md 6장).
 * 평가할 질문 생성 결과와 그때 넘긴 주장을 실어 보내 agent가 따로 찾지 않게 한다. 허용 문서는 보내지 않는다
 * (평가는 공용 문서 조각을 쓰지 않는다. 리포트는 agent가 읽고, 실적은 판에서 읽는다).
 *
 * @param evaluationRunId    평가 실행 번호. 멱등 키(C8)
 * @param predictionRunId    평가할 질문 생성 실행 번호
 * @param asOfDate           평가 기준 시점. job-shell이 {@code JobContext}로 고정한다
 * @param predictionAsOfDate 질문 생성의 기준 시점
 * @param window             평가 분기와 리포트 기간. {@code from > predictionAsOfDate}, {@code from ≤ asOfDate ≤ to}
 * @param dataVersion        시작할 때의 활성 재무 데이터 판. 없으면 {@code null}(가정 대조가 빈다)
 * @param prediction         저장된 질문 생성 결과 그대로({@code questions[]}·{@code assumptions[]}에 {@code q1}·{@code a1} ID)
 * @param review             질문 생성에 넘긴 것과 같은 고른 검토 결과({@code claims[]})
 */
public record EvaluationRequest(
        @NotBlank String evaluationRunId,
        @NotBlank String predictionRunId,
        @NotNull LocalDate asOfDate,
        @NotNull LocalDate predictionAsOfDate,
        @NotNull @Valid Window window,
        @Valid DataVersionRef dataVersion,
        @NotNull Map<String, Object> prediction,
        @NotNull Map<String, Object> review,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<EvaluationRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public EvaluationRequest(String evaluationRunId, String predictionRunId, LocalDate asOfDate, LocalDate predictionAsOfDate, Window window, DataVersionRef dataVersion, Map<String, Object> prediction, Map<String, Object> review) {
        this(evaluationRunId, predictionRunId, asOfDate, predictionAsOfDate, window, dataVersion, prediction, review, null);
    }

    @Override
    public EvaluationRequest withLlm(LlmRef llm) {
        return new EvaluationRequest(evaluationRunId, predictionRunId, asOfDate, predictionAsOfDate, window, dataVersion, prediction, review, llm);
    }


    /**
     * @param quarter 평가 분기 {@code YYYYQn}
     * @param from    리포트 기간 시작
     * @param to      리포트 기간 끝
     */
    public record Window(@NotBlank String quarter, @NotNull LocalDate from, @NotNull LocalDate to) {
    }
}
