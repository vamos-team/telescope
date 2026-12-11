package com.telescope.research.summary.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.service.JpaCompanyCatalog;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.CardPlanRequest;
import com.telescope.research.infra.python.DataSyncRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.EvaluationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.infra.python.SummaryRequest;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
import com.telescope.research.job.service.JobTransports;
import com.telescope.research.summary.dto.SummaryResponse;
import com.telescope.research.summary.dto.SummaryStartRequest;
import com.telescope.research.summary.dto.SummaryStartResponse;
import com.telescope.research.summary.entity.SummaryRun;
import com.telescope.research.summary.repository.SummaryRunRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * 정리(#630): 시작 순서(입력 확인 → 권한 → 캔버스 상태 → 기준 시점·허용 문서 → 실행·작업 저장 → ai 시작),
 * 결과의 cite 재확인 저장, 근거 카드 스냅샷, 목록·조회 권한. 실제 PostgreSQL에 커밋되는 상태로 확인한다.
 */
@DataJpaTest(properties = "app.job.result-save-max-attempts=2")
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class, SummaryService.class, SummaryResultHandler.class,
        JobService.class, JobTransports.class, SummaryServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class SummaryServiceTest {

    private static final AtomicLong IDS = new AtomicLong(29000);
    private static final String T1_CELL = "[20260318000532:D320000#r5c0]";
    private static final String T2_CELL = "[20260319000111:D320000#r5c0]";
    private static final String T3_CELL = "[20260320000999:D320000#r1c0]";

    @Autowired SummaryService summaryService;
    @Autowired SummaryRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JobService jobService;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;

    Long canvasId;
    Long owner;
    Long editor;
    Long viewer;

    @BeforeEach
    void setUp() {
        canvasId = IDS.incrementAndGet();
        owner = IDS.incrementAndGet();
        editor = IDS.incrementAndGet();
        viewer = IDS.incrementAndGet();
        canvas.reset("2026년 1분기", List.of(
                card("t1", "table", "tableId", "20260318000532:D320000", "rows", List.of(5, 6), "cols", List.of(0, 1),
                        "edits", Map.of("5,0", 600.0), "vcol", 0, "memo", "감가상각비", "createdSource", "web"),
                card("t2", "table", "tableId", "20260319000111:D320000", "rows", List.of(5), "cols", List.of(0)),
                card("c1", "compare", "sources", List.of("t2")),
                card("t3", "table", "tableId", "20260320000999:D320000", "rows", List.of(1), "cols", List.of(0)),
                card("m1", "memo", "text", "예산 검토용"),
                card("d1", "doc", "docId", "17"),     // 허용 문서 17(버전 41)
                card("d2", "doc", "docId", "18"),     // 허용 문서 18(버전 42), 고르지 않음
                // 기준 시점(2026-03-31) 뒤 접수 표. 캔버스 분기를 앞으로 되돌리면(#616) 캔버스에 남아 있을 수 있다
                card("t5", "table", "tableId", "20260415000777:D320000", "rows", List.of(1), "cols", List.of(0))),
                List.of(link("t1", "c1", "비교"), link("c1", "t2", null), link("t1", "t3", "고르지 않은 카드")));
        canvas.roles.put(owner, "owner");
        canvas.roles.put(editor, "edit");
        canvas.roles.put(viewer, "view");
        ai.reset();
        Mockito.reset(documentService, dataSyncService);
        when(documentService.analysisDocuments(any(), any(), any())).thenReturn(
                List.of(new AnalysisDocument(17L, 41L, "SKT", LocalDate.of(2026, 2, 10), null),
                        new AnalysisDocument(18L, 42L, "KT", LocalDate.of(2026, 2, 11), null)));
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
    }

    private SummaryStartRequest request(String instruction, String... cards) {
        return new SummaryStartRequest(canvasId, List.of(cards), instruction);
    }

    private SummaryStartResponse start() {
        return summaryService.start(editor, request("세 줄로", "t1", "c1", "m1", "d1"), "web");
    }

    @Test
    void 편집_권한자가_시작하면_서버가_기준_시점과_범위를_정해_저장하고_ai에_보낸다() {
        SummaryStartResponse response = summaryService.start(editor,
                request("  SKT 감가상각비 흐름을 세 줄로  ", "t1", "c1"), "stela");

        SummaryRun run = runRepository.findById(response.summaryId()).orElseThrow();
        assertThat(run.getJobId()).isEqualTo(response.jobId());
        assertThat(run.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));  // 캔버스 분기 끝
        assertThat(run.getInstruction()).isNull();  // 지시는 받지 않는다(#660, #663)
        assertThat(run.getSelectedCardIds()).contains("t1").contains("c1");
        assertThat(run.getAllowedDocuments()).contains("41").contains("\"documentId\": \"17\"")
                .contains("\"publishedDate\": \"2026-02-10\"");  // 카드 구성과 같은 모양
        assertThat(run.getRequestedBy()).isEqualTo(editor);
        assertThat(run.getCreatedSource()).isEqualTo("stela");
        assertThat(run.getCanvasLastSeq()).isEqualTo(120L);
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getJobType()).isEqualTo(JobType.SUMMARY);
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        SummaryRequest sent = ai.started;
        assertThat(sent.summaryRunId()).isEqualTo(run.getId().toString());
        assertThat(sent.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(sent.instruction()).isNull();
        assertThat(sent.selectedCardIds()).containsExactly("t1", "c1");
        assertThat(sent.allowedDocuments()).extracting(d -> d.documentVersionId()).containsExactly("41", "42");  // 허용 문서는 캔버스 전체 규칙(분석과 같음)
        assertThat(sent.canvas().cards()).hasSize(8);  // 비교 카드의 원본 표와 연결을 agent가 찾는다
        assertThat(sent.dataVersion()).isNull();
    }

    @Test
    void 보기_권한이면_K002_권한이_없으면_K001이고_아무것도_만들지_않는다() {
        assertThatThrownBy(() -> summaryService.start(viewer, request("지시", "t1"), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> summaryService.start(IDS.incrementAndGet(), request("지시", "t1"), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThat(ai.started).isNull();
        assertThat(runRepository.findByCanvasIdOrderByIdDesc(canvasId)).isEmpty();
    }

    @Test
    void 고른_카드가_없거나_많거나_중복되거나_캔버스에_없으면_계약_문구로_C001() {
        List<String> many = java.util.stream.IntStream.rangeClosed(0, SummaryStartRequest.CARDS_MAX)
                .mapToObj(i -> "c" + i).toList();
        Map<SummaryStartRequest, String> bad = new LinkedHashMap<>();
        bad.put(request("지시"), "요약할 근거 카드를 하나 이상 골라 주세요.");
        bad.put(new SummaryStartRequest(canvasId, many, "지시"), "한 번에 고를 수 있는 카드는 최대 50개입니다.");
        bad.put(request("지시", "t1", "t1"), "같은 카드를 두 번 고를 수 없습니다.");
        bad.put(request("지시", "t1", "gone"), "고른 카드가 캔버스에 없습니다. 캔버스를 새로 고친 뒤 다시 골라 주세요.");
        bad.forEach((req, message) -> assertThatThrownBy(() -> summaryService.start(editor, req, "web"))
                .isInstanceOf(BusinessException.class)
                .hasMessage(message)
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT));
        assertThat(ai.started).isNull();
    }

    @Test
    void 지시는_받지_않는다_예전_클라이언트가_보내도_무시하고_비거나_길어도_거절하지_않는다() {
        for (String instruction : new String[]{null, "   ", "가".repeat(3000), "세 줄로"}) {
            SummaryStartResponse response = summaryService.start(editor, request(instruction, "t1"), "web");
            assertThat(ai.started.instruction()).isNull();
            assertThat(runRepository.findById(response.summaryId()).orElseThrow().getInstruction()).isNull();
        }
    }

    @Test
    void ai_응답을_못_받으면_대기로_두고_다음_조회_때_같은_요청을_다시_보낸다() {
        ai.startError = new AiCallFailedException("응답 없음");
        SummaryStartResponse response = start();
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);
        SummaryRequest first = ai.started;

        ai.startError = null;
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.RUNNING);
        assertThat(ai.started).isEqualTo(first);
    }

    @Test
    void 끝나면_범위와_발행일로_cite와_차트를_다시_확인해_저장하고_근거_카드_스냅샷을_돌려준다() {
        SummaryStartResponse response = start();
        ai.status = succeededWith("SKT 감가상각비 정리", List.of(
                        chart("ch1", "SKT", List.of(2), "2026-03-18"),     // 주장 2가 1로 당겨진다
                        chart("ch2", "SKT", List.of(1), "2026-03-18")),    // 이어진 주장이 빠져 뺀다
                
                List.of(claim("SKT 감가상각비가 줄었다", T1_CELL, T3_CELL),   // 고르지 않은 카드 cite만 빠진다
                        claim("고르지 않은 카드만 근거", T3_CELL),               // cite를 모두 잃어 빠진다
                        claim("KT와 견줬다", T2_CELL),                          // 비교 카드의 원본 표는 범위 안
                        claim("문서 근거", "[doc:41]")),
                "감가상각비가 줄었다 " + T1_CELL + ". 문서 " + "[doc:41].",
                List.of(cite(T1_CELL, "t1", "2026-03-18"), cite(T2_CELL, "t2", "2026-03-19"),
                        cite(T3_CELL, "t3", "2026-03-20"), cite("[doc:41]", "d1", "2026-02-10"),  // 고른 문서 카드
                        cite("[doc:42]", "d2", "2026-02-11"),                                  // 허용 문서지만 고르지 않음
                        cite("[doc:99]", null, "2026-02-10"),                                  // 허용 문서 아님
                        cite("[20260318000532:D320000#r6c1]", "t1", "2026-04-02")),            // 기준 시점 뒤
                Map.of("usedCardIds", List.of("t1", "c1"), "expandedSourceCardIds", List.of("t2"),
                        "skippedCards", List.of(Map.of("cardId", "m1", "reason", "MEMO_ONLY")), "warnings", List.of()));

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        SummaryResponse shown = summaryService.get(viewer, response.summaryId());
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.droppedCiteCount()).isEqualTo(6);  // 근거 목록 4 + 주장 cite 2
        assertThat(shown.droppedChartCount()).isEqualTo(1);
        assertThat(shown.createdSource()).isEqualTo("web");
        Map<?, ?> summary = (Map<?, ?>) ((Map<?, ?>) shown.result()).get("summary");
        assertThat(((List<?>) summary.get("claims")).stream().map(c -> (Object) ((Map<?, ?>) c).get("text")).toList())
                .containsExactly("SKT 감가상각비가 줄었다", "KT와 견줬다", "문서 근거");
        assertThat(((Map<?, ?>) ((List<?>) summary.get("claims")).get(0)).get("cites")).isEqualTo(List.of(T1_CELL));
        assertThat((List<?>) summary.get("charts")).singleElement().satisfies(c -> {
            assertThat(((Map<?, ?>) c).get("key")).isEqualTo("ch1");
            assertThat(((Map<?, ?>) c).get("claimIndexes")).isEqualTo(List.of(1));
        });
        assertThat(((List<?>) summary.get("cites")).stream().map(c -> (Object) ((Map<?, ?>) c).get("cite")).toList())
                .containsExactlyInAnyOrder(T1_CELL, T2_CELL, "[doc:41]");

        // 고른 카드 + 비교 카드의 원본 표. 위치·만든 곳·보는 기간은 싣지 않고, 메모 카드는 text, 다른 카드는 카드 메모를 싣는다
        assertThat(shown.evidenceCards()).extracting(c -> c.get("id")).containsExactly("t1", "c1", "m1", "d1", "t2");
        assertThat(shown.evidenceCards().get(0)).containsExactlyEntriesOf(ordered("id", "t1", "kind", "table",
                "tableId", "20260318000532:D320000", "rows", List.of(5, 6), "cols", List.of(0, 1),
                "edits", Map.of("5,0", 600.0), "memo", "감가상각비"));
        assertThat(shown.evidenceCards().get(1)).containsExactlyEntriesOf(ordered("id", "c1", "kind", "compare",
                "sources", List.of("t2")));
        assertThat(shown.evidenceCards().get(2)).containsExactlyEntriesOf(ordered("id", "m1", "kind", "memo",
                "text", "예산 검토용"));
        // 양 끝이 모두 근거 범위인 연결만. 고르지 않은 t3로 가는 선은 뺀다
        assertThat(shown.evidenceLinks()).containsExactly(ordered("source", "t1", "target", "c1", "memo", "비교"),
                ordered("source", "c1", "target", "t2", "memo", null));

        assertThat(summaryService.list(viewer, canvasId)).singleElement().satisfies(s -> {
            assertThat(s.instruction()).isNull();
            assertThat(s.title()).isEqualTo("SKT 감가상각비 정리");
            assertThat(s.selectedCardIds()).containsExactly("t1", "c1", "m1", "d1");
            assertThat(s.status()).isEqualTo(JobStatus.SUCCEEDED);
        });
    }

    @Test
    void 문서_카드를_고르지_않았으면_허용_문서의_cite도_빼고_문서_카드가_아닌_cardId도_뺀다() {
        SummaryStartResponse tableOnly = summaryService.start(editor, request("표만", "t1"), "web");
        ai.status = succeeded(List.of(claim("표 근거", T1_CELL), claim("문서만 근거", "[doc:41]")),
                "표 근거 " + T1_CELL + ".",
                List.of(cite(T1_CELL, "t1", "2026-03-18"), cite("[doc:41]", "d1", "2026-02-10")), Map.of());
        assertThat(jobService.getJob(tableOnly.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        Map<?, ?> summary = (Map<?, ?>) ((Map<?, ?>) summaryService.get(viewer, tableOnly.summaryId()).result()).get("summary");
        assertThat(((List<?>) summary.get("claims")).stream().map(c -> (Object) ((Map<?, ?>) c).get("text")).toList())
                .containsExactly("표 근거");
        assertThat(((List<?>) summary.get("cites")).stream().map(c -> (Object) ((Map<?, ?>) c).get("cite")).toList())
                .containsExactly(T1_CELL);

        // 문서 카드를 골랐어도 cite의 cardId가 그 문서 카드가 아니면 뺀다(근거 카드 링크가 엉뚱한 카드로 가지 않게)
        SummaryStartResponse wrongCard = summaryService.start(editor, request("문서", "t1", "d1"), "web");
        ai.status = succeeded(List.of(claim("표 근거", T1_CELL), claim("문서 근거", "[doc:41]")),
                "표 근거 " + T1_CELL + ".",
                List.of(cite(T1_CELL, "t1", "2026-03-18"), cite("[doc:41]", "t1", "2026-02-10")), Map.of());
        assertThat(jobService.getJob(wrongCard.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(summaryService.get(viewer, wrongCard.summaryId()).droppedCiteCount()).isEqualTo(2);  // 근거 목록 1 + 주장 cite 1
    }

    @Test
    void 표_cite는_워커가_보낸_발행일과_상관없이_tableId_접수일이_기준_시점_뒤면_뺀다() {
        String late = "[20260415000777:D320000#r1c0]";
        SummaryStartResponse response = summaryService.start(editor, request("뒤 접수 표", "t1", "t5"), "web");
        ai.status = succeeded(List.of(claim("앞 표", T1_CELL), claim("뒤 접수 표", late)),
                "앞 표 " + T1_CELL + ".",
                List.of(cite(T1_CELL, "t1", "2026-03-18"), cite(late, "t5", "2026-03-20")), Map.of());  // 워커가 발행일을 잘못 보냄
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        SummaryResponse shown = summaryService.get(viewer, response.summaryId());
        Map<?, ?> summary = (Map<?, ?>) ((Map<?, ?>) shown.result()).get("summary");
        assertThat(((List<?>) summary.get("claims")).stream().map(c -> (Object) ((Map<?, ?>) c).get("text")).toList())
                .containsExactly("앞 표");
        assertThat(((List<?>) summary.get("cites")).stream().map(c -> (Object) ((Map<?, ?>) c).get("cite")).toList())
                .containsExactly(T1_CELL);
        assertThat(shown.droppedCiteCount()).isEqualTo(2);  // 근거 목록 1 + 주장 cite 1
        assertThat(SummaryResultHandler.tableFiledOnOrBefore("[doc:41]", LocalDate.of(2026, 3, 31))).isTrue();
        assertThat(SummaryResultHandler.tableFiledOnOrBefore("SKT_2026Q1_is#r1c0", LocalDate.of(2026, 3, 31))).isTrue();
    }

    @Test
    void 본문에_범위_밖_cite가_남았거나_워커가_범위_밖_카드를_썼으면_완료하지_않는다() {
        SummaryStartResponse bodyOut = start();
        ai.status = succeeded(List.of(claim("주장", T1_CELL)), "고르지 않은 카드 " + T3_CELL + ".",
                List.of(cite(T1_CELL, "t1", "2026-03-18")), Map.of());
        assertThat(failsAfterRetries(bodyOut.jobId())).isTrue();
        assertThat(summaryService.get(viewer, bodyOut.summaryId()).result()).isNull();

        SummaryStartResponse usedOut = start();
        ai.status = succeeded(List.of(claim("주장", T1_CELL)), "본문 " + T1_CELL + ".",
                List.of(cite(T1_CELL, "t1", "2026-03-18")), Map.of("usedCardIds", List.of("t3")));
        assertThat(failsAfterRetries(usedOut.jobId())).isTrue();
    }

    @Test
    void 목록과_조회는_권한이_없으면_K001_없는_실행은_C002() {
        SummaryStartResponse response = summaryService.start(owner, request("지시", "t1"), "web");
        Long outsider = IDS.incrementAndGet();

        assertThatThrownBy(() -> summaryService.list(outsider, canvasId))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> summaryService.get(outsider, response.summaryId()))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> summaryService.get(viewer, 999_999_999L))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        SummaryResponse running = summaryService.get(viewer, response.summaryId());
        assertThat(running.result()).isNull();  // 끝나기 전에는 결과가 없다
        assertThat(running.droppedCiteCount()).isNull();
        assertThat(running.evidenceCards()).extracting(c -> c.get("id")).containsExactly("t1");  // 스냅샷은 시작 때부터 있다
        assertThat(summaryService.list(viewer, canvasId)).singleElement()
                .satisfies(s -> assertThat(s.title()).isNull());
    }

    @Test
    void 주장이_없는_결과_v2는_cite만_다시_확인하고_차트를_주장과_잇지_않는다() {
        SummaryStartResponse response = start();
        Map<String, Object> chart = chart("ch1", "SKT", List.of(), "2026-03-18");
        chart.remove("claimIndexes");
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("body", "감가상각비가 줄었다 " + T1_CELL + ".");
        summary.put("cites", List.of(cite(T1_CELL, "t1", "2026-03-18"), cite(T3_CELL, "t3", "2026-03-20")));
        summary.put("charts", List.of(chart));
        summary.put("companies", List.of("SKT"));
        ai.status = new JobStatusResponse("ext-s", AiJobStatus.SUCCEEDED,
                Map.of("schemaVersion", 2, "summary", summary, "meta", Map.of()), null);

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        SummaryResponse shown = summaryService.get(viewer, response.summaryId());
        Map<?, ?> saved = (Map<?, ?>) ((Map<?, ?>) shown.result()).get("summary");
        assertThat(saved.containsKey("claims")).isFalse();
        assertThat(saved.containsKey("insights")).isFalse();  // v2는 인사이트 칸을 만들지 않는다
        assertThat(((Map<?, ?>) ((Map<?, ?>) shown.result()).get("meta")).containsKey(SummaryResultHandler.DROPPED_INSIGHT_COUNT))
                .isFalse();
        assertThat((List<?>) saved.get("charts")).hasSize(1);  // 주장이 없어도 차트는 남는다
        assertThat(shown.droppedChartCount()).isZero();
        assertThat(shown.droppedCiteCount()).isEqualTo(1);     // 고르지 않은 t3 근거
        // 제목도 주장도 없으면 목록 제목은 "근거 요약"
        assertThat(summaryService.list(viewer, canvasId)).singleElement()
                .satisfies(item -> assertThat(item.title()).isEqualTo(SummaryService.UNTITLED));
    }

    @Test
    void 결과_v3의_인사이트는_근거가_모두_남은_항목만_남기고_뺀_수를_meta에_적는다() {
        SummaryStartResponse response = start();
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("body", "감가상각비가 줄었다 " + T1_CELL + ".");
        summary.put("cites", List.of(cite(T1_CELL, "t1", "2026-03-18"), cite(T3_CELL, "t3", "2026-03-20")));
        summary.put("charts", List.of());
        summary.put("insights", List.of(
                insight("in1", "감가상각 부담과 이익을 함께 볼 만하다 " + T1_CELL + ".", T1_CELL),         // 남음
                insight("in2", "고르지 않은 표와 엇갈린다 " + T3_CELL + ".", T3_CELL),                     // 범위 밖 근거
                insight("in3", "글에만 다른 근거가 있다 " + T1_CELL + " " + T2_CELL + ".", T1_CELL),     // 글 안 cite가 목록 밖
                insight("in4", "근거가 없는 해석이다.", null),                                             // cite 없음
                Map.of("key", "in5", "cites", List.of(T1_CELL))));                                        // 글 없음
        summary.put("companies", List.of("SKT"));
        ai.status = new JobStatusResponse("ext-s", AiJobStatus.SUCCEEDED,
                Map.of("schemaVersion", 3, "summary", summary, "meta", Map.of("blankedInsights", 0)), null);

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);  // 인사이트는 결과를 실패시키지 않는다
        SummaryResponse shown = summaryService.get(viewer, response.summaryId());
        Map<?, ?> result = (Map<?, ?>) shown.result();
        List<?> insights = (List<?>) ((Map<?, ?>) result.get("summary")).get("insights");
        assertThat(insights.stream().map(i -> String.valueOf(((Map<?, ?>) i).get("key"))).toList()).containsExactly("in1");
        Map<?, ?> meta = (Map<?, ?>) result.get("meta");
        assertThat(meta.get(SummaryResultHandler.DROPPED_INSIGHT_COUNT)).isEqualTo(4);
        assertThat(meta.get("blankedInsights")).isEqualTo(0);  // 워커가 쓴 칸은 그대로 둔다
        assertThat(shown.droppedCiteCount()).isEqualTo(1);     // 고르지 않은 t3 근거(인사이트 항목 수는 세지 않는다)
    }

    @Test
    void 결과_v3의_인사이트_칸이_없거나_목록이_아니면_빈_목록으로_둔다() {
        for (Object insights : java.util.Arrays.asList(null, "해석")) {
            SummaryStartResponse response = start();
            Map<String, Object> summary = new LinkedHashMap<>();
            summary.put("body", "감가상각비가 줄었다 " + T1_CELL + ".");
            summary.put("cites", List.of(cite(T1_CELL, "t1", "2026-03-18")));
            if (insights != null) {
                summary.put("insights", insights);
            }
            ai.status = new JobStatusResponse("ext-s", AiJobStatus.SUCCEEDED,
                    Map.of("schemaVersion", 3, "summary", summary), null);  // meta 없음

            assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
            Map<?, ?> result = (Map<?, ?>) summaryService.get(viewer, response.summaryId()).result();
            assertThat((List<?>) ((Map<?, ?>) result.get("summary")).get("insights")).isEmpty();
            assertThat(((Map<?, ?>) result.get("meta")).get(SummaryResultHandler.DROPPED_INSIGHT_COUNT))
                    .isEqualTo(insights == null ? 0 : 1);
        }
    }

    @Test
    void 뉴스_근거는_같은_기사의_고른_뉴스_카드일_때만_남는다() {
        String news = "[news:0123456789abcdef]";
        List<Map<String, Object>> cards = new java.util.ArrayList<>(canvas.cards);
        cards.add(card("n1", "doc", "docId", "news:0123456789abcdef"));
        cards.add(card("n2", "doc", "docId", "news:fedcba9876543210"));  // 고르지 않음
        canvas.cards = cards;
        SummaryStartResponse response = summaryService.start(editor, request(null, "t1", "n1"), "web");
        ai.status = succeeded(List.of(), "표 " + T1_CELL + ". 기사 " + news + ".",
                List.of(cite(T1_CELL, "t1", "2026-03-18"),
                        cite(news, "n1", "2026-03-02"),
                        cite("[news:fedcba9876543210]", "n2", "2026-03-02"),   // 고르지 않은 기사
                        cite(news, "t1", "2026-03-02"),                         // 그 기사를 담지 않은 카드
                        cite(news, null, "2026-03-02"),                         // 카드 없음
                        cite(news, "n1", "2026-04-02")),                        // 기준 시점 뒤
                Map.of());

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        SummaryResponse shown = summaryService.get(viewer, response.summaryId());
        Map<?, ?> summary = (Map<?, ?>) ((Map<?, ?>) shown.result()).get("summary");
        assertThat(((List<?>) summary.get("cites")).stream().map(c -> ((Map<?, ?>) c).get("cite") + "@" + ((Map<?, ?>) c).get("cardId")).toList())
                .containsExactlyInAnyOrder(T1_CELL + "@t1", news + "@n1");
        assertThat(shown.droppedCiteCount()).isEqualTo(4);

        // 본문에 범위 밖 뉴스 근거가 남으면 저장하지 않는다
        SummaryStartResponse bad = summaryService.start(editor, request(null, "t1", "n1"), "web");
        ai.status = succeeded(List.of(), "고르지 않은 기사 [news:fedcba9876543210].",
                List.of(cite("[news:fedcba9876543210]", "n2", "2026-03-02")), Map.of());
        assertThat(failsAfterRetries(bad.jobId())).isTrue();
    }

    /** 결과 저장 실패는 다음 조회에서 다시 시도하고 한도(테스트는 2번)에서 실패로 끝낸다. */
    private boolean failsAfterRetries(Long jobId) {
        JobStatus last = null;
        for (int i = 0; i < 5 && last != JobStatus.FAILED; i++) {
            last = jobService.getJob(jobId).status();
        }
        return last == JobStatus.FAILED;
    }

    private static JobStatusResponse succeeded(List<Map<String, Object>> claims, String body,
                                               List<Map<String, Object>> cites, Map<String, Object> meta) {
        return succeededWith(null, List.of(), claims, body, cites, meta);
    }

    private static JobStatusResponse succeededWith(String title, List<Map<String, Object>> charts,
                                                   List<Map<String, Object>> claims, String body,
                                                   List<Map<String, Object>> cites, Map<String, Object> meta) {
        Map<String, Object> summary = new LinkedHashMap<>();
        if (title != null) {
            summary.put("title", title);
        }
        summary.put("charts", charts);
        summary.put("companies", List.of("SKT", "KT"));
        summary.put("claims", claims);
        summary.put("body", body);
        summary.put("gaps", List.of("확인되지 않는 부분"));
        summary.put("cites", cites);
        return new JobStatusResponse("ext-s", AiJobStatus.SUCCEEDED,
                Map.of("schemaVersion", 1, "summary", summary, "meta", meta), null);
    }

    /** 결과 v3의 인사이트 항목(#718). {@code cite}가 {@code null}이면 cites가 빈 목록이다. */
    private static Map<String, Object> insight(String key, String text, String cite) {
        return Map.of("key", key, "text", text, "cites", cite == null ? List.of() : List.of(cite));
    }

    static Map<String, Object> chart(String key, String company, List<Integer> claimIndexes, String publishedDate) {
        Map<String, Object> point = new LinkedHashMap<>();
        point.put("value", 3524.0);
        point.put("publishedDate", publishedDate);
        Map<String, Object> spec = new LinkedHashMap<>();
        spec.put("kind", "perf_combo");
        spec.put("labels", List.of("2025Q4"));
        spec.put("series", List.of(Map.of("name", "영업이익", "points", List.of(point))));
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("key", key);
        c.put("claimIndexes", claimIndexes);
        c.put("args", Map.of("kind", "perf_combo", "company", company, "period", "q", "basis", "consolidated", "unit", "eok"));
        c.put("spec", spec);
        return c;
    }

    private static Map<String, Object> claim(String text, String... cites) {
        return Map.of("text", text, "cites", List.of(cites));
    }

    private static Map<String, Object> cite(String cite, String cardId, String publishedDate) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("cite", cite);
        c.put("cardId", cardId);
        c.put("publishedDate", publishedDate);
        return c;
    }

    private static Map<String, Object> card(String id, String kind, Object... fields) {
        Map<String, Object> c = ordered(fields);
        c.put("id", id);
        c.put("kind", kind);
        c.put("x", 10);
        c.put("y", 20);
        return c;
    }

    private static Map<String, Object> link(String source, String target, String memo) {
        Map<String, Object> l = new LinkedHashMap<>();
        l.put("id", source + "-" + target);
        l.put("source", source);
        l.put("target", target);
        l.put("memo", memo);
        return l;
    }

    private static Map<String, Object> ordered(Object... kv) {
        Map<String, Object> m = new LinkedHashMap<>();
        for (int i = 0; i < kv.length; i += 2) {
            m.put((String) kv[i], kv[i + 1]);
        }
        return m;
    }

    @TestConfiguration
    static class TestBeans {

        @Bean
        Clock clock() {
            return Clock.systemDefaultZone();
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        @Bean
        FakeCanvas fakeCanvas() {
            return new FakeCanvas();
        }

        @Bean
        FakeAi fakeAi() {
            return new FakeAi();
        }

        @Bean
        DocumentService documentService() {
            return Mockito.mock(DocumentService.class);
        }

        @Bean
        DataSyncService dataSyncService() {
            return Mockito.mock(DataSyncService.class);
        }
    }

    /** 권한과 캔버스 상태를 정할 수 있는 canvas 서비스 대역. */
    static class FakeCanvas implements CanvasClient {
        final Map<Long, String> roles = new java.util.concurrent.ConcurrentHashMap<>();
        volatile String quarter;
        volatile List<Map<String, Object>> cards;
        volatile List<Map<String, Object>> links;

        void reset(String quarter, List<Map<String, Object>> cards, List<Map<String, Object>> links) {
            roles.clear();
            this.quarter = quarter;
            this.cards = cards;
            this.links = links;
        }

        @Override
        public void requireView(Long canvasId, Long userId) {
            if (!roles.containsKey(userId)) {
                throw new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED);
            }
        }

        @Override
        public void requireEdit(Long canvasId, Long userId) {
            requireView(canvasId, userId);
            if ("view".equals(roles.get(userId))) {
                throw new BusinessException(ErrorCode.CANVAS_EDIT_DENIED);
            }
        }

        @Override
        public CanvasSnapshotResponse snapshot(Long canvasId, Long userId) {
            requireView(canvasId, userId);
            return new CanvasSnapshotResponse(canvasId, quarter, 120L, cards, links, List.of());
        }
    }

    /** 시작 요청을 기록하고 실패·상태를 정할 수 있는 ai 서비스 대역. */
    static class FakeAi implements PythonAiClient {
        volatile SummaryRequest started;
        volatile RuntimeException startError;
        volatile JobStatusResponse status;

        void reset() {
            started = null;
            startError = null;
            status = null;
        }

        @Override
        public JobStartResponse startSummary(SummaryRequest request) {
            started = request;
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-s");
        }

        @Override
        public JobStartResponse startAnalystView(com.telescope.research.infra.python.AnalystViewRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startAnalystInsight(com.telescope.research.infra.python.AnalystInsightRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startReport(com.telescope.research.infra.python.ReportRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
            return status != null ? status : new JobStatusResponse(jobId, AiJobStatus.RUNNING, null, null);
        }

        @Override
        public JobStartResponse startEvaluation(EvaluationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startCardPlan(CardPlanRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startAnalysis(AnalysisRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startDocumentPreparation(DocumentPreparationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startPrediction(PredictionRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startDataSync(DataSyncRequest request) {
            throw new UnsupportedOperationException();
        }
    }
}
