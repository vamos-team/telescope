package com.telescope.research.report.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AsOfDate;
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
import com.telescope.research.infra.python.ReportRequest;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import com.telescope.research.report.dto.ReportListItem;
import com.telescope.research.report.dto.ReportResponse;
import com.telescope.research.report.dto.ReportStartRequest;
import com.telescope.research.report.dto.ReportStartResponse;
import com.telescope.research.report.entity.Report;
import com.telescope.research.report.entity.ReportRun;
import com.telescope.research.report.repository.ReportRepository;
import com.telescope.research.report.repository.ReportRunRepository;
import com.telescope.research.summary.service.SummaryJson;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * 보고서 생성(#830, docs/ai/agent-report.md, api-spec.md 7.12).
 *
 * <p>애널리스트 Agent와 같은 순서다: 입력 확인 → 권한 → 캔버스 상태 → 묶음 다시 계산 → 기준 시점·판·허용 문서 → 진행 중 보고서
 * 확인 → 보고서·실행·작업 저장 → ai 시작. 묶음마다 실행·작업 하나를 만든다. 판이 없어도 시작한다(참고 의견만 못 받는다).
 * 결과는 {@link ReportResultHandler}가 다시 확인해 저장한다. research는 캔버스에 쓰지 않는다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class ReportService {
    /** 에이전트 요청에 싣는 회사 목록(#917). */
    private final CompanyCatalog companies;

    static final String BUNDLE_COUNT = "보고서를 만들 묶음을 1~" + ReportStartRequest.BUNDLES_MAX + "개 골라 주세요.";
    static final String BUNDLE_TWICE = "같은 묶음을 두 번 고를 수 없습니다.";
    static final String CANVAS_CHANGED = "캔버스가 바뀌었습니다. 새로 고친 뒤 다시 골라 주세요.";

    private final ReportRepository reportRepository;
    private final ReportRunRepository runRepository;
    private final CanvasClient canvasClient;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final JobService jobService;
    private final TransactionTemplate tx;

    /**
     * 고른 묶음마다 보고서 생성을 시작한다. 같은 캔버스에서 같은 묶음 키 집합으로 끝나지 않은 실행이 있는 보고서가 있으면 새로
     * 만들지 않고 그 보고서를 돌려준다. ai가 거절해도 실행과 작업은 남고 그 작업만 {@code FAILED}가 된다.
     *
     * @param source 시작 요청을 보낸 곳({@code web}·{@code stela}). 표시용으로 남긴다
     * @throws BusinessException 묶음 수가 1~5가 아니거나, 같은 묶음이 두 번이거나, 다시 계산한 묶음과 다르면 {@code C001}
     *                           (문구는 api-spec.md 7.12), 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001},
     *                           보기 권한이면 {@code K002}, 캔버스 분기 형식이 다르면 {@code C999}
     */
    public ReportStartResponse start(Long userId, ReportStartRequest request, String source) {
        Long canvasId = request.canvasId();
        List<ReportStartRequest.BundleRef> refs = Objects.requireNonNullElse(request.bundles(), List.of());
        if (refs.isEmpty() || refs.size() > ReportStartRequest.BUNDLES_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, BUNDLE_COUNT);
        }
        List<String> keys = refs.stream().map(r -> ReportBundles.key(new LinkedHashSet<>(r.cardIds()))).toList();
        if (new LinkedHashSet<>(keys).size() != keys.size()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, BUNDLE_TWICE);
        }
        canvasClient.requireEdit(canvasId, userId);
        CanvasSnapshotResponse snapshot = canvasClient.snapshot(canvasId, userId);
        List<Map<String, Object>> cards = Objects.requireNonNullElse(snapshot.cards(), List.of());
        List<Map<String, Object>> links = Objects.requireNonNullElse(snapshot.links(), List.of());

        // 화면이 계산한 묶음을 믿지 않고 스냅샷으로 다시 계산한다(agent-report.md 4.2). 이름·카드 차례도 이 결과를 쓴다
        Map<String, ReportBundles.Bundle> computed = ReportBundles.of(json(cards), json(links)).stream()
                .collect(Collectors.toMap(ReportBundles.Bundle::key, Function.identity()));
        List<ReportBundles.Bundle> bundles = new ArrayList<>();
        for (String key : keys) {
            ReportBundles.Bundle bundle = computed.get(key);
            if (bundle == null) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, CANVAS_CHANGED);
            }
            bundles.add(bundle);
        }
        LocalDate asOfDate = AsOfDate.fromQuarter(snapshot.quarter()).orElseThrow(() -> {
            log.error("캔버스 분기 형식이 달라 기준 시점을 정하지 못했다: canvasId={}, quarter={}", canvasId, snapshot.quarter());
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR, "캔버스 분기를 읽지 못해 보고서를 만들 수 없습니다.");
        });
        // 판이 없어도 시작한다. 허용 문서는 업로드 문서뿐이고 참고 의견은 NO_DATA_VERSION이 된다(ai-contract 2.21)
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElse(null);
        Long dataVersionId = dataVersion == null ? null : dataVersion.id();
        List<AnalysisDocument> documents = documentService.analysisDocuments(canvasId, asOfDate, dataVersionId);
        String bundleKeys = SummaryJson.write(keys.stream().sorted().toList());

        // 같은 요청이 진행 중이면 그 보고서를 돌려준다. 잠금 없이 먼저 보고, 저장 트랜잭션에서 잠금을 잡고 다시 본다
        ReportStartResponse inProgress = unfinished(canvasId, bundleKeys);
        if (inProgress != null) {
            return inProgress;
        }
        Started started = Objects.requireNonNull(tx.execute(status -> {
            reportRepository.lockStart(canvasId);
            ReportStartResponse other = unfinished(canvasId, bundleKeys);
            if (other != null) {
                return new Started(other, false);
            }
            Report report = reportRepository.save(Report.start(canvasId, snapshot.lastSeq(),
                    SummaryJson.write(snapshotJson(snapshot.quarter(), cards, links)), asOfDate, dataVersionId,
                    SummaryJson.write(documents.stream().map(ReportService::allowedJson).toList()), bundleKeys, userId,
                    source));
            List<AllowedDocument> allowed = documents.stream().map(ReportService::allowed).toList();
            AnalysisRequest.CanvasSnapshot canvas = new AnalysisRequest.CanvasSnapshot(canvasId, snapshot.lastSeq(),
                    snapshot.quarter(), cards, links);
            List<ReportStartResponse.Run> runs = new ArrayList<>();
            for (int i = 0; i < bundles.size(); i++) {
                ReportBundles.Bundle bundle = bundles.get(i);
                Long jobId = jobService.create(JobType.REPORT).getId();
                ReportRun run = runRepository.save(ReportRun.start(report.getId(), i, bundle.key(), bundle.name(),
                        SummaryJson.write(bundle.cardIds()), jobId));
                jobService.queueStartRequest(jobId, new ReportRequest(run.getId().toString(), asOfDate, dataVersion,
                        allowed, canvas, bundle.cardIds(), bundle.name(), AgentCompany.of(companies)));
                runs.add(new ReportStartResponse.Run(run.getId(), jobId, i));
            }
            return new Started(new ReportStartResponse(report.getId(), runs), true);
        }));
        if (started.created()) {
            started.response().runs().forEach(run -> jobService.send(run.jobId()));
        }
        return started.response();
    }

    /**
     * 캔버스의 보고서를 최근 것부터 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다. 작업 상태는 저장된 값이고 ai를 부르지 않는다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public List<ReportListItem> list(Long userId, Long canvasId) {
        canvasClient.requireView(canvasId, userId);
        List<Report> reports = reportRepository.findByCanvasIdOrderByIdDesc(canvasId);
        if (reports.isEmpty()) {
            return List.of();
        }
        Map<Long, List<ReportRun>> runsByReport = new LinkedHashMap<>();
        runRepository.findByReportIdInOrderByReportIdAscBundleIndexAsc(reports.stream().map(Report::getId).toList())
                .forEach(r -> runsByReport.computeIfAbsent(r.getReportId(), k -> new ArrayList<>()).add(r));
        Map<Long, JobResponse> jobs = jobService.peek(runsByReport.values().stream().flatMap(List::stream)
                .map(ReportRun::getJobId).toList());
        return reports.stream().map(report -> new ReportListItem(report.getId(), report.getCreatedAt(),
                report.getRequestedBy(), report.getCreatedSource(),
                runsByReport.getOrDefault(report.getId(), List.of()).stream()
                        .map(run -> new ReportListItem.Run(run.getId(), statusOf(jobs.get(run.getJobId())),
                                run.getBundleName(), titleOf(run)))
                        .toList())).toList();
    }

    /**
     * 보고서 하나를 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다.
     *
     * @throws BusinessException 보고서나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public ReportResponse get(Long userId, Long reportId) {
        Report report = reportRepository.findById(reportId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "보고서를 찾을 수 없습니다: " + reportId));
        // 권한 확인은 외부 호출이라 트랜잭션 밖에서 한다
        canvasClient.requireView(report.getCanvasId(), userId);
        List<Long> jobIds = runRepository.findByReportIdOrderByBundleIndex(reportId).stream()
                .map(ReportRun::getJobId).toList();
        Map<Long, JobResponse> jobs = jobService.peek(jobIds);
        // 작업 상태를 읽은 뒤 실행을 다시 읽는다. 결과 저장과 완료는 한 트랜잭션으로 커밋되므로 SUCCEEDED면 결과도 보인다
        List<ReportResponse.Run> runs = runRepository.findByReportIdOrderByBundleIndex(reportId).stream().map(run -> {
            JobResponse job = jobs.get(run.getJobId());
            return new ReportResponse.Run(run.getId(), run.getJobId(), statusOf(job),
                    job == null ? null : job.errorMessage(), run.getBundleIndex(), run.getBundleName(),
                    cardIdsOf(run), run.getResult() == null ? null : SummaryJson.plain(SummaryJson.read(run.getResult())));
        }).toList();
        return new ReportResponse(report.getId(), report.getCanvasId(), report.getAsOfDate(), report.getCanvasLastSeq(),
                report.getCreatedAt(), report.getRequestedBy(), report.getCreatedSource(), runs);
    }

    /** 실행에 고정한 묶음 카드 목록. */
    static List<String> cardIdsOf(ReportRun run) {
        List<String> ids = new ArrayList<>();
        SummaryJson.read(run.getBundleCardIds()).forEach(n -> ids.add(n.asString()));
        return ids;
    }

    /**
     * 같은 캔버스·같은 묶음 키 집합으로, 끝나지 않은(QUEUED·RUNNING) 실행이 하나라도 있는 가장 최근 보고서. 없으면 {@code null}.
     */
    private ReportStartResponse unfinished(Long canvasId, String bundleKeys) {
        JsonNode wanted = SummaryJson.read(bundleKeys);
        for (Report report : reportRepository.findByCanvasIdOrderByIdDesc(canvasId)) {
            if (!SummaryJson.read(report.getBundleKeys()).equals(wanted)) {
                continue;
            }
            List<ReportRun> runs = runRepository.findByReportIdOrderByBundleIndex(report.getId());
            Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(ReportRun::getJobId).toList());
            boolean running = runs.stream().anyMatch(r -> jobs.get(r.getJobId()) != null
                    && !isFinished(jobs.get(r.getJobId()).status()));
            if (running) {
                return new ReportStartResponse(report.getId(), runs.stream()
                        .map(r -> new ReportStartResponse.Run(r.getId(), r.getJobId(), r.getBundleIndex())).toList());
            }
        }
        return null;
    }

    private static JsonNode json(Object value) {
        return SummaryJson.read(SummaryJson.write(value));
    }

    private static String titleOf(ReportRun run) {
        if (run.getResult() == null) {
            return null;
        }
        JsonNode title = SummaryJson.read(run.getResult()).path("report").path("title");
        return title.isString() ? title.asString() : null;
    }

    private static boolean isFinished(JobStatus status) {
        return status == JobStatus.SUCCEEDED || status == JobStatus.FAILED;
    }

    /** 작업이 없을 수는 없지만(같은 트랜잭션에서 만든다) 없으면 상태를 비운다. */
    private static JobStatus statusOf(JobResponse job) {
        return job == null ? null : job.status();
    }

    private static Map<String, Object> snapshotJson(String quarter, List<Map<String, Object>> cards,
                                                    List<Map<String, Object>> links) {
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("quarter", quarter);
        json.put("cards", cards);
        json.put("links", links);
        return json;
    }

    /** 허용 문서 한 건(정리 {@code SummaryService.allowedJson}과 같은 모양). */
    private static Map<String, Object> allowedJson(AnalysisDocument d) {
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("documentId", d.documentId().toString());
        json.put("documentVersionId", d.documentVersionId().toString());
        json.put("publishedDate", d.publishedDate() == null ? null : d.publishedDate().toString());
        return json;
    }

    private static AllowedDocument allowed(AnalysisDocument d) {
        return new AllowedDocument(d.documentId().toString(), d.documentVersionId().toString(),
                AllowedDocument.Role.EVIDENCE, d.company(), d.publishedDate(), d.docVersion());
    }

    /** 시작 결과. {@code created}가 아니면 이미 진행 중인 보고서를 돌려준 것이라 다시 보내지 않는다. */
    private record Started(ReportStartResponse response, boolean created) {
    }
}
