package com.telescope.research.summary.service;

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
import com.telescope.research.infra.python.SummaryRequest;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import com.telescope.research.summary.dto.SummaryListItem;
import com.telescope.research.summary.dto.SummaryResponse;
import com.telescope.research.summary.dto.SummaryStartRequest;
import com.telescope.research.summary.dto.SummaryStartResponse;
import com.telescope.research.summary.entity.SummaryRun;
import com.telescope.research.summary.repository.SummaryRunRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;

import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

/**
 * 정리 실행(#630, docs/ai/agent-summary.md 7·8장).
 *
 * <p>카드 구성과 같은 순서다: 권한 → 캔버스 상태 → 기준 시점·허용 문서·재무 데이터 판 → 실행·작업 저장 → ai 시작.
 * 기준 시점·허용 문서·판은 서버가 정하고 지시는 정리 방식일 뿐 범위를 바꾸지 못한다. 결과는 cite를 다시 확인해
 * {@link SummaryResultHandler}가 저장한다. research는 캔버스에 쓰지 않는다(정리 카드는 부른 쪽이 놓는다).
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class SummaryService {
    /** 에이전트 요청에 싣는 회사 목록(#917). */
    private final CompanyCatalog companies;

    private final SummaryRunRepository runRepository;
    private final CanvasClient canvasClient;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final JobService jobService;
    private final TransactionTemplate tx;

    /**
     * 고른 카드로 정리를 시작한다. 지시는 받지 않는다(#660). ai가 거절해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     *
     * @param source 시작 요청을 보낸 곳({@code web}·{@code stela}). 표시용으로 남긴다
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 보기 권한이면 {@code K002},
     *                           고른 카드가 없거나 50개를 넘거나 중복되거나 캔버스에 없으면 {@code C001}
     *                           (문구는 agent-summary.md 7.4),
     *                           캔버스 분기 형식이 다르면 {@code C999}
     */
    public SummaryStartResponse start(Long userId, SummaryStartRequest request, String source) {
        Long canvasId = request.canvasId();
        // 정리 지시는 받지 않는다(#660, #663). 예전 클라이언트가 보내도 무시해 정리가 멈추지 않게 한다(analyst-view.md S1)
        List<String> selected = request.selectedCardIds();
        if (selected.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "요약할 근거 카드를 하나 이상 골라 주세요.");
        }
        if (selected.size() > SummaryStartRequest.CARDS_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT,
                    "한 번에 고를 수 있는 카드는 최대 " + SummaryStartRequest.CARDS_MAX + "개입니다.");
        }
        if (new LinkedHashSet<>(selected).size() != selected.size()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "같은 카드를 두 번 고를 수 없습니다.");
        }
        canvasClient.requireEdit(canvasId, userId);
        CanvasSnapshotResponse snapshot = canvasClient.snapshot(canvasId, userId);
        List<Map<String, Object>> cards = Objects.requireNonNullElse(snapshot.cards(), List.of());
        List<Map<String, Object>> links = Objects.requireNonNullElse(snapshot.links(), List.of());
        Set<Object> cardIds = new LinkedHashSet<>(cards.stream().map(c -> c.get("id")).toList());
        if (!cardIds.containsAll(selected)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "고른 카드가 캔버스에 없습니다. 캔버스를 새로 고친 뒤 다시 골라 주세요.");
        }
        LocalDate asOfDate = AsOfDate.fromQuarter(snapshot.quarter()).orElseThrow(() -> {
            log.error("캔버스 분기 형식이 달라 기준 시점을 정하지 못했다: canvasId={}, quarter={}", canvasId, snapshot.quarter());
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR, "캔버스 분기를 읽지 못해 요약할 수 없습니다.");
        });
        // 공용 문서는 보낼 판의 문서 목록에서 고른다. 판을 먼저 읽어 둘이 같은 배치가 되게 한다(분석과 같음)
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElse(null);
        List<AnalysisDocument> documents = documentService.analysisDocuments(canvasId, asOfDate,
                dataVersion == null ? null : dataVersion.id());

        SummaryStartResponse started = Objects.requireNonNull(tx.execute(status -> {
            Long jobId = jobService.create(JobType.SUMMARY).getId();
            SummaryRun run = runRepository.save(SummaryRun.start(canvasId, snapshot.lastSeq(),
                    SummaryJson.write(snapshotJson(snapshot.quarter(), cards, links)), asOfDate,
                    dataVersion == null ? null : dataVersion.id(),
                    SummaryJson.write(documents.stream().map(SummaryService::allowedJson).toList()),
                    SummaryJson.write(selected), jobId, userId, source, null));
            jobService.queueStartRequest(jobId, new SummaryRequest(run.getId().toString(), asOfDate, null,
                    selected, dataVersion, documents.stream().map(SummaryService::allowed).toList(),
                    new AnalysisRequest.CanvasSnapshot(canvasId, snapshot.lastSeq(), snapshot.quarter(), cards, links),
                    AgentCompany.of(companies)));
            return new SummaryStartResponse(jobId, run.getId());
        }));
        jobService.send(started.jobId());
        return started;
    }

    /**
     * 캔버스의 정리 실행을 최근 것부터 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다. 작업 상태는 저장된 값이고 ai를 부르지 않는다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public List<SummaryListItem> list(Long userId, Long canvasId) {
        canvasClient.requireView(canvasId, userId);
        List<SummaryRun> runs = runRepository.findByCanvasIdOrderByIdDesc(canvasId);
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(SummaryRun::getJobId).toList());
        return runs.stream().map(run -> new SummaryListItem(run.getId(), run.getJobId(),
                statusOf(jobs.get(run.getJobId())), run.getAsOfDate(), run.getInstruction(),
                SummaryResultHandler.selectedOf(run),
                titleOf(SummaryJson.read(run.getResult()).path("summary")),
                run.getRequestedBy(), run.getCreatedSource(), run.getCreatedAt())).toList();
    }

    /**
     * 정리 실행 하나를 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다.
     *
     * @throws BusinessException 실행이나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public SummaryResponse get(Long userId, Long summaryId) {
        SummaryRun found = runRepository.findById(summaryId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "요약을 찾을 수 없습니다: " + summaryId));
        // 권한 확인은 외부 호출이라 트랜잭션 밖에서 한다
        canvasClient.requireView(found.getCanvasId(), userId);
        JobResponse job = jobService.peek(List.of(found.getJobId())).get(found.getJobId());
        // 작업 상태를 읽은 뒤 실행을 다시 읽는다. 결과 저장과 완료는 한 트랜잭션으로 커밋되므로 SUCCEEDED면 결과도 보인다
        SummaryRun run = runRepository.findById(summaryId).orElse(found);
        List<String> selected = SummaryResultHandler.selectedOf(run);
        JsonNode snapshot = SummaryJson.read(run.getCanvasSnapshot());
        Set<String> scope = SummaryScope.cardIds(snapshot.path("cards"), selected);
        return new SummaryResponse(run.getId(), run.getCanvasId(), run.getJobId(), statusOf(job),
                job == null ? null : job.errorMessage(), run.getAsOfDate(), run.getInstruction(), selected,
                run.getRequestedBy(), run.getCreatedSource(), run.getCanvasLastSeq(), run.getCreatedAt(),
                run.getDroppedCiteCount(), run.getDroppedChartCount(), SummaryScope.evidenceCards(snapshot.path("cards"), scope),
                SummaryScope.evidenceLinks(snapshot.path("links"), scope),
                run.getResult() == null ? null : SummaryJson.plain(SummaryJson.read(run.getResult())));
    }

    /**
     * 정리 제목. {@code title}이 없는 결과는 첫 주장 문장(예전 결과, agent-summary.md 8.1)으로, 주장도 없으면(결과 v2, #660)
     * {@value #UNTITLED}로 대신한다. 결과가 없으면(끝나기 전) {@code null}.
     */
    static String titleOf(JsonNode summary) {
        if (summary.isMissingNode() || summary.isNull()) {
            return null;
        }
        String title = summary.path("title").asString("").strip();
        if (!title.isEmpty()) {
            return title;
        }
        String claim = summary.path("claims").path(0).path("text").asString("").strip();
        return claim.isEmpty() ? UNTITLED : claim;
    }

    /** 제목도 주장도 없는 정리 결과의 목록 제목. */
    static final String UNTITLED = "근거 요약";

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

    /**
     * 저장 때 문서 cite를 고른 문서 카드({@code docId} = 문서 번호)와 잇는 데 쓸 허용 문서 한 건. 카드 구성
     * ({@code CardPlanService.allowedJson})과 같은 모양이라 실행 기록만 보고도 그때 허용한 문서의 발행일을 안다.
     */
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
}
