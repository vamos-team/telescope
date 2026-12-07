package com.telescope.research.infra.python;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * {@link PythonAiClient}의 가짜(Stub) 구현.
 *
 * <p>ai(Python) 서비스가 아직 없어도 backend 개발을 진행할 수 있도록, 작업을 실제로
 * 수행하지 않고 메모리에만 기록한다. 상태는 시작 시각 기준 경과 시간으로 RUNNING → SUCCEEDED로
 * 단계적으로 바뀐다.
 *
 * <p>설정 {@code infra.python-ai-client.mode}가 {@code stub}이거나 비어있으면(기본값) 이 구현이
 * 등록된다. {@code http}이면 {@link PythonAiClientHttp}가 대신 등록된다.
 *
 * <p>TODO: 지금은 프로세스 메모리에만 상태를 둬서 재시작하면 모든 작업 상태가 사라진다.
 * Stub 용도로는 문제없지만, 실제 구현체는 당연히 이 방식을 쓰면 안 된다.
 *
 * <p>TODO: RUNNING 유지 시간({@link #RUNNING_DURATION})과 가짜 결과 내용이 하드코딩돼 있다.
 * 테스트에서 상태 전이를 확인하는 용도 이상으로 쓸 일이 생기면(데모 등) 설정값으로 뺀다.
 */
@Component
@ConditionalOnProperty(
        prefix = "infra.python-ai-client",
        name = "mode",
        havingValue = "stub",
        matchIfMissing = true
)
public class PythonAiClientStub implements PythonAiClient {

    private static final Logger log = LoggerFactory.getLogger(PythonAiClientStub.class);

    private static final Duration RUNNING_DURATION = Duration.ofSeconds(3);

    /** 가짜 결과 글에 붙이는 안내. 실제 분석으로 오해하지 않게 한다. */
    static final String FAKE_NOTICE = "가짜 결과입니다(PythonAiClientStub). 실제 ai 분석이 아닙니다.";

    /** 메모리에 남겨 둘 최근 작업 수. 넘으면 오래된 것부터 지운다(지운 작업을 조회하면 "없는 작업"). */
    static final int MAX_TRACKED_JOBS = 1_000;

    private final Map<String, Instant> startedAtByJobId = boundedMap();
    /** 분석 작업의 요청. 결과를 돌려준 뒤에도 남긴다(결과 저장을 다시 시도하면 같은 결과를 다시 받아야 한다). */
    private final Map<String, AnalysisRequest> analysisByJobId = boundedMap();
    /** 질문 생성 작업의 요청. 규칙은 {@link #analysisByJobId}와 같다. */
    private final Map<String, PredictionRequest> predictionByJobId = boundedMap();
    /** 주장 만들기 작업의 요청(#498). 규칙은 {@link #analysisByJobId}와 같다. */
    private final Map<String, ClaimRequest> claimByJobId = boundedMap();

    @Override
    public JobStartResponse startDocumentPreparation(DocumentPreparationRequest request) {
        return startJob("document-preparation", request.documentId());
    }

    @Override
    public JobStartResponse startAnalysis(AnalysisRequest request) {
        JobStartResponse response = startJob("analysis", request.analysisRunId());
        analysisByJobId.put(response.jobId(), request);
        return response;
    }

    @Override
    public JobStartResponse startPrediction(PredictionRequest request) {
        JobStartResponse response = startJob("prediction", request.predictionRunId());
        predictionByJobId.put(response.jobId(), request);
        return response;
    }

    @Override
    public JobStartResponse startClaim(ClaimRequest request) {
        JobStartResponse response = startJob("claim", request.claimRunId());
        claimByJobId.put(response.jobId(), request);
        return response;
    }

    /**
     * 가짜 구현은 재무 데이터를 적재하지 않는다. 시작을 거절해, 파일이 없는 판이 활성화되지 않게 한다.
     */
    @Override
    public JobStartResponse startDataSync(DataSyncRequest request) {
        throw new AiCallRejectedException("가짜 ai에서는 재무 데이터를 적재하지 않습니다.");
    }

    @Override
    public JobStatusResponse getJobStatus(com.telescope.research.job.entity.JobType jobType, String jobId) {
        Instant startedAt = startedAtByJobId.get(jobId);
        if (startedAt == null) {
            throw new AiJobNotFoundException(jobId);
        }

        boolean stillRunning = Duration.between(startedAt, Instant.now()).compareTo(RUNNING_DURATION) < 0;
        if (stillRunning) {
            return new JobStatusResponse(jobId, AiJobStatus.RUNNING, null, null);
        }
        AnalysisRequest analysis = analysisByJobId.get(jobId);
        PredictionRequest prediction = predictionByJobId.get(jobId);
        ClaimRequest claim = claimByJobId.get(jobId);
        Object result = analysis != null ? fakeAnalysisResult(analysis)
                : prediction != null ? fakePredictionResult(prediction)
                : claim != null ? fakeClaimResult(claim) : fakeResult();
        return new JobStatusResponse(jobId, AiJobStatus.SUCCEEDED, result, null);
    }

    private JobStartResponse startJob(String jobKind, String reference) {
        String jobId = UUID.randomUUID().toString();
        startedAtByJobId.put(jobId, Instant.now());
        log.info("[stub] {} 작업 시작: jobId={}, reference={}", jobKind, jobId, reference);
        return new JobStartResponse(jobId);
    }

    private Object fakeResult() {
        // TODO(가칭): 실제 ai 응답 스키마가 정해지면 작업 종류별 결과 타입으로 교체한다.
        return Map.of("stub", true, "message", "PythonAiClientStub이 생성한 가짜 결과");
    }
    /**
     * 계약(ai-contract 2.14) 모양의 가짜 검토 결과(#218). job-shell 가짜 모드({@code fake_analysis.py})와 같은 규칙으로,
     * 근거는 요청의 첫 표 카드 셀과 첫 허용 문서에서만 골라 research의 근거 확인을 통과한다.
     */
    static Map<String, Object> fakeAnalysisResult(AnalysisRequest request) {
        String asOf = request.asOfDate().toString();
        List<Map<String, Object>> evidence = new ArrayList<>();
        List<Map<String, Object>> facts = new ArrayList<>();
        List<Map<String, Object>> findings = new ArrayList<>();
        request.canvas().cards().stream()
                .filter(c -> "table".equals(c.get("kind")) && c.get("tableId") instanceof String id && !id.isBlank()
                        && c.get("rows") instanceof List<?> r && !r.isEmpty()
                        && c.get("cols") instanceof List<?> k && !k.isEmpty())
                .findFirst()
                .ifPresent(table -> {
                    String cite = "[" + table.get("tableId") + "#r" + ((List<?>) table.get("rows")).getFirst()
                            + "c" + ((List<?>) table.get("cols")).getFirst() + "]";
                    evidence.add(Map.of("cite", cite, "label", "캔버스 표 카드의 첫 셀", "source", "공시",
                            "publishedDate", asOf, "fit", "가짜 근거", "ok", true));
                    facts.add(Map.of("text", "캔버스 표 카드의 첫 셀(가짜 사실)", "cite", cite, "publishedDate", asOf));
                    findings.add(Map.of("cardId", String.valueOf(table.get("id")), "level", "warn",
                            "text", "가짜 지적입니다.", "ref", "c1"));
                });
        if (!request.allowedDocuments().isEmpty()) {
            AllowedDocument doc = request.allowedDocuments().getFirst();
            evidence.add(Map.of("cite", "[doc:" + doc.documentVersionId() + "]", "label", "허용 문서", "source", "문서",
                    "publishedDate", doc.publishedDate().toString(), "fit", "가짜 근거", "ok", true));
        }
        List<Map<String, Object>> skipped = request.canvas().cards().stream()
                .filter(c -> "dash".equals(c.get("kind")))
                .map(c -> Map.<String, Object>of("cardId", String.valueOf(c.get("id")), "reason", "DASH_NOT_SUPPORTED"))
                .toList();
        List<String> warnings = new ArrayList<>(List.of(FAKE_NOTICE));
        if (request.dataVersion() == null) {
            warnings.add("재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다.");
        }
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("skippedCards", skipped);
        meta.put("droppedCites", 0);
        meta.put("blankedTexts", List.of());
        meta.put("dataVersionId", request.dataVersion() == null ? null : request.dataVersion().id());
        meta.put("warnings", warnings);
        return Map.of(
                "schemaVersion", 1,
                "review", Map.of(
                        "overall", Map.of("verdict", "보통", "text", FAKE_NOTICE),
                        "memos", List.of(),
                        "claims", List.of(Map.of("id", "c1", "text", "가짜 주장", "from", "사용자 주장",
                                "source", "사용자 주장", "tags", List.of(),
                                "verdict", evidence.isEmpty() ? "부족" : "충분", "evidence", evidence)),
                        "findings", findings,
                        "insights", List.of(Map.of("id", "moves", "title", "가짜 인사이트", "facts", facts, "ai", "")),
                        "note", "## 가짜 검토\n\n" + FAKE_NOTICE),
                "meta", meta);
    }

    /**
     * 계약(ai-contract 2.14 {@code PREDICTION}) 모양의 가짜 질문 결과(#219). job-shell 가짜 모드({@code fake_analysis.py})와
     * 같은 규칙으로, 질문 근거는 고른 주장의 근거에서만, 가정은 발행일이 있는 첫 근거로 만들어 research의 근거 확인을 통과한다.
     */
    static Map<String, Object> fakePredictionResult(PredictionRequest request) {
        List<Map<String, Object>> questions = new ArrayList<>();
        List<Map<String, Object>> assumptions = new ArrayList<>();
        if (request.review().get("claims") instanceof List<?> claims) {
            for (Object c : claims) {
                if (!(c instanceof Map<?, ?> claim) || !(claim.get("evidence") instanceof List<?> evidence)) {
                    continue;
                }
                List<String> cites = evidence.stream()
                        .filter(e -> e instanceof Map<?, ?> m && m.get("cite") instanceof String)
                        .map(e -> (String) ((Map<?, ?>) e).get("cite"))
                        .toList();
                if (cites.isEmpty()) {
                    continue;
                }
                Map<String, Object> question = new LinkedHashMap<>();
                question.put("topic", "가짜 주제");
                question.put("tags", claim.get("tags") instanceof List<?> tags ? tags : List.of());
                question.put("level", questions.isEmpty() ? "높음" : "보통");
                question.put("q", "가짜 질문: " + (claim.get("text") != null ? claim.get("text") : claim.get("id")));
                question.put("why", FAKE_NOTICE);
                question.put("cite", cites);
                questions.add(question);
                if (assumptions.isEmpty()) {
                    evidence.stream()
                            .filter(e -> e instanceof Map<?, ?> m && m.get("cite") instanceof String
                                    && m.get("publishedDate") instanceof String)
                            .map(e -> (Map<?, ?>) e)
                            .findFirst()
                            .ifPresent(e -> assumptions.add(Map.of("tag", "fake", "name", "가짜 가정", "value", 0,
                                    "cite", e.get("cite"), "period", "가짜", "publishedDate", e.get("publishedDate"))));
                }
            }
        }
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("droppedCites", 0);
        meta.put("blankedTexts", List.of());
        meta.put("warnings", List.of(FAKE_NOTICE));
        meta.put("dataVersionId", request.dataVersion() == null ? null : request.dataVersion().id());
        return Map.of("schemaVersion", 1, "questions", questions, "assumptions", assumptions, "meta", meta);
    }

    /** 최근 {@link #MAX_TRACKED_JOBS}개만 남기는 스레드 안전 맵. 스텁을 오래 띄워도 메모리가 계속 늘지 않게 한다. */
    private static <V> Map<String, V> boundedMap() {
        return Collections.synchronizedMap(new LinkedHashMap<>() {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, V> eldest) {
                return size() > MAX_TRACKED_JOBS;
            }
        });
    }

    /**
     * 계약(docs/ai/agent-claim.md 7.3) 모양의 가짜 주장 결과(#498). job-shell 가짜 모드({@code fake_claim_result})와 같은 규칙으로,
     * 주장 문장은 사용자 입력을 그대로 쓰고 뒷받침은 고른 표 카드의 첫 셀 하나만 근거로 단다. 그래서 research의 근거 확인을 통과한다.
     */
    private static Map<String, Object> fakeClaimResult(ClaimRequest request) {
        Map<String, Map<String, Object>> cards = new LinkedHashMap<>();
        for (Map<String, Object> card : request.canvas().cards()) {
            if (card.get("id") instanceof String id) {
                cards.put(id, card);
            }
        }
        List<Map<String, Object>> support = new ArrayList<>();
        List<Map<String, Object>> cites = new ArrayList<>();
        request.selectedCardIds().stream().map(cards::get)
                .filter(c -> c != null && "table".equals(c.get("kind")) && c.get("tableId") instanceof String t && !t.isBlank()
                        && c.get("rows") instanceof List<?> r && !r.isEmpty() && c.get("cols") instanceof List<?> k && !k.isEmpty())
                .findFirst()
                .ifPresent(table -> {
                    String cite = "[" + table.get("tableId") + "#r" + ((List<?>) table.get("rows")).getFirst()
                            + "c" + ((List<?>) table.get("cols")).getFirst() + "]";
                    support.add(Map.of("text", "고른 표 카드의 첫 셀(가짜 사실)", "cites", List.of(cite)));
                    cites.add(Map.of("cite", cite, "cardId", table.get("id"), "label", "고른 표 카드의 첫 셀",
                            "source", "공시", "publishedDate", request.asOfDate().toString()));
                });
        Map<String, Object> claim = new LinkedHashMap<>();
        claim.put("statement", request.userPrompt());
        claim.put("support", support);
        claim.put("against", List.of());
        claim.put("gaps", List.of(FAKE_NOTICE));
        claim.put("body", FAKE_NOTICE);
        claim.put("companies", List.of());
        claim.put("tags", List.of());
        claim.put("cites", cites);
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("usedCardIds", request.selectedCardIds().stream().filter(cards::containsKey).toList());
        meta.put("expandedSourceCardIds", List.of());
        meta.put("skippedCards", List.of());
        meta.put("warnings", List.of(FAKE_NOTICE));
        return Map.of("schemaVersion", 1, "claim", claim, "meta", meta);
    }
}
