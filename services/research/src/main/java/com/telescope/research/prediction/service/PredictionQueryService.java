package com.telescope.research.prediction.service;

import com.telescope.research.analysis.dto.QuestionResult;
import com.telescope.research.analysis.service.QuestionResults;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.service.JobService;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRef;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * 분석의 질문 생성 결과 조회(#219). 가장 최근에 성공한 실행의 질문·가정·빠진 입력을 보인다(#219 댓글 7).
 * 질문을 다시 만드는 중이거나 실패해도 이전에 성공한 결과가 보인다. 진행 중·실패한 실행은 싣지 않는다.
 * 작업 상태는 저장된 값을 쓰고 ai를 부르지 않는다.
 */
@Service
@RequiredArgsConstructor
public class PredictionQueryService implements QuestionResults {

    private final PredictionRunRepository runRepository;
    private final JobService jobService;

    @Override
    public QuestionResult of(Long analysisId) {
        return latestSucceeded(analysisId).map(run -> {
            JsonNode result = PredictionJson.read(run.getResult());
            List<String> missing = texts(result.path("meta").path("signals").path("missingInputs"));
            // 빠진 입력이 없으면 null(화면은 배열이 오면 "반영되지 않았습니다" 줄을 그린다, #219 댓글 8)
            return new QuestionResult(object(result.path("report")), objects(result.path("questions")),
                    objects(result.path("assumptions")), missing.isEmpty() ? null : missing);
        }).orElse(QuestionResult.NONE);
    }

    /**
     * 분석의 가장 최근에 성공한 질문 생성 실행(결과 포함). 화면에 보이는 질문과 평가(#289)가 평가하는 질문이 같게 한 곳에서 고른다.
     * 없으면 비어 있다. 권한 확인은 부르는 쪽이 한다.
     */
    public Optional<PredictionRun> latestSucceeded(Long analysisId) {
        List<PredictionRunRef> runs = runRepository.findRefsByAnalysisRunId(analysisId);
        if (runs.isEmpty()) {
            return Optional.empty();
        }
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(PredictionRunRef::jobId).toList());
        for (PredictionRunRef ref : runs) {
            JobResponse job = jobs.get(ref.jobId());
            if (job == null || job.status() != JobStatus.SUCCEEDED) {
                continue;
            }
            // 작업 상태를 읽은 뒤 실행을 읽는다. 결과 저장과 완료는 한 트랜잭션이라 SUCCEEDED면 결과도 보인다
            PredictionRun run = runRepository.findById(ref.id()).orElse(null);
            if (run != null && run.getResult() != null) {
                return Optional.of(run);
            }
        }
        return Optional.empty();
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

    /** 객체면 자바 값으로, 아니면 {@code null}(리포트가 없는 이전 결과, #332). */
    @SuppressWarnings("unchecked")
    private static Map<String, Object> object(JsonNode node) {
        return node.isObject() && PredictionJson.plain(node) instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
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
