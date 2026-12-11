package com.telescope.research.analystview.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AsOfDate;
import com.telescope.research.analystview.dto.AnalystViewListItem;
import com.telescope.research.analystview.dto.AnalystViewResponse;
import com.telescope.research.analystview.dto.AnalystViewStartRequest;
import com.telescope.research.analystview.dto.AnalystViewStartResponse;
import com.telescope.research.analystview.entity.AnalystViewRun;
import com.telescope.research.analystview.repository.AnalystViewRunRepository;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AgentCompany;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.AnalystViewRequest;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import com.telescope.research.summary.service.SummaryJson;
import com.telescope.research.summary.service.SummaryScope;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * 애널리스트 Agent 실행(#657, docs/backend/analyst-view.md, api-spec.md 7.10).
 *
 * <p>정리와 같은 순서다: 입력 확인 → 권한 → 캔버스 상태 → 기준 시점·판·허용 문서 → IR·뉴스 카드 확인 → 진행 중 실행 확인 →
 * 실행·작업 저장 → ai 시작. 기준 시점·허용 문서·판은 서버가 정한다. 결과는 {@link AnalystViewResultHandler}가 다시 확인해
 * 저장한다. research는 캔버스에 쓰지 않는다(카드는 부른 쪽이 놓는다).
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AnalystViewService {

    /** 뉴스 카드의 {@code docId}: {@code news:} + 기사 ID(적재가 만드는 sha256 앞 16자, {@code CardPlanCheck}와 같음). */
    static final Pattern NEWS_DOC_ID = Pattern.compile("^news:[0-9a-f]{16}$");

    private final AnalystViewRunRepository runRepository;
    private final CanvasClient canvasClient;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final JobService jobService;
    private final TransactionTemplate tx;
    private final CompanyCatalog companies;

    /**
     * 고른 카드와 대상 회사로 애널리스트 Agent를 시작한다. 같은 캔버스·같은 카드 집합·같은 회사로 끝나지 않은 실행이 있으면
     * 새로 만들지 않고 그 실행을 돌려준다(analyst-view.md V5). ai가 거절해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     *
     * @param source 시작 요청을 보낸 곳({@code web}·{@code stela}). 표시용으로 남긴다
     * @throws BusinessException 고른 카드가 없거나 50개를 넘거나 중복되거나 캔버스에 없거나, 회사가 켜진 상장사 밖이거나, 기준 시점 이전
     *                           IR·뉴스 카드가 없으면 {@code C001}(문구는 api-spec.md 7.10), 캔버스가 없으면 {@code C002},
     *                           볼 권한이 없으면 {@code K001}, 보기 권한이면 {@code K002}, 판이 없으면 {@code P005},
     *                           캔버스 분기 형식이 다르면 {@code C999}
     */
    public AnalystViewStartResponse start(Long userId, AnalystViewStartRequest request, String source) {
        Long canvasId = request.canvasId();
        List<String> selected = request.selectedCardIds();
        if (selected.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "애널리스트 Agent를 실행할 카드를 하나 이상 골라 주세요.");
        }
        if (selected.size() > AnalystViewStartRequest.CARDS_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT,
                    "한 번에 고를 수 있는 카드는 최대 " + AnalystViewStartRequest.CARDS_MAX + "개입니다.");
        }
        if (new LinkedHashSet<>(selected).size() != selected.size()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "같은 카드를 두 번 고를 수 없습니다.");
        }
        String company = request.company().strip();
        // 예측모델은 종목코드가 있어야 해 켜진 상장사만 고를 수 있다(회사 표, #899)
        List<String> listed = companies.listedShortNames();
        if (!listed.contains(company)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "회사는 " + String.join(", ", listed) + " 중 하나여야 합니다.");
        }
        canvasClient.requireEdit(canvasId, userId);
        CanvasSnapshotResponse snapshot = canvasClient.snapshot(canvasId, userId);
        List<Map<String, Object>> cards = Objects.requireNonNullElse(snapshot.cards(), List.of());
        List<Map<String, Object>> links = Objects.requireNonNullElse(snapshot.links(), List.of());
        Map<Object, Map<String, Object>> cardsById = new LinkedHashMap<>();
        cards.forEach(c -> cardsById.put(c.get("id"), c));
        if (!cardsById.keySet().containsAll(selected)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "고른 카드가 캔버스에 없습니다. 캔버스를 새로 고친 뒤 다시 골라 주세요.");
        }
        LocalDate asOfDate = AsOfDate.fromQuarter(snapshot.quarter()).orElseThrow(() -> {
            log.error("캔버스 분기 형식이 달라 기준 시점을 정하지 못했다: canvasId={}, quarter={}", canvasId, snapshot.quarter());
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR, "캔버스 분기를 읽지 못해 애널리스트 Agent를 실행할 수 없습니다.");
        });
        // 예측모델 입력(재무 격자)이 판에서 나온다. 판 없이 보내면 agent가 반드시 실패하므로 작업을 만들기 전에 막는다(V4)
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElseThrow(() -> new BusinessException(ErrorCode.ANALYST_VIEW_NO_DATA_VERSION));
        List<AnalysisDocument> documents = documentService.analysisDocuments(canvasId, asOfDate, dataVersion.id());
        if (!hasIrOrNews(selected, cardsById, documents)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "기준 시점 이전에 발행된 IR 또는 뉴스 카드를 함께 골라 주세요.");
        }

        // 같은 요청이 진행 중이면 그 실행을 돌려준다. 잠금 없이 먼저 보고, 저장 트랜잭션에서 잠금을 잡고 다시 본다(V5)
        AnalystViewStartResponse inProgress = unfinished(canvasId, company, selected);
        if (inProgress != null) {
            return inProgress;
        }
        Started started = Objects.requireNonNull(tx.execute(status -> {
            runRepository.lockStart(canvasId);
            AnalystViewStartResponse other = unfinished(canvasId, company, selected);
            if (other != null) {
                return new Started(other, false);
            }
            Long jobId = jobService.create(JobType.ANALYST_VIEW).getId();
            AnalystViewRun run = runRepository.save(AnalystViewRun.start(canvasId, snapshot.lastSeq(),
                    SummaryJson.write(snapshotJson(snapshot.quarter(), cards, links)), asOfDate, dataVersion.id(),
                    SummaryJson.write(documents.stream().map(AnalystViewService::allowedJson).toList()),
                    SummaryJson.write(selected), company, jobId, userId, source));
            jobService.queueStartRequest(jobId, new AnalystViewRequest(run.getId().toString(), asOfDate, company,
                    selected, dataVersion, documents.stream().map(AnalystViewService::allowed).toList(),
                    new AnalysisRequest.CanvasSnapshot(canvasId, snapshot.lastSeq(), snapshot.quarter(), cards, links),
                    AgentCompany.of(companies)));
            return new Started(new AnalystViewStartResponse(jobId, run.getId()), true);
        }));
        if (started.created()) {
            jobService.send(started.response().jobId());
        }
        return started.response();
    }

    /**
     * 캔버스의 애널리스트 Agent를 최근 것부터 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다. 작업 상태는 저장된 값이고 ai를
     * 부르지 않는다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public List<AnalystViewListItem> list(Long userId, Long canvasId) {
        canvasClient.requireView(canvasId, userId);
        List<AnalystViewRun> runs = runRepository.findByCanvasIdOrderByIdDesc(canvasId);
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(AnalystViewRun::getJobId).toList());
        return runs.stream().map(run -> {
            JsonNode result = SummaryJson.read(run.getResult());
            return new AnalystViewListItem(run.getId(), run.getJobId(), statusOf(jobs.get(run.getJobId())),
                    run.getAsOfDate(), run.getCompany(), selectedOf(run),
                    textOrNull(result.path("summary").path("title")), textOrNull(result.path("opinion").path("label")),
                    textOrNull(result.path("targetDirection").path("label")), run.getRequestedBy(),
                    run.getCreatedSource(), run.getCreatedAt());
        }).toList();
    }

    /**
     * 애널리스트 Agent 하나를 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다.
     *
     * @throws BusinessException 실행이나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public AnalystViewResponse get(Long userId, Long analystViewId) {
        AnalystViewRun found = runRepository.findById(analystViewId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "애널리스트 Agent 결과를 찾을 수 없습니다: " + analystViewId));
        // 권한 확인은 외부 호출이라 트랜잭션 밖에서 한다
        canvasClient.requireView(found.getCanvasId(), userId);
        JobResponse job = jobService.peek(List.of(found.getJobId())).get(found.getJobId());
        // 작업 상태를 읽은 뒤 실행을 다시 읽는다. 결과 저장과 완료는 한 트랜잭션으로 커밋되므로 SUCCEEDED면 결과도 보인다
        AnalystViewRun run = runRepository.findById(analystViewId).orElse(found);
        List<String> selected = selectedOf(run);
        JsonNode snapshot = SummaryJson.read(run.getCanvasSnapshot());
        Set<String> scope = SummaryScope.cardIds(snapshot.path("cards"), selected);
        return new AnalystViewResponse(run.getId(), run.getCanvasId(), run.getJobId(), statusOf(job),
                job == null ? null : job.errorMessage(), run.getAsOfDate(), run.getCompany(), selected,
                run.getRequestedBy(), run.getCreatedSource(), run.getCanvasLastSeq(), run.getCreatedAt(),
                run.getDroppedCiteCount(), SummaryScope.evidenceCards(snapshot.path("cards"), scope),
                SummaryScope.evidenceLinks(snapshot.path("links"), scope),
                run.getResult() == null ? null : SummaryJson.plain(SummaryJson.read(run.getResult())));
    }

    /** 실행에 고정한 고른 카드 목록. */
    static List<String> selectedOf(AnalystViewRun run) {
        List<String> ids = new ArrayList<>();
        SummaryJson.read(run.getSelectedCardIds()).forEach(n -> ids.add(n.asString()));
        return ids;
    }

    /**
     * 고른 카드에 IR 문서 카드 또는 뉴스 카드가 있는지(analyst-view.md V3). IR은 카드 {@code docId}(문서 번호)가 허용 문서(기준
     * 시점까지 발행) 안에 있고 문서 종류가 {@code IR}일 때, 뉴스는 {@code docId}가 {@code news:} + 16자리 16진수일 때 센다.
     * 뉴스 발행일은 research가 모르므로 agent가 기준 시점 이후 기사를 뺀다.
     */
    private boolean hasIrOrNews(List<String> selected, Map<Object, Map<String, Object>> cardsById,
                                List<AnalysisDocument> documents) {
        Set<Long> allowedDocumentIds = new HashSet<>();
        documents.forEach(d -> allowedDocumentIds.add(d.documentId()));
        Set<Long> candidates = new HashSet<>();
        for (String id : selected) {
            Map<String, Object> card = cardsById.get(id);
            if (!"doc".equals(card.get("kind")) || !(card.get("docId") instanceof String docId)) {
                continue;
            }
            if (NEWS_DOC_ID.matcher(docId).matches()) {
                return true;
            }
            try {
                Long documentId = Long.valueOf(docId);
                if (allowedDocumentIds.contains(documentId)) {
                    candidates.add(documentId);
                }
            } catch (NumberFormatException e) {
                // 숫자가 아닌 docId(로컬 예시 문서 등)는 허용 문서가 아니다
            }
        }
        return !candidates.isEmpty() && !documentService.irDocumentIds(candidates).isEmpty();
    }

    /** 같은 캔버스·같은 카드 집합(순서 무관)·같은 회사로 끝나지 않은(QUEUED·RUNNING) 가장 최근 실행. 없으면 {@code null}. */
    private AnalystViewStartResponse unfinished(Long canvasId, String company, List<String> selected) {
        Set<String> wanted = Set.copyOf(selected);
        List<AnalystViewRun> same = runRepository.findByCanvasIdOrderByIdDesc(canvasId).stream()
                .filter(r -> r.getResult() == null && company.equals(r.getCompany())
                        && Set.copyOf(selectedOf(r)).equals(wanted))
                .toList();
        if (same.isEmpty()) {
            return null;
        }
        Map<Long, JobResponse> jobs = jobService.peek(same.stream().map(AnalystViewRun::getJobId).toList());
        return same.stream()
                .filter(r -> jobs.get(r.getJobId()) != null && !isFinished(jobs.get(r.getJobId()).status()))
                .findFirst()
                .map(r -> new AnalystViewStartResponse(r.getJobId(), r.getId()))
                .orElse(null);
    }

    private static boolean isFinished(JobStatus status) {
        return status == JobStatus.SUCCEEDED || status == JobStatus.FAILED;
    }

    /** 작업이 없을 수는 없지만(같은 트랜잭션에서 만든다) 없으면 상태를 비운다. */
    private static JobStatus statusOf(JobResponse job) {
        return job == null ? null : job.status();
    }

    private static String textOrNull(JsonNode node) {
        return node != null && node.isString() ? node.asString() : null;
    }

    private static Map<String, Object> snapshotJson(String quarter, List<Map<String, Object>> cards,
                                                    List<Map<String, Object>> links) {
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("quarter", quarter);
        json.put("cards", cards);
        json.put("links", links);
        return json;
    }

    /** 저장 때 문서 cite를 고른 문서 카드와 잇는 데 쓸 허용 문서 한 건(정리 {@code SummaryService.allowedJson}과 같은 모양). */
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

    /** 시작 결과. {@code created}가 아니면 이미 진행 중인 실행을 돌려준 것이라 다시 보내지 않는다. */
    private record Started(AnalystViewStartResponse response, boolean created) {
    }
}
