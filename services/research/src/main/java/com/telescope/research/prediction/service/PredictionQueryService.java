package com.telescope.research.prediction.service;

import com.telescope.research.analysis.dto.QuestionResult;
import com.telescope.research.analysis.dto.QuestionRunView;
import com.telescope.research.analysis.service.QuestionResults;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.service.JobService;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 분석의 질문 생성 결과 조회(#219). 가장 최근 실행으로 진행 상태를, 가장 최근에 성공한 실행으로 질문·가정을 보인다.
 * 질문을 다시 만드는 중에도 이전 질문이 보인다. 작업 상태는 저장된 값을 쓰고 ai를 부르지 않는다.
 */
@Service
@RequiredArgsConstructor
public class PredictionQueryService implements QuestionResults {

    private final PredictionRunRepository runRepository;
    private final JobService jobService;

    @Override
    public QuestionResult of(Long analysisId) {
        List<PredictionRun> runs = runRepository.findByAnalysisRunIdOrderByIdDesc(analysisId);
        if (runs.isEmpty()) {
            return QuestionResult.NONE;
        }
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(PredictionRun::getJobId).toList());
        // 작업 상태를 읽은 뒤 실행을 다시 읽는다. 결과 저장과 완료는 한 트랜잭션이라 SUCCEEDED면 결과도 보인다
        Map<Long, PredictionRun> fresh = new HashMap<>();
        runRepository.findAllById(runs.stream().map(PredictionRun::getId).toList()).forEach(r -> fresh.put(r.getId(), r));

        PredictionRun latest = fresh.getOrDefault(runs.getFirst().getId(), runs.getFirst());
        PredictionRun succeeded = runs.stream()
                .map(r -> fresh.getOrDefault(r.getId(), r))
                .filter(r -> statusOf(jobs.get(r.getJobId())) == JobStatus.SUCCEEDED && r.getResult() != null)
                .findFirst().orElse(null);
        JsonNode latestResult = PredictionJson.read(latest.getResult());
        JobResponse latestJob = jobs.get(latest.getJobId());
        QuestionRunView view = new QuestionRunView(latest.getId(), latest.getJobId(), statusOf(latestJob),
                latestJob == null ? null : latestJob.errorMessage(), latest.getDroppedCiteCount(),
                texts(latestResult.path("meta").path("warnings")));
        if (succeeded == null) {
            return new QuestionResult(view, null, null);
        }
        JsonNode result = PredictionJson.read(succeeded.getResult());
        return new QuestionResult(view, objects(result.path("questions")), objects(result.path("assumptions")));
    }

    private static JobStatus statusOf(JobResponse job) {
        return job == null ? null : job.status();
    }

    private static List<String> texts(JsonNode array) {
        List<String> out = new ArrayList<>();
        array.forEach(n -> {
            if (n.isString() && !n.asString().isBlank()) {
                out.add(n.asString());
            }
        });
        return out;
    }

    /** 목록의 객체만 자바 값으로. 목록이 아니면 빈 목록(성공한 실행이므로 "만든 적 없음"과 구분한다). */
    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> objects(JsonNode array) {
        List<Map<String, Object>> out = new ArrayList<>();
        array.forEach(n -> {
            if (n.isObject() && PredictionJson.plain(n) instanceof Map<?, ?> m) {
                out.add((Map<String, Object>) m);
            }
        });
        return out;
    }
}
