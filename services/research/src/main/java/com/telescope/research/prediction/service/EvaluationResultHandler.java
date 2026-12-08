package com.telescope.research.prediction.service;

import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import com.telescope.research.prediction.entity.EvaluationRun;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.EvaluationRunRepository;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/**
 * 예측 평가 작업이 끝나면 결과의 근거를 확인해 그 실행의 결과로 저장한다(#289). 확인 규칙은 {@link EvaluationCheck}.
 * 뺀 수는 {@code dropped_cite_count}에, {@code meta}는 그대로 결과 JSONB에 둔다.
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. DB 저장만 하고, 실패하면 예외를 던져 다시 시도하게 한다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class EvaluationResultHandler implements JobResultHandler {

    private final EvaluationRunRepository runRepository;
    private final PredictionRunRepository predictionRunRepository;

    /** 예측 평가 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.EVALUATION;
    }

    /**
     * 작업에 연결된 평가 실행을 찾아 근거를 확인한 결과를 저장한다.
     *
     * @throws IllegalStateException 실행·질문 생성 실행이 없거나, 결과가 객체가 아니거나, 이미 결과가 있을 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        EvaluationRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 평가 실행이 없습니다: jobId=" + jobId));
        PredictionRun prediction = predictionRunRepository.findById(run.getPredictionRunId())
                .orElseThrow(() -> new IllegalStateException("평가한 질문 생성 실행이 없습니다: predictionRunId="
                        + run.getPredictionRunId()));
        JsonNode tree = PredictionJson.tree(result == null ? Map.of() : result);
        if (!(tree instanceof ObjectNode root)) {
            throw new IllegalStateException("평가 결과가 객체가 아닙니다: jobId=" + jobId);
        }
        JsonNode predicted = PredictionJson.read(prediction.getResult());
        int dropped = EvaluationCheck.check(root, run.window(), ids(predicted.path("questions")),
                ids(predicted.path("assumptions")), strings(PredictionJson.read(prediction.getSelectedClaimIds())));
        run.complete(PredictionJson.write(root), dropped);
        if (dropped > 0) {
            log.info("평가 결과에서 기간·기준 시점 밖 근거를 뺐다: evaluationRunId={}, dropped={}", run.getId(), dropped);
        }
    }

    /** 목록 원소의 {@code id}(질문 {@code q1}…, 가정 {@code a1}…). */
    private static Set<String> ids(JsonNode list) {
        Set<String> ids = new HashSet<>();
        list.forEach(item -> {
            if (item.path("id").isString()) {
                ids.add(item.path("id").asString());
            }
        });
        return ids;
    }

    private static Set<String> strings(JsonNode list) {
        Set<String> out = new HashSet<>();
        list.forEach(n -> {
            if (n.isString()) {
                out.add(n.asString());
            }
        });
        return out;
    }
}
