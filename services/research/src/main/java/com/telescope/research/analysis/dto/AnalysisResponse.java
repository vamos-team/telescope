package com.telescope.research.analysis.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/**
 * 분석 하나. 작업이 끝나기 전에는 {@code review}·{@code droppedCiteCount}가 비어 있다.
 *
 * @param id               분석 실행 번호
 * @param canvasId         분석한 캔버스
 * @param jobId            진행 상태를 폴링할 작업 번호
 * @param status           작업 상태
 * @param errorMessage     실패 사유(사용자에게 보여도 되는 문장). 실패가 아니면 {@code null}
 * @param asOfDate         기준 시점
 * @param userInput        이번 실행의 검토 기준
 * @param requestedBy      만든 사람(사용자 ID)
 * @param canvasLastSeq    분석한 캔버스 상태의 마지막 편집 번호
 * @param createdAt        만든 시각
 * @param warnings         사용자에게 보일 경고. 캔버스를 일부 복원하지 못한 이유(A7)와 ai가 남긴 경고({@code meta.warnings})
 * @param skippedCards     ai가 펼치지 못한 카드({@code meta.skippedCards}, {@code cardId}·{@code reason})
 * @param droppedCiteCount research가 근거 확인(범위·기준 시점)으로 뺀 근거 수
 * @param review           검토 결과(ai-contract 2.14 {@code review}, 근거 확인을 거친 것)
 * @param report           같은 실행의 애널리스트 리포트 본문 {@code { title, summary, sections[] }}(#332, 근거 확인을 거친 것).
 *                         성공한 실행이 없거나 리포트가 없는 이전 결과면 {@code null}
 * @param questions        가장 최근에 성공한 질문 생성의 질문({@code q1}… ID 포함, #219). 성공한 적이 없으면 {@code null},
 *                         만들었는데 0개면 빈 목록. 화면은 {@code null}을 "질문 대기"로 본다. 진행 중·실패는 작업 폴링으로 본다
 * @param assumptions      같은 실행의 가정({@code a1}…). 규칙은 {@code questions}와 같다
 * @param missingInputs    같은 실행에서 질문을 만들 때 빠진 입력(예: {@code price}, {@code prev_report}). 성공한 실행이 없거나
 *                         빠진 입력이 없으면 {@code null}
 * @param evaluation       가장 최근에 성공한 예측 평가 결과(docs/ai/agent-evaluation.md 5장 모양, 근거 확인을 거친 것)에
 *                         {@code evaluatedAt}을 더한 것(#289). 평가한 적이 없거나 성공한 평가가 없으면 {@code null}
 */
public record AnalysisResponse(
        Long id,
        Long canvasId,
        Long jobId,
        JobStatus status,
        String errorMessage,
        LocalDate asOfDate,
        String userInput,
        Long requestedBy,
        Long canvasLastSeq,
        LocalDateTime createdAt,
        List<String> warnings,
        List<Map<String, Object>> skippedCards,
        Integer droppedCiteCount,
        Object review,
        Map<String, Object> report,
        List<Map<String, Object>> questions,
        List<Map<String, Object>> assumptions,
        List<String> missingInputs,
        Map<String, Object> evaluation
) {
}
