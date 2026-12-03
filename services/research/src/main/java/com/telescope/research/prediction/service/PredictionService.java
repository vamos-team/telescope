package com.telescope.research.prediction.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.dto.AnalysisSource;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import com.telescope.research.prediction.dto.PredictionStartResponse;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRef;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import java.util.List;
import java.util.Map;
import java.util.Objects;

/**
 * 질문 생성 시작과 결과 조회(#219). 설계와 결정 이유는 {@code docs/backend/analysis.md} A9~A11·A19~, 호출 계약은
 * {@code ai-contract.md} 2.14 {@code PREDICTION}.
 *
 * <p>시작 순서({@link JobService}의 분석·질문 생성 시작 순서, #64):
 * <ol>
 *   <li>바탕 분석 확인 → 그 캔버스의 편집 권한(소유자·편집, A4) → 검토가 끝났는지</li>
 *   <li>근거가 충분한 주장만 고른다(A10). 없으면 {@code 409 P001}로 거절하고 전체 결과로 되돌리지 않는다</li>
 *   <li>같은 분석에 끝나지 않은 질문 생성이 있으면 그 작업을 그대로 돌려준다(A26)</li>
 *   <li>한 트랜잭션: {@code Job}(QUEUED) + {@link PredictionRun} + 보낼 시작 요청 저장. 기준 시점·허용 문서·재무 데이터 판은
 *       바탕 분석과 같다</li>
 *   <li>커밋한 뒤 {@code JobService.send}로 ai에 보낸다</li>
 * </ol>
 */
@Service
@RequiredArgsConstructor
public class PredictionService {

    private final PredictionRunRepository runRepository;
    private final AnalysisService analysisService;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final CanvasClient canvasClient;
    private final JobService jobService;
    private final TransactionTemplate tx;

    /**
     * 분석 결과로 질문 생성을 시작한다. ai가 거절해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     *
     * @throws BusinessException 분석·캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 보기 권한이면 {@code K002},
     *                           검토가 끝나지 않았으면 {@code P002}, 근거가 충분한 주장이 없으면 {@code P001}
     */
    public PredictionStartResponse start(Long userId, Long analysisId) {
        AnalysisSource analysis = analysisService.source(analysisId);
        canvasClient.requireEdit(analysis.canvasId(), userId);
        if (analysis.status() != JobStatus.SUCCEEDED || analysis.review() == null) {
            throw new BusinessException(ErrorCode.PREDICTION_ANALYSIS_NOT_DONE);
        }
        List<Map<String, Object>> claims = ClaimSelection.supportedClaims(analysis.review());
        if (claims.isEmpty()) {
            throw new BusinessException(ErrorCode.PREDICTION_NO_SUPPORTED_CLAIM);
        }
        // 같은 분석에 아직 끝나지 않은 질문 생성이 있으면 새로 만들지 않고 그 작업을 돌려준다(A26).
        // 화면이 폴링 시간을 넘겨 "다시 시도"로 같은 요청을 보내도 ai를 두 번 부르지 않고 같은 작업을 이어 본다.
        // 여기서는 잠금 없이 빠르게 보고, 저장 트랜잭션에서 잠금을 잡고 다시 본다
        PredictionStartResponse inProgress = unfinished(analysis.id());
        if (inProgress != null) {
            return inProgress;
        }
        List<String> claimIds = claims.stream().map(c -> String.valueOf(c.get("id"))).toList();
        List<AllowedDocument> documents = documentService.analysisDocumentsOf(analysis.documentVersionIds()).stream()
                .map(PredictionService::allowed).toList();
        DataVersionRef dataVersion = dataSyncService.version(analysis.dataVersionId())
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElse(null);

        Started started = Objects.requireNonNull(tx.execute(status -> {
            // 같은 분석의 시작을 한 줄로 세우고 다시 확인한다. 위의 확인과 이 사이에 다른 요청이 만들었을 수 있다(A26)
            runRepository.lockStart(analysis.id());
            PredictionStartResponse other = unfinished(analysis.id());
            if (other != null) {
                return new Started(other, false);
            }
            Long jobId = jobService.create(JobType.PREDICTION).getId();
            PredictionRun run = runRepository.save(PredictionRun.start(analysis.id(), analysis.asOfDate(), jobId, userId,
                    PredictionJson.write(claimIds)));
            jobService.queueStartRequest(jobId, new PredictionRequest(run.getId().toString(), analysis.id().toString(),
                    analysis.asOfDate(), dataVersion, documents, Map.of("claims", claims)));
            return new Started(new PredictionStartResponse(jobId, run.getId()), true);
        }));
        if (started.created()) {
            jobService.send(started.response().jobId());
        }
        return started.response();
    }

    /** 분석의 질문 생성 중 끝나지 않은(QUEUED·RUNNING) 가장 최근 실행. 없으면 {@code null}. */
    private PredictionStartResponse unfinished(Long analysisId) {
        List<PredictionRunRef> runs = runRepository.findRefsByAnalysisRunId(analysisId);
        if (runs.isEmpty()) {
            return null;
        }
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(PredictionRunRef::jobId).toList());
        return runs.stream()
                .filter(r -> jobs.get(r.jobId()) != null && !isFinished(jobs.get(r.jobId()).status()))
                .findFirst()
                .map(r -> new PredictionStartResponse(r.jobId(), r.id()))
                .orElse(null);
    }

    private static boolean isFinished(JobStatus status) {
        return status == JobStatus.SUCCEEDED || status == JobStatus.FAILED;
    }

    /** 시작 결과. {@code created}가 아니면 이미 진행 중인 실행을 돌려준 것이라 다시 보내지 않는다. */
    private record Started(PredictionStartResponse response, boolean created) {
    }

    private static AllowedDocument allowed(AnalysisDocument d) {
        return new AllowedDocument(d.documentId().toString(), d.documentVersionId().toString(),
                AllowedDocument.Role.EVIDENCE, d.company(), d.publishedDate(), d.docVersion());
    }
}
