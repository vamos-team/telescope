package com.telescope.research.prediction.service;

import com.telescope.research.analysis.service.EvaluationResults;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.service.JobService;
import com.telescope.research.prediction.entity.EvaluationRun;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.EvaluationRunRepository;
import com.telescope.research.prediction.repository.PredictionRunRef;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 분석의 예측 평가 결과 조회(#289). 지금 보이는 질문(가장 최근에 성공한 질문 생성 실행)을 평가한 실행 중 가장 최근에 성공한
 * 실행의 결과를 보인다. 질문을 다시 만들면 예전 질문의 평가는 보이지 않는다(analysis.md A33). 다시 평가하는 중이거나 실패해도 이전에 성공한 결과가
 * 보인다(질문 생성 A22와 같다). 진행 중·실패한 실행은 작업 폴링으로 본다. 작업 상태는 저장된 값을 쓰고 ai를 부르지 않는다.
 */
@Service
@RequiredArgsConstructor
public class EvaluationQueryService implements EvaluationResults {

    private final EvaluationRunRepository runRepository;
    private final PredictionQueryService predictionQuery;
    private final JobService jobService;

    @Override
    public Map<String, Object> of(Long analysisId) {
        Long predictionRunId = predictionQuery.latestSucceeded(analysisId).map(PredictionRun::getId).orElse(null);
        if (predictionRunId == null) {
            return null;
        }
        List<PredictionRunRef> runs = runRepository.findRefsByPredictionRunId(predictionRunId);
        if (runs.isEmpty()) {
            return null;
        }
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(PredictionRunRef::jobId).toList());
        for (PredictionRunRef ref : runs) {
            JobResponse job = jobs.get(ref.jobId());
            if (job == null || job.status() != JobStatus.SUCCEEDED) {
                continue;
            }
            // 작업 상태를 읽은 뒤 실행을 읽는다. 결과 저장과 완료는 한 트랜잭션이라 SUCCEEDED면 결과도 보인다
            EvaluationRun run = runRepository.findById(ref.id()).orElse(null);
            Map<String, Object> result = run == null ? null : PredictionJson.object(PredictionJson.read(run.getResult()));
            if (result == null) {
                continue;
            }
            Map<String, Object> out = new LinkedHashMap<>(result);
            out.put("evaluatedAt", job.finishedAt());
            return out;
        }
        return null;
    }
}
