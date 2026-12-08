package com.telescope.research.prediction.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.dto.AnalysisSource;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.infra.python.EvaluationRequest;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import com.telescope.research.prediction.dto.EvaluationStartResponse;
import com.telescope.research.prediction.entity.EvaluationRun;
import com.telescope.research.prediction.entity.EvaluationWindow;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.EvaluationRunRepository;
import com.telescope.research.prediction.repository.PredictionRunRef;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.LocalDate;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

/**
 * 예측 평가 시작(#289). 설계는 {@code docs/ai/agent-evaluation.md} 6~7장, 결정은 {@code docs/backend/analysis.md} A28~A34,
 * 호출 계약은 {@code ai-contract.md} 2.14 {@code EVALUATION}.
 *
 * <p>시작 순서(질문 생성과 같다):
 * <ol>
 *   <li>바탕 분석 확인 → 그 캔버스의 편집 권한(소유자·편집, A4)</li>
 *   <li>그 분석의 가장 최근 성공한 질문 생성 실행. 없으면 {@code 409 P003}</li>
 *   <li>평가 기간(질문 생성 기준 시점의 다음 분기가 끝난 다음 날부터 한 분기). 아직 시작되지 않았으면 {@code 409 P004}</li>
 *   <li>같은 분석에 끝나지 않은 평가가 있으면 그 작업을 그대로 돌려준다(A26과 같다)</li>
 *   <li>한 트랜잭션: {@code Job}(QUEUED) + {@link EvaluationRun} + 보낼 시작 요청 저장. 판은 지금의 활성 판이다</li>
 *   <li>커밋한 뒤 {@code JobService.send}로 ai에 보낸다</li>
 * </ol>
 */
@Service
@RequiredArgsConstructor
public class EvaluationService {

    private final EvaluationRunRepository runRepository;
    private final PredictionQueryService predictionQuery;
    private final AnalysisService analysisService;
    private final DataSyncService dataSyncService;
    private final CanvasClient canvasClient;
    private final JobService jobService;
    private final TransactionTemplate tx;
    private final Clock clock;

    /**
     * 분석의 가장 최근 질문 생성 결과로 평가를 시작한다. ai가 거절해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     *
     * @throws BusinessException 분석·캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 보기 권한이면 {@code K002},
     *                           성공한 질문 생성이 없거나 그 결과에 질문이 없으면 {@code P003}, 평가 기간이 시작되지 않았으면 {@code P004}
     */
    public EvaluationStartResponse start(Long userId, Long analysisId) {
        AnalysisSource analysis = analysisService.source(analysisId);
        canvasClient.requireEdit(analysis.canvasId(), userId);
        PredictionRun prediction = predictionQuery.latestSucceeded(analysis.id())
                .orElseThrow(() -> new BusinessException(ErrorCode.EVALUATION_NO_PREDICTION));
        Map<String, Object> predictionResult = Objects.requireNonNullElse(
                PredictionJson.object(PredictionJson.read(prediction.getResult())), Map.of());
        // 근거 확인에서 질문이 모두 빠져도 질문 생성은 성공이다. 평가할 질문이 없으면 agent에 보내지 않고 거절한다
        if (!(predictionResult.get("questions") instanceof List<?> questions) || questions.isEmpty()) {
            throw new BusinessException(ErrorCode.EVALUATION_NO_PREDICTION);
        }
        EvaluationWindow window = EvaluationWindow.of(prediction.getAsOfDate(), LocalDate.now(clock))
                .orElseThrow(() -> new BusinessException(ErrorCode.EVALUATION_NOT_READY));
        EvaluationStartResponse inProgress = unfinished(prediction.getId());
        if (inProgress != null) {
            return inProgress;
        }
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElse(null);
        Map<String, Object> review = Map.of("claims", passedClaims(analysis.review(), prediction.getSelectedClaimIds()));

        Started started = Objects.requireNonNull(tx.execute(status -> {
            // 같은 분석의 시작을 한 줄로 세우고 다시 확인한다. 위의 확인과 이 사이에 다른 요청이 만들었을 수 있다
            runRepository.lockStart(analysis.id());
            EvaluationStartResponse other = unfinished(prediction.getId());
            if (other != null) {
                return new Started(other, false);
            }
            Long jobId = jobService.create(JobType.EVALUATION).getId();
            EvaluationRun run = runRepository.save(EvaluationRun.start(analysis.id(), prediction.getId(), window,
                    dataVersion == null ? null : dataVersion.id(), jobId, userId));
            jobService.queueStartRequest(jobId, new EvaluationRequest(run.getId().toString(),
                    prediction.getId().toString(), window.asOfDate(), prediction.getAsOfDate(),
                    new EvaluationRequest.Window(window.quarter(), window.from(), window.to()),
                    dataVersion, predictionResult, review));
            return new Started(new EvaluationStartResponse(jobId, run.getId()), true);
        }));
        if (started.created()) {
            jobService.send(started.response().jobId());
        }
        return started.response();
    }

    /**
     * 질문 생성에 넘긴 주장(시작할 때 고정한 ID)을 바탕 분석의 검토 결과에서 다시 꺼낸다. 질문 생성이 고른 규칙(A10)을 한 번 더
     * 적용해, 지금 검토 결과에서 그 규칙을 벗어난 주장은 넘기지 않는다(검토 결과는 고치지 않으므로 보통 같다).
     */
    static List<Map<String, Object>> passedClaims(Map<String, Object> review, String selectedClaimIdsJson) {
        Set<String> ids = new HashSet<>();
        PredictionJson.read(selectedClaimIdsJson).forEach(n -> {
            if (n.isString()) {
                ids.add(n.asString());
            }
        });
        return ClaimSelection.supportedClaims(review).stream()
                .filter(c -> ids.contains((String) c.get("id")))
                .toList();
    }

    /**
     * 이 질문 생성 실행의 평가 중 끝나지 않은(QUEUED·RUNNING) 가장 최근 실행. 없으면 {@code null}. 질문을 다시 만든 뒤에는
     * 예전 질문의 진행 중 평가를 돌려주지 않고 새로 시작한다(analysis.md A34).
     */
    private EvaluationStartResponse unfinished(Long predictionRunId) {
        List<PredictionRunRef> runs = runRepository.findRefsByPredictionRunId(predictionRunId);
        if (runs.isEmpty()) {
            return null;
        }
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(PredictionRunRef::jobId).toList());
        return runs.stream()
                .filter(r -> jobs.get(r.jobId()) != null && !isFinished(jobs.get(r.jobId()).status()))
                .findFirst()
                .map(r -> new EvaluationStartResponse(r.jobId(), r.id()))
                .orElse(null);
    }

    private static boolean isFinished(JobStatus status) {
        return status == JobStatus.SUCCEEDED || status == JobStatus.FAILED;
    }

    /** 시작 결과. {@code created}가 아니면 이미 진행 중인 실행을 돌려준 것이라 다시 보내지 않는다. */
    private record Started(EvaluationStartResponse response, boolean created) {
    }
}
