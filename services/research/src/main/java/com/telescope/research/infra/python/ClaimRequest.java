package com.telescope.research.infra.python;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.List;

/**
 * ai 서비스에 주장 만들기 실행을 요청하는 계약(#498, ai-contract 2.16, docs/ai/agent-claim.md 7.2).
 *
 * <p>기준 시점·허용 문서·판은 research가 정하고 job-shell이 {@code JobContext}로 고정한다. 사용자 입력({@code userPrompt})은
 * 주장의 방향일 뿐 범위를 바꾸지 못한다.
 *
 * @param claimRunId       주장 실행 번호. 멱등 키
 * @param asOfDate         기준 시점. 캔버스 분기의 마지막 날
 * @param userPrompt       세우고 싶은 주장의 방향과 쓸 문서(앞뒤 공백을 지운 값)
 * @param selectedCardIds  사용자가 고른 카드. 모두 {@code canvas.cards}에 있다
 * @param dataVersion      활성 재무 데이터 판. 없으면 {@code null}
 * @param allowedDocuments 근거로 허용된 문서(분석과 같은 규칙). 0개 허용
 * @param canvas           실행할 때의 캔버스 상태(전체)
 */
public record ClaimRequest(
        @NotBlank String claimRunId,
        @NotNull LocalDate asOfDate,
        @NotBlank String userPrompt,
        @NotEmpty List<@NotBlank String> selectedCardIds,
        @Valid DataVersionRef dataVersion,
        @NotNull List<@Valid @NotNull AllowedDocument> allowedDocuments,
        @NotNull @Valid AnalysisRequest.CanvasSnapshot canvas
) {
}
