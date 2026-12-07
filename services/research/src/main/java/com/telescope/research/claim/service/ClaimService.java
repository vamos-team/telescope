package com.telescope.research.claim.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AsOfDate;
import com.telescope.research.claim.dto.ClaimResponse;
import com.telescope.research.claim.dto.ClaimStartRequest;
import com.telescope.research.claim.dto.ClaimStartResponse;
import com.telescope.research.claim.dto.ClaimSummaryResponse;
import com.telescope.research.claim.entity.ClaimRun;
import com.telescope.research.claim.repository.ClaimRunRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.ClaimRequest;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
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
import java.util.Set;

/**
 * 주장 만들기 실행(#498, docs/ai/agent-claim.md 7·8장).
 *
 * <p>분석(검토)과 같은 순서다: 권한 → 캔버스 상태 → 기준 시점·허용 문서·재무 데이터 판 → 실행·작업 저장 → ai 시작.
 * 기준 시점·허용 문서·판은 서버가 정하고 사용자 입력은 주장의 방향일 뿐이다. 결과는 근거를 다시 확인해
 * {@link ClaimResultHandler}가 저장한다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class ClaimService {

    private final ClaimRunRepository runRepository;
    private final CanvasClient canvasClient;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final JobService jobService;
    private final TransactionTemplate tx;

    /**
     * 고른 카드와 주장 방향으로 주장 만들기를 시작한다. ai가 거절해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 보기 권한이면 {@code K002},
     *                           고른 카드가 중복되거나 캔버스에 없거나 주장 방향이 공백뿐이면 {@code C001},
     *                           캔버스 분기 형식이 다르면 {@code C999}
     */
    public ClaimStartResponse start(Long userId, ClaimStartRequest request) {
        Long canvasId = request.canvasId();
        String userPrompt = request.userPrompt().strip();
        if (userPrompt.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "세우고 싶은 주장의 방향을 입력해 주세요.");
        }
        List<String> selected = request.selectedCardIds();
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
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR, "캔버스 분기를 읽지 못해 주장을 만들 수 없습니다.");
        });
        // 공용 문서는 보낼 판의 문서 목록에서 고른다. 판을 먼저 읽어 둘이 같은 배치가 되게 한다(분석과 같음)
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElse(null);
        List<AnalysisDocument> documents = documentService.analysisDocuments(canvasId, asOfDate,
                dataVersion == null ? null : dataVersion.id());

        ClaimStartResponse started = Objects.requireNonNull(tx.execute(status -> {
            Long jobId = jobService.create(JobType.CLAIM).getId();
            ClaimRun run = runRepository.save(ClaimRun.start(canvasId, snapshot.lastSeq(),
                    ClaimJson.write(snapshotJson(snapshot.quarter(), cards, links)), asOfDate,
                    dataVersion == null ? null : dataVersion.id(),
                    ClaimJson.write(documents.stream().map(AnalysisDocument::documentVersionId).toList()),
                    jobId, userId, userPrompt, ClaimJson.write(selected)));
            jobService.queueStartRequest(jobId, new ClaimRequest(run.getId().toString(), asOfDate, userPrompt,
                    selected, dataVersion, documents.stream().map(ClaimService::allowed).toList(),
                    new AnalysisRequest.CanvasSnapshot(canvasId, snapshot.lastSeq(), snapshot.quarter(), cards, links)));
            return new ClaimStartResponse(jobId, run.getId());
        }));
        jobService.send(started.jobId());
        return started;
    }

    /**
     * 캔버스의 주장 실행을 최근 것부터 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다. 작업 상태는 저장된 값이고 ai를 부르지 않는다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public List<ClaimSummaryResponse> list(Long userId, Long canvasId) {
        canvasClient.requireView(canvasId, userId);
        List<ClaimRun> runs = runRepository.findByCanvasIdOrderByIdDesc(canvasId);
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(ClaimRun::getJobId).toList());
        return runs.stream().map(run -> new ClaimSummaryResponse(run.getId(), run.getJobId(),
                statusOf(jobs.get(run.getJobId())), run.getAsOfDate(), run.getUserPrompt(), selectedOf(run),
                ClaimJson.read(run.getResult()).path("claim").path("statement").asString(null),
                run.getRequestedBy(), run.getCreatedAt())).toList();
    }

    /**
     * 주장 실행 하나를 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다.
     *
     * @throws BusinessException 실행이나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public ClaimResponse get(Long userId, Long claimId) {
        ClaimRun found = runRepository.findById(claimId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "주장을 찾을 수 없습니다: " + claimId));
        // 권한 확인은 외부 호출이라 트랜잭션 밖에서 한다
        canvasClient.requireView(found.getCanvasId(), userId);
        JobResponse job = jobService.peek(List.of(found.getJobId())).get(found.getJobId());
        // 작업 상태를 읽은 뒤 실행을 다시 읽는다. 결과 저장과 완료는 한 트랜잭션으로 커밋되므로 SUCCEEDED면 결과도 보인다
        ClaimRun run = runRepository.findById(claimId).orElse(found);
        JsonNode result = ClaimJson.read(run.getResult());
        JsonNode meta = result.path("meta");
        List<String> warnings = new ArrayList<>();
        meta.path("warnings").forEach(w -> {
            if (w.isString() && !w.asString().isBlank()) {
                warnings.add(w.asString());
            }
        });
        List<Map<String, Object>> skippedCards = new ArrayList<>();
        meta.path("skippedCards").forEach(card -> {
            if (card.isObject() && ClaimJson.plain(card) instanceof Map<?, ?> m) {
                @SuppressWarnings("unchecked")
                Map<String, Object> typed = (Map<String, Object>) m;
                skippedCards.add(typed);
            }
        });
        return new ClaimResponse(run.getId(), run.getCanvasId(), run.getJobId(), statusOf(job),
                job == null ? null : job.errorMessage(), run.getAsOfDate(), run.getUserPrompt(), selectedOf(run),
                run.getRequestedBy(), run.getCanvasLastSeq(), run.getCreatedAt(), List.copyOf(new LinkedHashSet<>(warnings)),
                skippedCards, run.getDroppedCiteCount(), ClaimJson.plain(result.get("claim")));
    }

    /** 실행에 고정한 고른 카드 목록. */
    private static List<String> selectedOf(ClaimRun run) {
        List<String> ids = new ArrayList<>();
        ClaimJson.read(run.getSelectedCardIds()).forEach(n -> ids.add(n.asString()));
        return ids;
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

    private static AllowedDocument allowed(AnalysisDocument d) {
        return new AllowedDocument(d.documentId().toString(), d.documentVersionId().toString(),
                AllowedDocument.Role.EVIDENCE, d.company(), d.publishedDate(), d.docVersion());
    }
}
