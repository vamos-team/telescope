package com.telescope.research.analysis.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.dto.AnalysisResponse;
import com.telescope.research.analysis.dto.AnalysisStartRequest;
import com.telescope.research.analysis.dto.AnalysisStartResponse;
import com.telescope.research.analysis.dto.AnalysisSummaryResponse;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.entity.AnalysisRunDocument;
import com.telescope.research.analysis.repository.AnalysisRunDocumentRepository;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.util.StringUtils;
import tools.jackson.databind.JsonNode;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;

/**
 * 분석(검토) 시작과 결과 조회. 설계와 결정 이유는 {@code docs/backend/analysis.md}, 호출 계약은 {@code ai-contract.md} 2.14.
 *
 * <p>시작 순서({@code job.md} 3.3 "다른 도메인이 작업을 시작하는 순서"를 따른다):
 * <ol>
 *   <li>캔버스 편집 권한 확인(소유자·편집만, A4)과 캔버스 상태 읽기</li>
 *   <li>기준 시점(C2), 허용 문서(C5), 활성 재무 데이터 판(C4)을 서버가 정한다</li>
 *   <li>한 트랜잭션: {@code Job}(QUEUED) + {@link AnalysisRun} + {@link AnalysisRunDocument}</li>
 *   <li>ai 분석 시작(트랜잭션 밖). 성공하면 {@code markStarted}, 실패하면 {@code markFailed}(자동 재시도 없음)</li>
 * </ol>
 * 결과는 작업이 끝날 때 {@link AnalysisResultHandler}가 근거를 확인해 저장한다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AnalysisService {

    /** ai 시작이 예상하지 못한 오류로 실패했을 때 작업에 남기는 사유. 사용자에게 보인다. */
    static final String START_FAILED_MESSAGE = "ai 서비스에 작업을 시작하지 못했습니다.";

    private final AnalysisRunRepository runRepository;
    private final AnalysisRunDocumentRepository runDocumentRepository;
    private final CanvasClient canvasClient;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final PythonAiClient aiClient;
    private final JobService jobService;
    private final TransactionTemplate tx;

    /**
     * 캔버스의 지금 상태로 분석을 시작한다. ai 시작이 실패해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     * 응답은 그대로 {@code 202}이고 화면은 작업 폴링으로 실패를 본다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 보기 권한이면 {@code K002},
     *                           캔버스 분기 형식이 다르면 {@code C999}
     */
    public AnalysisStartResponse start(Long userId, AnalysisStartRequest request) {
        Long canvasId = request.canvasId();
        canvasClient.requireEdit(canvasId, userId);
        CanvasSnapshotResponse snapshot = canvasClient.snapshot(canvasId, userId);
        LocalDate asOfDate = AsOfDate.fromQuarter(snapshot.quarter()).orElseThrow(() -> {
            log.error("캔버스 분기 형식이 달라 기준 시점을 정하지 못했다: canvasId={}, quarter={}", canvasId, snapshot.quarter());
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR, "캔버스 분기를 읽지 못해 분석을 시작할 수 없습니다.");
        });
        List<AnalysisDocument> documents = documentService.analysisDocuments(canvasId, asOfDate);
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath()))
                .orElse(null);
        String userInput = StringUtils.hasText(request.userInput()) ? request.userInput().strip() : null;
        List<Map<String, Object>> cards = Objects.requireNonNullElse(snapshot.cards(), List.of());
        List<Map<String, Object>> links = Objects.requireNonNullElse(snapshot.links(), List.of());

        Saved saved = Objects.requireNonNull(tx.execute(status -> {
            Long jobId = jobService.create(JobType.ANALYSIS).getId();
            AnalysisRun run = runRepository.save(AnalysisRun.start(canvasId, snapshot.lastSeq(),
                    AnalysisJson.write(snapshotJson(snapshot.quarter(), cards, links)),
                    AnalysisJson.write(Objects.requireNonNullElse(snapshot.warnings(), List.of())),
                    asOfDate, dataVersion == null ? null : dataVersion.id(), jobId, userId, userInput));
            runDocumentRepository.saveAll(documents.stream()
                    .map(d -> AnalysisRunDocument.of(run.getId(), d.documentVersionId(), AnalysisRunDocument.Role.EVIDENCE))
                    .toList());
            return new Saved(jobId, run.getId());
        }));

        startAnalysis(saved, new AnalysisRequest(saved.analysisId().toString(), asOfDate, userInput, dataVersion,
                documents.stream().map(AnalysisService::allowed).toList(),
                new AnalysisRequest.CanvasSnapshot(canvasId, snapshot.lastSeq(), snapshot.quarter(), cards, links)));
        return new AnalysisStartResponse(saved.jobId(), saved.analysisId());
    }

    /**
     * 캔버스의 분석을 최근 것부터 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다(A6). 작업 상태는 저장된 값이고 ai를 부르지 않는다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public List<AnalysisSummaryResponse> list(Long userId, Long canvasId) {
        canvasClient.requireView(canvasId, userId);
        List<AnalysisRun> runs = runRepository.findByCanvasIdOrderByIdDesc(canvasId);
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(AnalysisRun::getJobId).toList());
        return runs.stream().map(run -> new AnalysisSummaryResponse(run.getId(), run.getJobId(),
                statusOf(jobs.get(run.getJobId())), run.getAsOfDate(), run.getUserInput(), run.getRequestedBy(),
                run.getCanvasLastSeq(), run.getCreatedAt())).toList();
    }

    /**
     * 분석 하나를 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다(A6).
     *
     * @throws BusinessException 분석이나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public AnalysisResponse get(Long userId, Long analysisId) {
        AnalysisRun run = runRepository.findById(analysisId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "분석을 찾을 수 없습니다: " + analysisId));
        canvasClient.requireView(run.getCanvasId(), userId);
        JobResponse job = jobService.peek(List.of(run.getJobId())).get(run.getJobId());
        JsonNode result = AnalysisJson.read(run.getResult());
        JsonNode meta = result.path("meta");

        List<String> warnings = new ArrayList<>();
        AnalysisJson.read(run.getCanvasWarnings()).forEach(w -> addText(warnings, w));
        meta.path("warnings").forEach(w -> addText(warnings, w));
        List<Map<String, Object>> skippedCards = new ArrayList<>();
        meta.path("skippedCards").forEach(card -> {
            if (card.isObject() && AnalysisJson.plain(card) instanceof Map<?, ?> m) {
                @SuppressWarnings("unchecked")
                Map<String, Object> typed = (Map<String, Object>) m;
                skippedCards.add(typed);
            }
        });
        return new AnalysisResponse(run.getId(), run.getCanvasId(), run.getJobId(), statusOf(job),
                job == null ? null : job.errorMessage(), run.getAsOfDate(), run.getUserInput(), run.getRequestedBy(),
                run.getCanvasLastSeq(), run.getCreatedAt(), List.copyOf(new LinkedHashSet<>(warnings)), skippedCards,
                run.getDroppedCiteCount(), AnalysisJson.plain(result.get("review")));
    }

    /** 작업이 없을 수는 없지만(같은 트랜잭션에서 만든다) 없으면 상태를 비운다. */
    private static JobStatus statusOf(JobResponse job) {
        return job == null ? null : job.status();
    }

    private static void addText(List<String> out, JsonNode node) {
        if (node.isString() && !node.asString().isBlank()) {
            out.add(node.asString());
        }
    }

    /** ai에 분석을 요청하고 결과에 따라 작업을 시작 또는 실패로 기록한다. */
    private void startAnalysis(Saved saved, AnalysisRequest request) {
        try {
            String externalJobId = aiClient.startAnalysis(request).jobId();
            jobService.markStarted(saved.jobId(), externalJobId);
        } catch (AiCallFailedException e) {
            jobService.markFailed(saved.jobId(), e.getMessage());
        } catch (RuntimeException e) {
            log.warn("분석 시작 실패: jobId={}, reason={}", saved.jobId(), e.getClass().getSimpleName());
            jobService.markFailed(saved.jobId(), START_FAILED_MESSAGE);
        }
    }

    /** 실행에 저장할 캔버스 상태. 근거 확인(C10)은 이 카드로 한다. */
    private static Map<String, Object> snapshotJson(String quarter, List<Map<String, Object>> cards,
                                                    List<Map<String, Object>> links) {
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("quarter", quarter);
        json.put("cards", cards);
        json.put("links", links);
        return json;
    }

    private static AllowedDocument allowed(AnalysisDocument d) {
        return new AllowedDocument(d.documentId().toString(), d.documentVersionId().toString(),
                AllowedDocument.Role.EVIDENCE, d.company(), d.publishedDate());
    }

    private record Saved(Long jobId, Long analysisId) {
    }
}
