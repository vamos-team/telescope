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
    /** 카드 구성 작업의 요청(#527). 규칙은 {@link #analysisByJobId}와 같다. */
    private final Map<String, CardPlanRequest> cardPlanByJobId = boundedMap();
    /** 평가 작업의 요청(#289). 규칙은 {@link #analysisByJobId}와 같다. */
    private final Map<String, EvaluationRequest> evaluationByJobId = boundedMap();
    /** 정리 작업의 요청(#630). 규칙은 {@link #analysisByJobId}와 같다. */
    private final Map<String, SummaryRequest> summaryByJobId = boundedMap();
    /** 애널리스트 Agent 작업의 요청(#657). 규칙은 {@link #analysisByJobId}와 같다. */
    private final Map<String, AnalystViewRequest> analystViewByJobId = boundedMap();
    private final Map<String, ReportRequest> reportByJobId = boundedMap();
    /** 둘러보기 연간 애널리스트 Agent 작업의 요청(#669). 규칙은 {@link #analysisByJobId}와 같다. */
    private final Map<String, AnalystInsightRequest> analystInsightByJobId = boundedMap();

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

    /** 카드 구성 작업을 시작한다(#527). 결과는 {@link #fakeCardPlanResult}로 만든다. */
    @Override
    public JobStartResponse startCardPlan(CardPlanRequest request) {
        JobStartResponse response = startJob("card-plan", request.cardPlanRunId());
        cardPlanByJobId.put(response.jobId(), request);
        return response;
    }

    /** 예측 평가 작업을 시작한다(#289). 결과는 {@link #fakeEvaluationResult}로 만든다. */
    @Override
    public JobStartResponse startEvaluation(EvaluationRequest request) {
        JobStartResponse response = startJob("evaluation", request.evaluationRunId());
        evaluationByJobId.put(response.jobId(), request);
        return response;
    }

    /** 정리 작업을 시작한다(#630). 결과는 {@link #fakeSummaryResult}로 만든다. */
    @Override
    public JobStartResponse startSummary(SummaryRequest request) {
        JobStartResponse response = startJob("summary", request.summaryRunId());
        summaryByJobId.put(response.jobId(), request);
        return response;
    }

    /** 보고서 생성 작업을 시작한다(#830). 결과는 {@link #fakeReportResult}로 만든다. */
    @Override
    public JobStartResponse startReport(ReportRequest request) {
        JobStartResponse response = startJob("report", request.reportRunId());
        reportByJobId.put(response.jobId(), request);
        return response;
    }

    /** 애널리스트 Agent 작업을 시작한다(#657). 결과는 {@link #fakeAnalystViewResult}로 만든다. */
    @Override
    public JobStartResponse startAnalystView(AnalystViewRequest request) {
        JobStartResponse response = startJob("analyst-view", request.analystViewRunId());
        analystViewByJobId.put(response.jobId(), request);
        return response;
    }

    /** 둘러보기 연간 애널리스트 Agent 작업을 시작한다(#669). 결과는 {@link #fakeAnalystInsightResult}로 만든다. */
    @Override
    public JobStartResponse startAnalystInsight(AnalystInsightRequest request) {
        JobStartResponse response = startJob("analyst-insight", request.analystInsightRunId());
        analystInsightByJobId.put(response.jobId(), request);
        return response;
    }

    @Override
    public JobStartResponse startPrediction(PredictionRequest request) {
        JobStartResponse response = startJob("prediction", request.predictionRunId());
        predictionByJobId.put(response.jobId(), request);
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
        CardPlanRequest cardPlan = cardPlanByJobId.get(jobId);
        EvaluationRequest evaluation = evaluationByJobId.get(jobId);
        SummaryRequest summary = summaryByJobId.get(jobId);
        AnalystViewRequest analystView = analystViewByJobId.get(jobId);
        AnalystInsightRequest analystInsight = analystInsightByJobId.get(jobId);
        ReportRequest report = reportByJobId.get(jobId);
        Object result = analysis != null ? fakeAnalysisResult(analysis)
                : prediction != null ? fakePredictionResult(prediction)
                : cardPlan != null ? fakeCardPlanResult(cardPlan)
                : evaluation != null ? fakeEvaluationResult(evaluation)
                : summary != null ? fakeSummaryResult(summary)
                : analystView != null ? fakeAnalystViewResult(analystView)
                : analystInsight != null ? fakeAnalystInsightResult(analystInsight)
                : report != null ? fakeReportResult(report) : fakeResult();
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

    /**
     * 계약(docs/ai/agent-evaluation.md 5장) 모양의 가짜 평가 결과(#289). job-shell 가짜 모드({@code fake_evaluation_result})와
     * 같은 규칙으로, 리포트·쟁점·가정 대조 없이 질문마다 빗나감 판정만 둔다. 그래서 research의 근거 확인을 그대로 통과한다.
     */
    static Map<String, Object> fakeEvaluationResult(EvaluationRequest request) {
        List<Map<String, Object>> matches = new ArrayList<>();
        if (request.prediction().get("questions") instanceof List<?> questions) {
            for (Object q : questions) {
                if (q instanceof Map<?, ?> question && question.get("id") instanceof String id) {
                    Map<String, Object> match = new LinkedHashMap<>();
                    match.put("questionId", id);
                    match.put("question", question.get("q") instanceof String text ? text : "");
                    match.put("issueId", null);
                    match.put("verdict", "off");
                    match.put("reason", FAKE_NOTICE);
                    matches.add(match);
                }
            }
        }
        Map<String, Object> target = new LinkedHashMap<>();
        target.put("quarter", request.window().quarter());
        target.put("label", request.window().quarter());
        target.put("from", request.window().from().toString());
        target.put("to", request.window().to().toString());
        target.put("asOfDate", request.asOfDate().toString());
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("warnings", List.of(FAKE_NOTICE));
        meta.put("blankedTexts", List.of());
        meta.put("droppedIds", 0);
        meta.put("reportsRead", 0);
        meta.put("pdfRead", 0);
        meta.put("dataVersionId", request.dataVersion() == null ? null : request.dataVersion().id());
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("schemaVersion", 1);
        result.put("target", target);
        result.put("issueBasis", null);
        result.put("summary", FAKE_NOTICE);
        result.put("reports", List.of());
        result.put("issues", List.of());
        result.put("matches", matches);
        result.put("missed", List.of());
        result.put("checks", List.of());
        result.put("precision", null);
        result.put("recall", null);
        result.put("meta", meta);
        return result;
    }

    /**
     * 계약 v3(요약 Agent AI 인사이트 #660, #718) 모양의 가짜 정리 결과. 인사이트는 늘 빈 목록이다. job-shell 가짜 모드({@code fake_summary_result})와 같은
     * 규칙으로, 뉴스·정리·애널리스트 Agent 카드는 건너뛰고 고른 표 카드마다 첫 셀 하나를 근거로 단 문장을 본문에 쓴다(발행일은
     * 기준 시점). 그래서 research의 cite 재확인을 통과한다. 주장 목록은 없다.
     */
    static Map<String, Object> fakeSummaryResult(SummaryRequest request) {
        Map<Object, Map<String, Object>> cards = new LinkedHashMap<>();
        request.canvas().cards().forEach(c -> cards.put(c.get("id"), c));
        List<Map<String, Object>> cites = new ArrayList<>();
        List<Map<String, Object>> skipped = new ArrayList<>();
        StringBuilder body = new StringBuilder();
        for (String id : request.selectedCardIds()) {
            Map<String, Object> card = cards.getOrDefault(id, Map.of());
            if ("summary".equals(card.get("kind"))) {
                skipped.add(Map.of("cardId", id, "reason", "SUMMARY_NOT_SUPPORTED"));
                continue;
            }
            if ("analyst_view".equals(card.get("kind"))) {
                skipped.add(Map.of("cardId", id, "reason", "ANALYST_VIEW_NOT_SUPPORTED"));
                continue;
            }
            if ("doc".equals(card.get("kind")) && String.valueOf(card.get("docId")).startsWith("news:")) {
                skipped.add(Map.of("cardId", id, "reason", "NEWS_NOT_SUPPORTED"));
                continue;
            }
            if (!"table".equals(card.get("kind")) || !(card.get("tableId") instanceof String tableId)
                    || !(card.get("rows") instanceof List<?> rows) || rows.isEmpty()
                    || !(card.get("cols") instanceof List<?> cols) || cols.isEmpty()) {
                continue;
            }
            String cite = "[" + tableId + "#r" + rows.get(0) + "c" + cols.get(0) + "]";
            String text = "고른 표 카드 " + (cites.size() + 1) + "의 첫 셀(가짜 요약)";
            cites.add(Map.of("cite", cite, "cardId", id, "label", "고른 표 카드의 첫 셀", "source", "공시",
                    "publishedDate", request.asOfDate().toString()));
            body.append(text).append(' ').append(cite).append(". ");
        }
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("title", "가짜 요약");
        summary.put("body", body.isEmpty() ? FAKE_NOTICE : body.toString().strip());
        summary.put("cites", cites);
        summary.put("charts", List.of());
        summary.put("insights", List.of());
        summary.put("companies", List.of());
        summary.put("tags", List.of());
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("usedCardIds", cites.stream().map(c -> c.get("cardId")).toList());
        meta.put("expandedSourceCardIds", List.of());
        meta.put("skippedCards", skipped);
        meta.put("droppedCites", 0);
        meta.put("blankedSentences", 0);
        meta.put("blankedInsights", 0);
        meta.put("opinionLines", 0);
        meta.put("droppedCharts", 0);
        meta.put("dataVersionId", request.dataVersion() == null ? null : request.dataVersion().id());
        meta.put("promptHash", "fake");
        meta.put("warnings", List.of(FAKE_NOTICE));
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("schemaVersion", 3);
        result.put("summary", summary);
        result.put("meta", meta);
        return result;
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
     * 계약(docs/backend/card-plan.md 7.2) 모양의 가짜 카드 구성 결과(#527). job-shell 가짜 모드({@code fake_card_plan_result})와
     * 같은 규칙으로, 캔버스에 있는 첫 표 카드를 같은 표로 한 장 제안한다(판이 있을 때만). 없으면 빈 배치안과 이유를 준다.
     */
    private static Map<String, Object> fakeCardPlanResult(CardPlanRequest request) {
        Map<String, Object> table = request.dataVersion() == null ? null : request.canvas().cards().stream()
                .filter(c -> "table".equals(c.get("kind")) && c.get("tableId") instanceof String t && !t.isBlank()
                        && c.get("rows") instanceof List<?> r && !r.isEmpty() && c.get("cols") instanceof List<?> k && !k.isEmpty())
                .findFirst().orElse(null);
        if (table == null) {
            return Map.of("cards", List.of(), "links", List.of(),
                    "meta", Map.of("warnings", List.of(FAKE_NOTICE, "캔버스에 표 카드가 없어 제안할 표를 찾지 못했습니다.")));
        }
        Map<String, Object> card = new LinkedHashMap<>();
        card.put("key", "p1");
        card.put("kind", "table");
        card.put("tableId", table.get("tableId"));
        card.put("rows", table.get("rows"));
        card.put("cols", table.get("cols"));
        card.put("reason", "캔버스에 있는 표와 같은 표(가짜 제안)");
        return Map.of("cards", List.of(card), "links", List.of(), "meta", Map.of("warnings", List.of(FAKE_NOTICE)));
    }

    /**
     * 계약(ai-contract 2.21 가짜 모드) 모양의 가짜 보고서(#830). job-shell 가짜 모드({@code fake_report_result})와 같은 규칙으로,
     * 첫 메모 첫 줄을 제목으로 한 글 블록 하나만 담고 참고 의견은 싣지 않는다. 묶음 카드는 모두 바탕 묶음에만 둔다.
     */
    static Map<String, Object> fakeReportResult(ReportRequest request) {
        Map<Object, Map<String, Object>> cards = new LinkedHashMap<>();
        request.canvas().cards().forEach(c -> cards.put(c.get("id"), c));
        List<String> memoIds = request.bundleCardIds().stream()
                .filter(id -> "memo".equals(cards.getOrDefault(id, Map.of()).get("kind"))).toList();
        String firstLine = memoIds.isEmpty() ? "" : String.valueOf(cards.get(memoIds.get(0)).getOrDefault("text", ""))
                .lines().map(String::strip).filter(l -> !l.isEmpty()).findFirst().orElse("");
        Map<String, Object> report = new LinkedHashMap<>();
        report.put("title", firstLine.isEmpty() ? request.bundleName() : firstLine);
        report.put("lead", FAKE_NOTICE);
        report.put("bundle", Map.of("name", request.bundleName(), "cardIds", request.bundleCardIds(),
                "memoCardIds", memoIds));
        report.put("quarter", request.canvas().quarter());
        report.put("asOfDate", request.asOfDate().toString());
        report.put("sections", List.of(Map.of("heading", "가짜 보고서",
                "blocks", List.of(Map.of("id", "b1", "type", "text", "text", FAKE_NOTICE)))));
        report.put("notes", List.of());
        report.put("opinions", List.of());
        report.put("opinionsSkippedReason", FAKE_NOTICE);
        report.put("aiCards", List.of());
        report.put("appendix", List.of());
        report.put("basis", request.bundleCardIds().stream().map(id -> {
            Map<String, Object> b = new LinkedHashMap<>();
            b.put("cardId", id);
            b.put("kind", cards.getOrDefault(id, Map.of()).get("kind"));
            b.put("label", id);
            b.put("usedInBody", false);
            return b;
        }).toList());
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("schemaVersion", 1);
        result.put("report", report);
        result.put("meta", Map.of("warnings", List.of(FAKE_NOTICE), "resubmits", 0, "toolCalls", 0, "forced", false));
        return result;
    }

    /**
     * 계약(ai-contract 2.19) 모양의 가짜 애널리스트 Agent 결과 결과(#657). job-shell 가짜 모드({@code fake_analyst_view_result})와 같은
     * 규칙으로, 투자의견·목표가 방향은 중립(확률 균등), 현재 주가는 없고, 요약은 고른 카드 중 허용 문서에 있는 첫 문서 카드(뉴스
     * 제외)를 근거로 단 한 문장이다. 그 문서의 발행일이 기준 시점 이하라 research의 cite 재확인을 통과한다.
     */
    static Map<String, Object> fakeAnalystViewResult(AnalystViewRequest request) {
        Map<Object, Map<String, Object>> cards = new LinkedHashMap<>();
        request.canvas().cards().forEach(c -> cards.put(c.get("id"), c));
        Map<String, AllowedDocument> documents = new LinkedHashMap<>();
        request.allowedDocuments().forEach(d -> documents.putIfAbsent(d.documentId(), d));
        List<Map<String, Object>> cites = new ArrayList<>();
        List<Map<String, Object>> skipped = new ArrayList<>();
        for (String id : request.selectedCardIds()) {
            Map<String, Object> card = cards.getOrDefault(id, Map.of());
            String docId = String.valueOf(card.get("docId"));
            if ("analyst_view".equals(card.get("kind"))) {
                skipped.add(Map.of("cardId", id, "reason", "ANALYST_VIEW_NOT_SUPPORTED"));
            } else if ("doc".equals(card.get("kind")) && !docId.startsWith("news:") && documents.containsKey(docId)
                    && cites.isEmpty()) {
                AllowedDocument doc = documents.get(docId);
                cites.add(Map.of("cite", "[doc:" + doc.documentVersionId() + "]", "cardId", id,
                        "publishedDate", String.valueOf(doc.publishedDate())));
            }
        }
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("title", "가짜 애널리스트 Agent 결과");
        summary.put("body", cites.isEmpty() ? FAKE_NOTICE
                : "고른 문서 카드를 근거로 쓴 가짜 요약입니다. " + FAKE_NOTICE + " " + cites.get(0).get("cite"));
        summary.put("cites", cites);
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("model", Map.of("name", "fake"));
        meta.put("missingInputs", List.of("주가"));
        meta.put("warnings", List.of(FAKE_NOTICE));
        meta.put("skippedCards", skipped);
        meta.put("usedCardIds", cites.stream().map(c -> c.get("cardId")).toList());
        double third = 1.0 / 3;
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("schemaVersion", 1);
        result.put("company", request.company());
        result.put("opinion", Map.of("label", "HOLD", "probs", Map.of("BUY", third, "HOLD", third, "SELL", third)));
        result.put("targetDirection", Map.of("label", "KEEP", "probs", Map.of("UP", third, "KEEP", third, "DOWN", third)));
        result.put("currentPrice", null);
        result.put("agenda", List.of());
        result.put("evidenceTypes", List.of());
        result.put("summary", summary);
        result.put("evidenceCardIds", cites.stream().map(c -> c.get("cardId")).toList());
        result.put("meta", meta);
        return result;
    }

    /**
     * 계약(ai-contract 2.20) 모양의 가짜 둘러보기 연간 애널리스트 Agent 결과(#669). job-shell 가짜 모드
     * ({@code fake_analyst_insight_result})와 같은 규칙으로, 중립 투자의견·방향, 현재 주가 없음, 첫 허용 문서를 근거로 단 한 문장
     * 요약이다. 근거 표 셀은 없다.
     */
    static Map<String, Object> fakeAnalystInsightResult(AnalystInsightRequest request) {
        List<Map<String, Object>> cites = new ArrayList<>();
        if (!request.allowedDocuments().isEmpty()) {
            AllowedDocument doc = request.allowedDocuments().get(0);
            cites.add(Map.of("cite", "[doc:" + doc.documentVersionId() + "]", "publishedDate",
                    String.valueOf(doc.publishedDate())));
        }
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("title", "가짜 애널리스트 Agent 결과");
        summary.put("body", cites.isEmpty() ? FAKE_NOTICE
                : "허용 문서를 근거로 쓴 가짜 요약입니다. " + FAKE_NOTICE + " " + cites.get(0).get("cite"));
        summary.put("cites", cites);
        double third = 1.0 / 3;
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("schemaVersion", 1);
        result.put("company", request.company());
        result.put("year", request.year());
        result.put("opinion", Map.of("label", "HOLD", "probs", Map.of("BUY", third, "HOLD", third, "SELL", third)));
        result.put("targetDirection", Map.of("label", "KEEP", "probs", Map.of("UP", third, "KEEP", third, "DOWN", third)));
        result.put("currentPrice", null);
        result.put("agenda", List.of());
        result.put("evidenceTypes", List.of());
        result.put("summary", summary);
        result.put("evidenceTables", List.of());
        result.put("meta", Map.of("model", Map.of("name", "fake"), "missingInputs", List.of("주가"),
                "warnings", List.of(FAKE_NOTICE)));
        return result;
    }
}
