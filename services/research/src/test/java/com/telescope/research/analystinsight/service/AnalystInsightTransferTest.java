package com.telescope.research.analystinsight.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.service.JpaCompanyCatalog;
import com.telescope.research.analystinsight.dto.AnalystInsightToCanvasRequest;
import com.telescope.research.analystinsight.dto.AnalystInsightToCanvasRequest.TableCard;
import com.telescope.research.analystinsight.entity.AnalystInsightRun;
import com.telescope.research.analystinsight.repository.AnalystInsightRunRepository;
import com.telescope.research.analystview.dto.AnalystViewResponse;
import com.telescope.research.analystview.dto.AnalystViewStartResponse;
import com.telescope.research.analystview.entity.AnalystViewRun;
import com.telescope.research.analystview.repository.AnalystViewRunRepository;
import com.telescope.research.analystview.service.AnalystViewService;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
import com.telescope.research.job.service.JobTransports;
import com.telescope.research.summary.service.SummaryJson;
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
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 둘러보기 연간 결과를 캔버스로 옮기기(#679): 권한 · 조건 · 표 카드 확인, 복사한 실행이 캔버스 애널리스트 Agent 조회로 그대로
 * 보이는지. 실제 PostgreSQL에 커밋되는 상태로 확인한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class, AnalystInsightTransfer.class, AnalystViewService.class,
        JobService.class, JobTransports.class, AnalystInsightTransferTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AnalystInsightTransferTest {

    private static final String TABLE = "20250314000111:D320000";
    private static final String CELL = "[" + TABLE + "#r5c0]";
    private static final Long OWNER = 51L;
    private static final Long VIEWER = 52L;

    @Autowired AnalystInsightTransfer transfer;
    @Autowired AnalystViewService viewService;
    @Autowired AnalystInsightRunRepository insightRepository;
    @Autowired AnalystViewRunRepository viewRepository;
    @Autowired JobRepository jobRepository;
    @Autowired DataSyncRunRepository syncRunRepository;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired FakeCanvas canvas;

    Long canvasId;
    AnalystInsightRun insight;

    @BeforeEach
    void setUp() {
        canvasId = System.nanoTime();
        canvas.quarter = "2026년 1분기";
        canvas.cards = List.of(card("old", "memo"));
        canvas.roles.clear();
        canvas.roles.put(OWNER, "owner");
        canvas.roles.put(VIEWER, "view");
        insight = savedInsight(2025, result());
    }

    private AnalystInsightToCanvasRequest request(TableCard... cards) {
        return new AnalystInsightToCanvasRequest(canvasId, List.of(cards));
    }

    private static TableCard table(String id, List<Integer> rows, List<Integer> cols) {
        return new TableCard(id, TABLE, rows, cols);
    }

    @Test
    void 옮기면_AI를_부르지_않고_캔버스_실행을_만들어_캔버스_조회로_그대로_보인다() {
        String cardId = UUID.randomUUID().toString();

        AnalystViewStartResponse response = transfer.toCanvas(OWNER, insight.getId(),
                request(table(cardId, List.of(5), List.of(0))), "web");

        AnalystViewRun run = viewRepository.findById(response.analystViewId()).orElseThrow();
        assertThat(run.getSourceInsightId()).isEqualTo(insight.getId());
        assertThat(run.getCompany()).isEqualTo("KT");
        assertThat(run.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));  // 캔버스 기준 시점
        assertThat(run.getDataVersionId()).isEqualTo(insight.getDataVersionId());
        Job job = jobRepository.findById(response.jobId()).orElseThrow();
        assertThat(job.getJobType()).isEqualTo(JobType.ANALYST_VIEW);
        assertThat(job.getStatus()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(job.getExternalJobId()).isNull();  // ai로 보내지 않았다

        AnalystViewResponse shown = viewService.get(VIEWER, response.analystViewId());
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.selectedCardIds()).containsExactly(cardId);
        assertThat(shown.evidenceCards()).singleElement().satisfies(c -> {
            assertThat(c.get("id")).isEqualTo(cardId);
            assertThat(c.get("kind")).isEqualTo("table");
            assertThat(c.get("tableId")).isEqualTo(TABLE);
        });
        Map<?, ?> copied = (Map<?, ?>) shown.result();
        assertThat(copied.containsKey("year")).isFalse();
        assertThat(copied.containsKey("evidenceTables")).isFalse();
        assertThat(copied.get("evidenceCardIds")).isEqualTo(List.of(cardId));
        assertThat(((Map<?, ?>) copied.get("meta")).get("copiedFromInsightId")).isEqualTo(insight.getId().intValue());
        List<?> cites = (List<?>) ((Map<?, ?>) copied.get("summary")).get("cites");
        assertThat(cites).anySatisfy(c -> {
            assertThat(((Map<?, ?>) c).get("cite")).isEqualTo(CELL);
            assertThat(((Map<?, ?>) c).get("cardId")).isEqualTo(cardId);   // 표 셀 근거는 놓을 카드와 잇는다
        });
        assertThat(cites).anySatisfy(c -> assertThat(((Map<?, ?>) c).containsKey("cardId")
                && "[doc:42]".equals(((Map<?, ?>) c).get("cite"))).isFalse());  // 문서 근거는 카드 없이
        assertThat(viewService.list(VIEWER, canvasId)).singleElement()
                .satisfies(item -> assertThat(item.opinion()).isEqualTo("BUY"));
    }

    @Test
    void 결과가_없거나_캔버스보다_뒤의_결과면_옮기지_않는다() {
        AnalystInsightRun pending = savedInsight(2025, null);
        assertThatThrownBy(() -> transfer.toCanvas(OWNER, pending.getId(), request(), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.ANALYST_INSIGHT_NOT_READY);

        canvas.quarter = "2025년 3분기";  // 기준 시점 2025-09-30 < 연간 결과 2025-12-31
        assertThatThrownBy(() -> transfer.toCanvas(OWNER, insight.getId(), request(), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.ANALYST_INSIGHT_AFTER_CANVAS);

        assertThatThrownBy(() -> transfer.toCanvas(OWNER, 999_999_999L, request(), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 권한이_없거나_표_카드가_틀리면_거절한다() {
        String id = UUID.randomUUID().toString();
        assertThatThrownBy(() -> transfer.toCanvas(VIEWER, insight.getId(), request(), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> transfer.toCanvas(99L, insight.getId(), request(), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);

        Map<AnalystInsightToCanvasRequest, String> bad = new LinkedHashMap<>();
        bad.put(request(table(id, List.of(7), List.of(0))), "표 카드는 결과의 근거 표 셀 안에서만 놓을 수 있습니다.");
        bad.put(request(new TableCard(id, "20250314000999:D320000", List.of(5), List.of(0))),
                "표 카드는 결과의 근거 표 셀 안에서만 놓을 수 있습니다.");
        bad.put(request(table(id, List.of(), List.of(0))), "표 카드는 결과의 근거 표 셀 안에서만 놓을 수 있습니다.");
        bad.put(request(table("not-uuid", List.of(5), List.of(0))), "표 카드 ID는 서로 다른 UUID여야 합니다.");
        bad.put(request(table(id, List.of(5), List.of(0)), table(id, List.of(5), List.of(0))),
                "표 카드 ID는 서로 다른 UUID여야 합니다.");
        bad.forEach((req, message) -> assertThatThrownBy(() -> transfer.toCanvas(OWNER, insight.getId(), req, "web"))
                .isInstanceOf(BusinessException.class).hasMessage(message));

        canvas.cards = List.of(card(id, "table"));
        assertThatThrownBy(() -> transfer.toCanvas(OWNER, insight.getId(), request(table(id, List.of(5), List.of(0))), "web"))
                .hasMessage("이미 캔버스에 있는 카드 ID입니다. 새 카드 ID로 다시 보내 주세요.");
        assertThat(viewRepository.findByCanvasIdOrderByIdDesc(canvasId)).isEmpty();
    }

    @Test
    void 근거_표_카드_없이도_옮길_수_있다() {
        AnalystViewStartResponse response = transfer.toCanvas(OWNER, insight.getId(), request(), "web");
        AnalystViewResponse shown = viewService.get(OWNER, response.analystViewId());
        assertThat(shown.evidenceCards()).isEmpty();
        assertThat(((Map<?, ?>) shown.result()).get("evidenceCardIds")).isEqualTo(List.of());
    }

    private AnalystInsightRun savedInsight(int year, Map<String, Object> result) {
        Long jobId = jobRepository.save(Job.create(JobType.ANALYST_INSIGHT)).getId();
        AnalystInsightRun run = AnalystInsightRun.start("KT", year, LocalDate.of(year, 12, 31), savedDataVersion().getId(),
                SummaryJson.write(List.of(Map.of("documentId", "18", "documentVersionId", "42",
                        "publishedDate", "2025-11-12"))), jobId, AnalystInsightRun.SOURCE_BATCH, null);
        if (result != null) {
            run.complete(SummaryJson.write(result), 0);
        }
        return insightRepository.save(run);
    }

    private static Map<String, Object> result() {
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("title", "B2B 성장 속 비용 관리 주목");
        summary.put("body", "표 " + CELL + ". 문서 [doc:42].");
        summary.put("cites", List.of(Map.of("cite", CELL, "publishedDate", "2025-03-14"),
                Map.of("cite", "[doc:42]", "publishedDate", "2025-11-12")));
        Map<String, Object> r = new LinkedHashMap<>();
        r.put("schemaVersion", 1);
        r.put("company", "KT");
        r.put("year", 2025);
        r.put("opinion", Map.of("label", "BUY", "probs", Map.of("BUY", 0.8)));
        r.put("targetDirection", Map.of("label", "UP", "probs", Map.of("UP", 0.6)));
        r.put("currentPrice", null);
        r.put("agenda", List.of());
        r.put("evidenceTypes", List.of());
        r.put("summary", summary);
        r.put("evidenceTables", List.of(Map.of("tableId", TABLE, "rows", List.of(5, 6), "cols", List.of(0, 1))));
        r.put("meta", Map.of("warnings", List.of()));
        return r;
    }

    private DataVersion savedDataVersion() {
        Long jobId = jobRepository.save(Job.create(JobType.DATA_SYNC)).getId();
        Long runId = syncRunRepository.save(DataSyncRun.dartXbrl(jobId, null)).getId();
        DataVersion v = DataVersion.activeOf(runId, "duckdb/finance-transfer.duckdb", null);
        v.deactivate();
        return dataVersionRepository.save(v);
    }

    private static Map<String, Object> card(String id, String kind) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("id", id);
        c.put("kind", kind);
        return c;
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
        PythonAiClient pythonAiClient() {
            return Mockito.mock(PythonAiClient.class);  // 옮기기는 ai를 부르지 않는다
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
        final Map<Long, String> roles = new ConcurrentHashMap<>();
        volatile String quarter;
        volatile List<Map<String, Object>> cards;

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
            return new CanvasSnapshotResponse(canvasId, quarter, 40L, cards, List.of(), List.of());
        }
    }
}
