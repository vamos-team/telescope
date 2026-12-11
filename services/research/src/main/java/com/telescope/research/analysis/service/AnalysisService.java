package com.telescope.research.analysis.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.dto.AnalysisChartScope;
import com.telescope.research.analysis.dto.AnalysisResponse;
import com.telescope.research.analysis.dto.AnalysisSource;
import com.telescope.research.analysis.dto.AnalysisStartRequest;
import com.telescope.research.analysis.dto.AnalysisStartResponse;
import com.telescope.research.analysis.dto.AnalysisSummaryResponse;
import com.telescope.research.analysis.dto.QuestionResult;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.entity.AnalysisRunDocument;
import com.telescope.research.analysis.repository.AnalysisRunDocumentRepository;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.analysis.repository.AnalysisRunSummary;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AgentCompany;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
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
import java.util.Set;
import java.util.stream.Collectors;

/**
 * 분석(검토) 시작과 결과 조회. 설계와 결정 이유는 {@code docs/backend/analysis.md}, 호출 계약은 {@code ai-contract.md} 2.14.
 *
 * <p>시작 순서({@link JobService}의 분석·질문 생성 시작 순서, #64):
 * <ol>
 *   <li>캔버스 편집 권한 확인(소유자·편집만, A4)과 캔버스 상태 읽기</li>
 *   <li>기준 시점(C2), 활성 재무 데이터 판(C4), 허용 문서(C5, 업로드 문서와 그 판의 공용 문서)를 서버가 정한다</li>
 *   <li>한 트랜잭션: {@code Job}(QUEUED) + {@link AnalysisRun} + {@link AnalysisRunDocument} + 보낼 시작 요청 저장</li>
 *   <li>커밋한 뒤 {@code JobService.send}로 ai에 보낸다. ai가 거절하면 작업이 실패로 끝나고, 응답을 못 받으면
 *       QUEUED로 남아 다음 작업 조회 때 같은 요청을 다시 보낸다(같은 {@code analysisRunId}라 두 번 돌지 않는다, C8)</li>
 * </ol>
 * 결과는 작업이 끝날 때 {@link AnalysisResultHandler}가 근거를 확인해 저장한다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AnalysisService {
    /** 에이전트 요청에 싣는 회사 목록(#917). */
    private final CompanyCatalog companies;

    private final AnalysisRunRepository runRepository;
    private final AnalysisRunDocumentRepository runDocumentRepository;
    private final CanvasClient canvasClient;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final JobService jobService;
    private final TransactionTemplate tx;
    private final QuestionResults questionResults;
    private final EvaluationResults evaluationResults;

    /**
     * 캔버스의 지금 상태로 분석을 시작한다. ai가 거절해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     * 응답은 그대로 {@code 202}이고 화면은 작업 폴링으로 결과·실패를 본다.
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
        // 공용 문서는 보낼 판의 문서 목록에서 고른다. 판을 먼저 읽어 둘이 같은 배치가 되게 한다(#288)
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElse(null);
        List<AnalysisDocument> documents = documentService.analysisDocuments(canvasId, asOfDate,
                dataVersion == null ? null : dataVersion.id());
        String userInput = StringUtils.hasText(request.userInput()) ? request.userInput().strip() : null;
        // 애널리스트 의견 카드(#657)는 AI가 쓴 글이라 검토 입력이 아니다. 이 카드와 닿은 연결도 뺀다(analyst-view.md V8)
        List<Map<String, Object>> cards = withoutAnalystViews(Objects.requireNonNullElse(snapshot.cards(), List.of()));
        List<Map<String, Object>> links = linksAmong(Objects.requireNonNullElse(snapshot.links(), List.of()), cards);

        AnalysisStartResponse started = Objects.requireNonNull(tx.execute(status -> {
            Long jobId = jobService.create(JobType.ANALYSIS).getId();
            AnalysisRun run = runRepository.save(AnalysisRun.start(canvasId, snapshot.lastSeq(),
                    AnalysisJson.write(snapshotJson(snapshot.quarter(), cards, links)),
                    AnalysisJson.write(Objects.requireNonNullElse(snapshot.warnings(), List.of())),
                    asOfDate, dataVersion == null ? null : dataVersion.id(), jobId, userId, userInput));
            runDocumentRepository.saveAll(documents.stream()
                    .map(d -> AnalysisRunDocument.of(run.getId(), d.documentVersionId(), AnalysisRunDocument.Role.EVIDENCE))
                    .toList());
            jobService.queueStartRequest(jobId, new AnalysisRequest(run.getId().toString(), asOfDate, userInput,
                    dataVersion, documents.stream().map(AnalysisService::allowed).toList(),
                    new AnalysisRequest.CanvasSnapshot(canvasId, snapshot.lastSeq(), snapshot.quarter(), cards, links),
                    AgentCompany.of(companies)));
            return new AnalysisStartResponse(jobId, run.getId());
        }));
        jobService.send(started.jobId());
        return started;
    }

    /**
     * 캔버스의 분석을 최근 것부터 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다(A6). 작업 상태는 저장된 값이고 ai를 부르지 않는다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public List<AnalysisSummaryResponse> list(Long userId, Long canvasId) {
        canvasClient.requireView(canvasId, userId);
        List<AnalysisRunSummary> runs = runRepository.findSummariesByCanvasId(canvasId);
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(AnalysisRunSummary::jobId).toList());
        return runs.stream().map(run -> new AnalysisSummaryResponse(run.id(), run.jobId(),
                statusOf(jobs.get(run.jobId())), run.asOfDate(), run.userInput(), run.requestedBy(),
                run.canvasLastSeq(), run.createdAt())).toList();
    }

    /**
     * 분석 하나를 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다(A6).
     *
     * @throws BusinessException 분석이나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public AnalysisResponse get(Long userId, Long analysisId) {
        AnalysisRun found = runRepository.findById(analysisId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "분석을 찾을 수 없습니다: " + analysisId));
        // 권한 확인은 외부 호출이라 트랜잭션 밖에서 한다
        canvasClient.requireView(found.getCanvasId(), userId);
        JobResponse job = jobService.peek(List.of(found.getJobId())).get(found.getJobId());
        // 작업 상태를 읽은 뒤 실행을 다시 읽는다. 결과 저장과 완료는 한 트랜잭션으로 커밋되므로(JobService),
        // 상태가 SUCCEEDED면 결과도 보인다. 처음 읽은 실행을 쓰면 그 사이 완료된 경우 SUCCEEDED인데 결과가 빈다
        AnalysisRun run = runRepository.findById(analysisId).orElse(found);
        QuestionResult questions = questionResults.of(run.getId());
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
                run.getDroppedCiteCount(), AnalysisJson.plain(result.get("review")),
                questions.report(), questions.questions(), questions.assumptions(), questions.missingInputs(),
                evaluationResults.of(run.getId()));
    }

    /**
     * 분석 당시 차트(#482)를 그릴 판과 기준 시점을 돌려준다. 검토 근거를 열 때 쓴다. 그 캔버스를 볼 수 있는 사람 모두가 본다(A6).
     *
     * @throws BusinessException 분석이나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public AnalysisChartScope chartScope(Long userId, Long analysisId) {
        AnalysisRun run = runRepository.findById(analysisId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "분석을 찾을 수 없습니다: " + analysisId));
        // 권한 확인은 외부 호출이라 트랜잭션 밖에서 한다
        canvasClient.requireView(run.getCanvasId(), userId);
        return new AnalysisChartScope(run.getDataVersionId(), run.getAsOfDate());
    }

    /**
     * 질문 생성이 바탕으로 쓸 분석 실행을 돌려준다(#219). 권한 확인은 부르는 쪽이 {@code canvasId}로 한다.
     * 작업 상태를 읽은 뒤 실행을 읽어, 상태가 {@code SUCCEEDED}면 결과도 보이게 한다.
     *
     * @throws BusinessException 분석이 없으면 {@code C002}
     */
    @SuppressWarnings("unchecked")
    public AnalysisSource source(Long analysisId) {
        AnalysisRun found = runRepository.findById(analysisId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "분석을 찾을 수 없습니다: " + analysisId));
        JobResponse job = jobService.peek(List.of(found.getJobId())).get(found.getJobId());
        AnalysisRun run = runRepository.findById(analysisId).orElse(found);
        Object review = AnalysisJson.plain(AnalysisJson.read(run.getResult()).get("review"));
        return new AnalysisSource(run.getId(), run.getCanvasId(), statusOf(job), run.getAsOfDate(),
                run.getDataVersionId(),
                runDocumentRepository.findByAnalysisRunId(run.getId()).stream()
                        .map(AnalysisRunDocument::getDocumentVersionId).toList(),
                review instanceof Map<?, ?> m ? (Map<String, Object>) m : null);
    }

    /**
     * 분석 실행의 캔버스. 질문 생성 작업의 상태 조회 권한(#151, #219 {@code PredictionJobAccessPolicy})을 바탕 분석의
     * 캔버스로 확인하는 데 쓴다.
     *
     * @throws BusinessException 분석이 없으면 {@code C002}
     */
    @Transactional(readOnly = true)
    public Long canvasIdOf(Long analysisId) {
        return runRepository.findById(analysisId).map(AnalysisRun::getCanvasId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "분석을 찾을 수 없습니다: " + analysisId));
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

    /** 애널리스트 의견 카드({@code analyst_view}, #657)를 뺀 카드 목록. */
    static List<Map<String, Object>> withoutAnalystViews(List<Map<String, Object>> cards) {
        return cards.stream().filter(c -> !"analyst_view".equals(c.get("kind"))).toList();
    }

    /** 양 끝이 모두 남은 카드인 연결만. 빠진 카드에 닿은 연결은 검토에 넘기지 않는다. */
    static List<Map<String, Object>> linksAmong(List<Map<String, Object>> links, List<Map<String, Object>> cards) {
        Set<Object> ids = cards.stream().map(c -> c.get("id")).collect(Collectors.toSet());
        return links.stream().filter(l -> ids.contains(l.get("source")) && ids.contains(l.get("target"))).toList();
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
                AllowedDocument.Role.EVIDENCE, d.company(), d.publishedDate(), d.docVersion());
    }
}
