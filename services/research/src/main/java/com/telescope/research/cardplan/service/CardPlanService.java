package com.telescope.research.cardplan.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AsOfDate;
import com.telescope.research.cardplan.dto.CardPlanResponse;
import com.telescope.research.cardplan.dto.CardPlanStartRequest;
import com.telescope.research.cardplan.dto.CardPlanStartResponse;
import com.telescope.research.cardplan.dto.CardPlanSummaryResponse;
import com.telescope.research.cardplan.entity.CardPlanRun;
import com.telescope.research.cardplan.repository.CardPlanRunRepository;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AgentCompany;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.CardPlanRequest;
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
import java.util.List;
import java.util.Map;
import java.util.Objects;

/**
 * 프롬프트 카드 구성 실행(#527, docs/backend/card-plan.md).
 *
 * <p>분석(검토)과 같은 순서다: 권한 → 캔버스 상태 → 기준 시점·허용 문서·재무 데이터 판 → 실행·작업 저장 → ai 시작.
 * 기준 시점은 요청에서 받지 않고 캔버스 분기로 정한다(P1). 문장은 배치안의 방향일 뿐 범위를 바꾸지 못한다.
 * 결과는 범위를 다시 확인해 {@link CardPlanResultHandler}가 저장한다. research는 캔버스에 직접 쓰지 않는다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class CardPlanService {
    /** 에이전트 요청에 싣는 회사 목록(#917). */
    private final CompanyCatalog companies;

    private final CardPlanRunRepository runRepository;
    private final CanvasClient canvasClient;
    private final DocumentService documentService;
    private final DataSyncService dataSyncService;
    private final JobService jobService;
    private final TransactionTemplate tx;

    /**
     * 문장으로 카드 구성을 시작한다. ai가 거절해도 실행과 작업은 남고 작업이 {@code FAILED}가 된다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 보기 권한이면 {@code K002},
     *                           문장이 공백뿐이면 {@code C001}, 캔버스 분기 형식이 다르면 {@code C999}
     */
    public CardPlanStartResponse start(Long userId, CardPlanStartRequest request) {
        Long canvasId = request.canvasId();
        String prompt = request.prompt().strip();
        if (prompt.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "카드를 찾을 문장을 입력해 주세요.");
        }
        canvasClient.requireEdit(canvasId, userId);
        CanvasSnapshotResponse snapshot = canvasClient.snapshot(canvasId, userId);
        List<Map<String, Object>> cards = Objects.requireNonNullElse(snapshot.cards(), List.of());
        List<Map<String, Object>> links = Objects.requireNonNullElse(snapshot.links(), List.of());
        LocalDate asOfDate = AsOfDate.fromQuarter(snapshot.quarter()).orElseThrow(() -> {
            log.error("캔버스 분기 형식이 달라 기준 시점을 정하지 못했다: canvasId={}, quarter={}", canvasId, snapshot.quarter());
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR, "캔버스 분기를 읽지 못해 카드를 구성할 수 없습니다.");
        });
        // 공용 문서는 보낼 판의 문서 목록에서 고른다. 판을 먼저 읽어 둘이 같은 배치가 되게 한다(분석과 같음)
        DataVersionRef dataVersion = dataSyncService.activeVersion()
                .map(v -> new DataVersionRef(v.getId(), v.getFilePath(), v.getEmbed()))
                .orElse(null);
        List<AnalysisDocument> documents = documentService.analysisDocuments(canvasId, asOfDate,
                dataVersion == null ? null : dataVersion.id());

        CardPlanStartResponse started = Objects.requireNonNull(tx.execute(status -> {
            Long jobId = jobService.create(JobType.CARD_PLAN).getId();
            CardPlanRun run = runRepository.save(CardPlanRun.start(canvasId, snapshot.lastSeq(),
                    CardPlanJson.write(snapshotJson(snapshot.quarter(), cards, links)), asOfDate,
                    dataVersion == null ? null : dataVersion.id(),
                    CardPlanJson.write(documents.stream().map(CardPlanService::allowedJson).toList()),
                    jobId, userId, prompt));
            jobService.queueStartRequest(jobId, new CardPlanRequest(run.getId().toString(), asOfDate, prompt,
                    dataVersion, documents.stream().map(CardPlanService::allowed).toList(),
                    new AnalysisRequest.CanvasSnapshot(canvasId, snapshot.lastSeq(), snapshot.quarter(), cards, links),
                    AgentCompany.of(companies)));
            return new CardPlanStartResponse(jobId, run.getId());
        }));
        jobService.send(started.jobId());
        return started;
    }

    /**
     * 캔버스의 카드 구성 실행을 최근 것부터 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다. 작업 상태는 저장된 값이고 ai를 부르지 않는다.
     *
     * @throws BusinessException 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public List<CardPlanSummaryResponse> list(Long userId, Long canvasId) {
        canvasClient.requireView(canvasId, userId);
        List<CardPlanRun> runs = runRepository.findByCanvasIdOrderByIdDesc(canvasId);
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(CardPlanRun::getJobId).toList());
        return runs.stream().map(run -> {
            JsonNode cards = CardPlanJson.read(run.getResult()).path("cards");
            return new CardPlanSummaryResponse(run.getId(), run.getJobId(), statusOf(jobs.get(run.getJobId())),
                    run.getAsOfDate(), run.getPrompt(), cards.isArray() ? cards.size() : null, run.getRequestedBy(),
                    run.getCreatedAt());
        }).toList();
    }

    /**
     * 카드 구성 실행 하나를 돌려준다. 그 캔버스를 볼 수 있는 사람 모두가 본다.
     *
     * @throws BusinessException 실행이나 캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}
     */
    public CardPlanResponse get(Long userId, Long planId) {
        CardPlanRun found = runRepository.findById(planId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "카드 구성을 찾을 수 없습니다: " + planId));
        // 권한 확인은 외부 호출이라 트랜잭션 밖에서 한다
        canvasClient.requireView(found.getCanvasId(), userId);
        JobResponse job = jobService.peek(List.of(found.getJobId())).get(found.getJobId());
        // 작업 상태를 읽은 뒤 실행을 다시 읽는다. 결과 저장과 완료는 한 트랜잭션으로 커밋되므로 SUCCEEDED면 결과도 보인다
        CardPlanRun run = runRepository.findById(planId).orElse(found);
        JsonNode result = CardPlanJson.read(run.getResult());
        List<String> warnings = new ArrayList<>();
        result.path("warnings").forEach(w -> {
            if (w.isString()) {
                warnings.add(w.asString());
            }
        });
        Object plan = null;
        if (run.getResult() != null) {
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("cards", CardPlanJson.plain(result.get("cards")));
            body.put("links", CardPlanJson.plain(result.get("links")));
            plan = body;
        }
        return new CardPlanResponse(run.getId(), run.getCanvasId(), run.getJobId(), statusOf(job),
                job == null ? null : job.errorMessage(), run.getAsOfDate(), run.getPrompt(), run.getRequestedBy(),
                run.getCanvasLastSeq(), run.getCreatedAt(), run.getDroppedCount(), warnings, plan);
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

    /** 결과 재확인에 쓸 허용 문서 한 건(문서 번호·버전·발행일). */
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
