package com.telescope.research.datasync.service;

import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.company.service.CompanyIrLinkService;
import com.telescope.research.company.service.JpaCompanyCatalog;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.datasync.dto.DataSyncActiveResponse;
import com.telescope.research.datasync.dto.DataSyncRunResponse;
import com.telescope.research.datasync.dto.DataSyncWarnings;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiCallRejectedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.DataSyncRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
import com.telescope.research.job.service.JobTransports;
import com.telescope.research.datasync.entity.DataVersionDocument;
import com.telescope.research.datasync.repository.DataVersionDocumentRepository;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentVersionRepository;
import com.telescope.research.document.service.PublicDocumentRegistrar;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 적재 시작(중복 방지 포함), 결과 확인으로 판 전환, 이력 조회. 실제 PostgreSQL에 커밋되는 상태로 확인한다.
 * ai 서비스는 가짜로 대신한다. 결과 확인은 스케줄러 대신 {@link DataSyncService#pollUnfinished}를 직접 부른다.
 */
@DataJpaTest(properties = {"app.datasync.years=5",
        "app.job.result-save-max-attempts=3"})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class, CompanyIrLinkService.class,
        DataSyncService.class, DataSyncResultHandler.class,
        PublicDocumentRegistrar.class, JobService.class, JobTransports.class, DataSyncServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class DataSyncServiceTest {

    static final LocalDate TODAY = LocalDate.of(2026, 11, 27);

    @Autowired DataSyncService service;
    @Autowired DataSyncRunRepository runRepository;
    @Autowired DataVersionRepository versionRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JobService jobService;
    @Autowired JdbcTemplate jdbc;
    @Autowired FakeAi ai;
    @Autowired MutableClock clock;
    @Autowired DataSyncReporterTest.RecordingSlack slack;
    @Autowired TransactionTemplate tx;
    @Autowired DataVersionDocumentRepository versionDocumentRepository;
    @Autowired DocumentVersionRepository documentVersionRepository;

    Long admin;

    // 사용자는 auth 소관이라(FK 없음) 행을 만들지 않고 id만 쓴다.
    @BeforeEach
    void createAdmin() {
        admin = java.util.concurrent.ThreadLocalRandom.current().nextLong(1000, 1_000_000);
    }

    @BeforeEach
    @AfterEach
    void clean() {
        ai.reset();
        clock.reset();
        slack.reset();
        // 테스트끼리 "가장 최근 실행"이 섞이지 않게 비운다(외래 키 순서대로)
        jdbc.update("delete from app.data_version_document");
        jdbc.update("delete from app.document_summary");
        jdbc.update("delete from app.document_version where doc_version is not null");
        jdbc.update("delete from app.document where document_key is not null");
        jdbc.update("delete from app.data_version");
        jdbc.update("delete from app.data_sync_run");
        jdbc.update("delete from app.job where job_type = 'DATA_SYNC'");
    }

    @Test
    void 관리자_IR_링크를_회사마다_분기_순서로_적재_요청에_싣는다() {
        // #914: 링크 수집기(#915)가 받는다. 링크가 없는 회사는 빈 목록
        jdbc.update("insert into app.company_ir_link (company_id, fiscal_period, url, published_date) select id, '2025Q3',"
                + " 'https://ir.example.com/q3.pdf', date '2025-11-05' from app.company where corp_code = '00190321'");
        jdbc.update("insert into app.company_ir_link (company_id, fiscal_period, url, published_date) select id, '2025Q2',"
                + " 'https://ir.example.com/q2.pdf', date '2025-08-07' from app.company where corp_code = '00190321'");
        try {
            service.start(null);
            List<DataSyncRequest.Company> companies = ai.started.get(0).companies();
            assertThat(companies.get(0).irLinks()).isEmpty();
            assertThat(companies.get(1).irLinks()).containsExactly(
                    new DataSyncRequest.IrLink("2025Q2", "https://ir.example.com/q2.pdf", LocalDate.of(2025, 8, 7)),
                    new DataSyncRequest.IrLink("2025Q3", "https://ir.example.com/q3.pdf", LocalDate.of(2025, 11, 5)));
        } finally {
            jdbc.update("delete from app.company_ir_link");
        }
    }

    @Test
    void 공백만_있는_뉴스_검색어는_적재_요청에서_뺀다() {
        // 정리 전에 저장된 값이 있어도 job-shell이 요청 전체를 거절하지 않게 한다(PR #907 리뷰)
        jdbc.update("update app.company set news_queries = '[\"\u00a0\", \" SK텔레콤 \"]'::jsonb where corp_code = '00159023'");
        try {
            service.start(null);

            DataSyncRequest.Company skt = ai.started.get(0).companies().get(0);
            assertThat(skt.corpCode()).isEqualTo("00159023");
            assertThat(skt.newsQueries()).containsExactly("SK텔레콤");
        } finally {
            jdbc.update("update app.company set news_queries = '[\"SK텔레콤\"]'::jsonb where corp_code = '00159023'");
        }
    }

    @Test
    void 시작하면_실행과_작업을_만들고_대상_회사와_기간을_ai에_보낸다() {
        DataSyncService.StartResult result = service.start(null);

        assertThat(result.started()).isTrue();
        DataSyncRun run = result.run();
        assertThat(run.getSource()).isEqualTo(DataSyncRun.SOURCE_DART_XBRL);
        assertThat(run.getRequestedBy()).isNull();
        // 대상 회사는 회사 표(시드 4곳, 표 순서)에서 읽고, 이름·종목코드·뉴스 검색어도 함께 보낸다(#899·#902)
        assertThat(ai.started).containsExactly(new DataSyncRequest(run.getId().toString(),
                List.of("00159023", "00190321", "00231363", "00243988"), TODAY.minusYears(5), TODAY, null, false,
                TestCompanies.SEED.stream().map(c -> new DataSyncRequest.Company(c.corpCode(), c.shortName(), c.name(),
                        c.stockCode(), c.newsQueries())).toList()));
        Job job = jobRepository.findById(run.getJobId()).orElseThrow();
        assertThat(job.getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(job.getExternalJobId()).isEqualTo("ext-1");
    }

    @Test
    void 진행_중인_실행이_있으면_새로_만들지_않고_그_실행을_돌려준다() {
        DataSyncRun first = service.start(null).run();

        DataSyncService.StartResult again = service.start(7L);

        assertThat(again.started()).isFalse();
        assertThat(again.run().getId()).isEqualTo(first.getId());
        assertThat(runRepository.count()).isEqualTo(1);
        assertThat(ai.started).hasSize(1);
    }

    @Test
    void ai가_시작을_거절하면_작업은_사유와_함께_FAILED이고_다음_시작은_새로_만든다() {
        ai.startError = new AiCallRejectedException("ai 서비스가 아직 지원하지 않는 작업입니다.");
        DataSyncRun failed = service.start(null).run();
        assertThat(jobRepository.findById(failed.getJobId()).orElseThrow().getErrorMessage())
                .isEqualTo("ai 서비스가 아직 지원하지 않는 작업입니다.");

        ai.startError = null;
        DataSyncService.StartResult next = service.start(null);

        assertThat(next.started()).isTrue();
        assertThat(next.run().getId()).isNotEqualTo(failed.getId());
    }

    @Test
    void 시작_응답을_받지_못하면_QUEUED로_두고_다음_확인_때_같은_실행으로_다시_보낸다() {
        ai.startError = new AiCallFailedException("ai 서비스에 작업을 시작하지 못했습니다.");
        DataSyncRun run = service.start(null).run();
        Job waiting = jobRepository.findById(run.getJobId()).orElseThrow();
        assertThat(waiting.getStatus()).isEqualTo(JobStatus.QUEUED);
        assertThat(waiting.getErrorMessage()).isNull();
        assertThat(service.start(admin).started()).isFalse();  // 접수됐을 수 있으니 새 실행을 막는다

        ai.startError = null;
        service.pollUnfinished();

        assertThat(ai.started).hasSize(2).allSatisfy(r -> assertThat(r.dataSyncRunId()).isEqualTo(run.getId().toString()));
        Job started = jobRepository.findById(run.getJobId()).orElseThrow();
        assertThat(started.getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(started.getExternalJobId()).isNotNull();
    }

    @Test
    void 새로_시작하면_슬랙으로_시작을_알린다() {
        DataSyncRun run = service.start(admin).run();

        assertThat(slack.sent).hasSize(1);
        assertThat(slack.sent.get(0)).contains("데이터 적재 시작 · 실행 #" + run.getId(), "관리자 직접", "일반");
        assertThat(slack.blocks.get(0)).isNotEmpty();
    }

    @Test
    void 전체_다시_만들기와_예약_시작은_글에_표시한다() {
        DataSyncRun forced = service.start(admin, true).run();
        assertThat(slack.sent.get(0)).contains("실행 #" + forced.getId(), "전체 다시 만들기");

        jdbc.update("delete from app.data_sync_run");
        jdbc.update("delete from app.job where job_type = 'DATA_SYNC'");
        slack.reset();
        service.start(null);
        assertThat(slack.sent.get(0)).contains("예약");
    }

    @Test
    void 이미_진행_중이면_시작_알림을_다시_보내지_않는다() {
        service.start(null);
        slack.reset();

        assertThat(service.start(null).started()).isFalse();

        assertThat(slack.sent).isEmpty();
    }

    @Test
    void 슬랙_전송이_실패해도_적재는_시작한다() {
        slack.failNext = true;

        DataSyncService.StartResult result = service.start(null);

        assertThat(result.started()).isTrue();
        assertThat(jobRepository.findById(result.run().getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 예상하지_못한_오류도_실패로_확정하지_않고_다시_보낸다() {
        ai.startError = new IllegalStateException("내부 주소 http://ai-server:8000");

        DataSyncRun run = service.start(null).run();

        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);
        ai.startError = null;
        service.pollUnfinished();
        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 시작_직후_서버가_멈춰_요청을_못_보낸_실행도_다음_확인_때_보낸다() {
        // 커밋까지 하고 ai 요청 전에 멈춘 상태를 그대로 만든다
        DataSyncRun run = tx.execute(status -> runRepository.save(
                DataSyncRun.dartXbrl(jobService.create(JobType.DATA_SYNC).getId(), null)));

        service.pollUnfinished();

        assertThat(ai.started).extracting(DataSyncRequest::dataSyncRunId).containsExactly(run.getId().toString());
        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 워커에_오래_닿지_못한_적재는_실패로_끝내고_다음_적재를_시작할_수_있다() {
        DataSyncRun run = service.start(null).run();
        ai.statusError = new AiCallFailedException("ai 서비스에 연결하지 못했습니다.");

        service.pollUnfinished();   // 처음 닿지 못한 시각을 기록한다
        clock.advance(Duration.ofMinutes(59));
        service.pollUnfinished();
        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        clock.advance(Duration.ofMinutes(2));   // 연속 61분
        service.pollUnfinished();

        Job job = jobRepository.findById(run.getJobId()).orElseThrow();
        assertThat(job.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(job.getErrorMessage()).isEqualTo(JobService.STALE_MESSAGE);
        ai.statusError = null;
        assertThat(service.start(null).started()).isTrue();
    }

    @Test
    void 접수_번호_없이_보내지_못한_적재도_오래되면_실패로_끝낸다() {
        ai.startError = new AiCallFailedException("ai 서비스에 작업을 시작하지 못했습니다.");
        DataSyncRun run = service.start(null).run();

        service.pollUnfinished();   // 다시 보내도 실패해 접수 번호가 없다
        clock.advance(Duration.ofMinutes(61));
        service.pollUnfinished();

        Job job = jobRepository.findById(run.getJobId()).orElseThrow();
        assertThat(job.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(job.getErrorMessage()).isEqualTo(JobService.STALE_MESSAGE);
    }

    @Test
    void 진행_중이라고_답하는_적재는_오래돼도_끝내지_않는다() {
        DataSyncRun run = service.start(null).run();

        service.pollUnfinished();
        clock.advance(Duration.ofHours(3));
        service.pollUnfinished();

        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 중간에_한_번이라도_닿으면_닿지_못한_시간을_처음부터_다시_잰다() {
        DataSyncRun run = service.start(null).run();
        ai.statusError = new AiCallFailedException("ai 서비스에 연결하지 못했습니다.");
        service.pollUnfinished();
        clock.advance(Duration.ofMinutes(50));

        ai.statusError = null;
        service.pollUnfinished();   // 한 번 답했다
        ai.statusError = new AiCallFailedException("ai 서비스에 연결하지 못했습니다.");
        service.pollUnfinished();
        clock.advance(Duration.ofMinutes(50));
        service.pollUnfinished();   // 다시 잰 지 50분

        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 대상_회사가_없으면_C001로_시작하지_않는다() {
        DataSyncService noCompanies = new DataSyncService(runRepository, versionRepository, jobService, ai, tx, jdbc,
                Clock.systemDefaultZone(), new DataSyncProperties(5), CompanyCatalog.of(List.of()), slack);

        assertThatThrownBy(() -> noCompanies.start(null)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT));
        assertThat(runRepository.count()).isZero();
    }

    @Test
    void 적재를_한_적이_없으면_진행_중인_적재가_없다() {
        DataSyncActiveResponse active = service.activeRun();

        assertThat(active.running()).isFalse();
        assertThat(active.runId()).isNull();
    }

    @Test
    void 실행_중인_적재가_있으면_그_실행을_알려준다() {
        DataSyncRun run = service.start(null).run();

        DataSyncActiveResponse active = service.activeRun();

        assertThat(active.running()).isTrue();
        assertThat(active.runId()).isEqualTo(run.getId());
        assertThat(active.jobId()).isEqualTo(run.getJobId());
        assertThat(active.status()).isEqualTo(JobStatus.RUNNING);
        assertThat(active.startedAt()).isNotNull();
    }

    @Test
    void 아직_ai에_접수되지_않은_적재도_진행_중으로_본다() {
        ai.startError = new AiCallFailedException("ai 서비스에 작업을 시작하지 못했습니다.");
        service.start(null);

        DataSyncActiveResponse active = service.activeRun();

        // 다음 확인 때 다시 보내 곧 실행되므로 배포를 미룬다
        assertThat(active.running()).isTrue();
        assertThat(active.status()).isEqualTo(JobStatus.QUEUED);
        assertThat(active.startedAt()).isNull();
    }

    @Test
    void 적재가_끝나면_진행_중인_적재가_없다() {
        DataSyncRun run = service.start(null).run();
        ai.status = succeeded("/data/duckdb/finance-" + run.getId() + ".duckdb");
        service.pollUnfinished();

        assertThat(service.activeRun().running()).isFalse();
    }

    @Test
    void 적재_상태를_볼_때_ai를_부르지_않는다() {
        service.start(null);
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("filings", 3), null);

        // ai는 끝났다고 하지만 아직 반영 전이라 저장된 상태(RUNNING)를 그대로 본다
        assertThat(service.activeRun().status()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 결과를_확인해_성공했으면_새_판을_켜고_이전_판을_끈다() {
        DataSyncRun first = service.start(null).run();
        ai.status = succeeded("/data/duckdb/finance-" + first.getId() + ".duckdb");
        assertThat(service.pollUnfinished()).isEqualTo(1);
        DataVersion firstVersion = service.activeVersion().orElseThrow();
        assertThat(firstVersion.getDataSyncRunId()).isEqualTo(first.getId());
        assertThat(firstVersion.getFilePath()).endsWith("finance-" + first.getId() + ".duckdb");

        DataSyncRun second = service.start(null).run();
        ai.status = succeeded("/data/duckdb/finance-" + second.getId() + ".duckdb");
        service.pollUnfinished();

        assertThat(service.activeVersion().orElseThrow().getDataSyncRunId()).isEqualTo(second.getId());
        assertThat(versionRepository.findById(firstVersion.getId()).orElseThrow().isActive()).isFalse();
        assertThat(versionRepository.findAll().stream().filter(DataVersion::isActive)).hasSize(1);
        assertThat(service.pollUnfinished()).isZero();  // 끝났으므로 더 묻지 않는다
    }

    @Test
    void 결과에_파일_위치가_없으면_완료하지_않고_다음_확인에서_다시_본다() {
        DataSyncRun run = service.start(null).run();
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("filings", 3), null);

        service.pollUnfinished();

        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(service.activeVersion()).isEmpty();
    }

    @Test
    void ai에서_적재가_실패하면_판은_그대로이고_실패가_남는다() {
        DataSyncRun run = service.start(null).run();
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.FAILED, null, "DART API 키가 설정되지 않았습니다.");

        service.pollUnfinished();

        DataSyncRunResponse shown = service.recentRuns().getFirst();
        assertThat(shown.id()).isEqualTo(run.getId());
        assertThat(shown.status()).isEqualTo(JobStatus.FAILED);
        assertThat(shown.errorMessage()).isEqualTo("DART API 키가 설정되지 않았습니다.");
        assertThat(shown.dataVersionId()).isNull();
        assertThat(service.activeVersion()).isEmpty();
    }

    @Test
    void 같은_순간_두_곳에서_시작해도_실행은_하나만_생긴다() throws Exception {
        CyclicBarrier barrier = new CyclicBarrier(2);
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            Future<DataSyncService.StartResult> a = pool.submit(() -> {
                barrier.await(5, TimeUnit.SECONDS);
                return service.start(null);
            });
            Future<DataSyncService.StartResult> b = pool.submit(() -> {
                barrier.await(5, TimeUnit.SECONDS);
                return service.start(admin);
            });
            List<DataSyncService.StartResult> results = List.of(a.get(10, TimeUnit.SECONDS), b.get(10, TimeUnit.SECONDS));

            assertThat(results.stream().filter(DataSyncService.StartResult::started)).hasSize(1);
            assertThat(runRepository.count()).isEqualTo(1);
            assertThat(ai.started).hasSize(1);
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void 이력은_최근_실행부터_작업_상태와_만든_판을_함께_보여준다() {
        DataSyncRun first = service.start(null).run();
        ai.status = succeeded("/data/duckdb/finance-1.duckdb");
        service.pollUnfinished();
        DataSyncRun second = service.start(admin).run();

        List<DataSyncRunResponse> runs = service.recentRuns();

        assertThat(runs).extracting(DataSyncRunResponse::id).containsExactly(second.getId(), first.getId());
        assertThat(runs.get(0).requestedBy()).isEqualTo(admin);
        assertThat(runs.get(0).status()).isEqualTo(JobStatus.RUNNING);
        assertThat(runs.get(1).status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(runs.get(1).dataVersionId()).isNotNull();
        assertThat(runs.get(1).active()).isTrue();
    }

    /** 지문과 함께 새 판을 만든 결과(#487). */
    private static JobStatusResponse withFingerprints(String path, Map<String, String> fingerprints) {
        return new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", path, "filings", 12, "stageFingerprints", fingerprints), null);
    }

    /** 단계별 입력이 모두 기준 판과 같아 새 판을 만들지 않은 결과(#487). */
    private static JobStatusResponse unchanged(Long basedOn) {
        return new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("unchanged", true, "basedOnDataVersionId", basedOn, "failedSteps", List.of()), null);
    }

    @Test
    void 새_판에_단계별_지문을_남기고_다음_실행은_그_판과_지문을_기준으로_보낸다() {
        DataSyncRun first = service.start(null).run();
        assertThat(ai.started.getFirst().activeVersion()).isNull();  // 활성 판이 없으면 기준 없이 전체를 만든다
        ai.status = withFingerprints("duckdb/finance-1.duckdb", Map.of("financials", "f1", "news", "n1"));
        service.pollUnfinished();
        DataVersion version = service.activeVersion().orElseThrow();
        assertThat(version.getStageFingerprints()).contains("\"financials\"").contains("\"f1\"");

        DataSyncRun second = service.start(null).run();
        assertThat(second.getBaseDataVersionId()).isEqualTo(version.getId());
        DataSyncRequest sent = ai.started.getLast();
        assertThat(sent.force()).isFalse();
        assertThat(sent.activeVersion()).isEqualTo(new DataSyncRequest.ActiveVersion(version.getId(),
                "duckdb/finance-1.duckdb", Map.of("financials", "f1", "news", "n1")));
        assertThat(first.isForceRebuild()).isFalse();
    }

    @Test
    void 다시_만들기는_기준_판을_보내지_않고_다시_보낼_때도_같다() {
        service.start(null);
        ai.status = withFingerprints("duckdb/finance-1.duckdb", Map.of("financials", "f1"));
        service.pollUnfinished();

        ai.startError = new RuntimeException("응답 없음");
        DataSyncRun forced = service.start(admin, true).run();
        ai.startError = null;
        service.pollUnfinished();  // 접수 번호가 없어 같은 실행을 다시 보낸다

        assertThat(forced.isForceRebuild()).isTrue();
        assertThat(ai.started.subList(1, ai.started.size())).hasSize(2).allSatisfy(r -> {
            assertThat(r.dataSyncRunId()).isEqualTo(forced.getId().toString());
            assertThat(r.force()).isTrue();
            assertThat(r.activeVersion()).isNull();
        });
        assertThat(service.recentRuns().getFirst().forceRebuild()).isTrue();
    }

    @Test
    void 변경_없음이면_판을_유지하고_이유를_이력에_남긴다() {
        service.start(null);
        ai.status = withFingerprints("duckdb/finance-1.duckdb", Map.of("financials", "f1"));
        service.pollUnfinished();
        DataVersion version = service.activeVersion().orElseThrow();

        DataSyncRun run = service.start(null).run();
        ai.status = unchanged(version.getId());
        service.pollUnfinished();

        assertThat(service.activeVersion().orElseThrow().getId()).isEqualTo(version.getId());
        assertThat(versionRepository.findAll()).hasSize(1);
        DataSyncRunResponse shown = service.recentRuns().getFirst();
        assertThat(shown.id()).isEqualTo(run.getId());
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.dataVersionId()).isNull();
        assertThat(shown.warnings().versionKept()).isTrue();
        assertThat(shown.warnings().keptReason()).isEqualTo(DataSyncWarnings.KEPT_UNCHANGED);
    }

    @Test
    void 변경_없음이_기준_판과_맞지_않거나_다시_만들기_실행이면_완료하지_않는다() {
        service.start(null);
        ai.status = withFingerprints("duckdb/finance-1.duckdb", Map.of("financials", "f1"));
        service.pollUnfinished();
        Long active = service.activeVersion().orElseThrow().getId();

        DataSyncRun other = service.start(null).run();
        ai.status = unchanged(active + 99);
        service.pollUnfinished();
        assertThat(jobRepository.findById(other.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        // 같은 실행을 실패로 끝내고 다시 만들기를 시작한다
        jdbc.update("update app.job set status = 'FAILED' where id = ?", other.getJobId());
        DataSyncRun forced = service.start(admin, true).run();
        ai.status = unchanged(active);
        service.pollUnfinished();
        assertThat(jobRepository.findById(forced.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(service.activeVersion().orElseThrow().getId()).isEqualTo(active);
    }

    @Test
    void 지문_모양이_틀리면_판을_켜지_않는다() {
        DataSyncRun run = service.start(null).run();
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", "duckdb/finance-1.duckdb", "stageFingerprints", Map.of("financials", "")), null);
        service.pollUnfinished();
        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(service.activeVersion()).isEmpty();
    }

    @Test
    void 문서_단계를_건너뛰면_기준_판의_문서_목록과_임베딩_모델을_새_판에_옮긴다() {
        service.start(admin);
        ai.status = withDocuments("duckdb/finance-1.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, true),
                document("ir:B", "ir:B@v1", "00159023", "IR", "2026-02-01", "2026-05-01", true)));
        service.pollUnfinished();
        DataVersion first = service.activeVersion().orElseThrow();
        List<DataVersionDocument> before = versionDocumentRepository.findByDataVersionId(first.getId());
        assertThat(before).hasSize(2);

        // 재무 판만 바뀌고 문서는 건너뜀: 워커는 문서 목록·임베딩 모델을 비워 보낸다
        DataSyncRun run = service.start(admin).run();
        Map<String, Object> result = new java.util.HashMap<>();
        result.put("duckdbPath", "duckdb/finance-2.duckdb");
        result.put("embed", null);
        result.put("documentList", null);
        result.put("stageFingerprints", Map.of("financials", "f2", "documents", "d1"));
        result.put("stages", Map.of("financials", "rebuilt", "documents", "skipped"));
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, result, null);
        service.pollUnfinished();

        DataVersion second = service.activeVersion().orElseThrow();
        assertThat(second.getDataSyncRunId()).isEqualTo(run.getId());  // 공시·IR이 비었다고 판을 유지하지 않는다(S20 아님)
        assertThat(second.getEmbed()).isEqualTo("m@c1");
        assertThat(versionDocumentRepository.findByDataVersionId(second.getId()))
                .extracting(DataVersionDocument::getDocumentVersionId, DataVersionDocument::getValidTo)
                .containsExactlyInAnyOrderElementsOf(before.stream()
                        .map(d -> org.assertj.core.groups.Tuple.tuple(d.getDocumentVersionId(), d.getValidTo())).toList());
        assertThat(service.recentRuns().getFirst().warnings().versionKept()).isFalse();
    }

    @Test
    void 문서를_건너뛰었다면서_문서_목록을_보내면_완료하지_않는다() {
        service.start(admin);
        ai.status = withDocuments("duckdb/finance-1.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, true)));
        service.pollUnfinished();
        Long first = service.activeVersion().orElseThrow().getId();

        DataSyncRun run = service.start(admin).run();
        Map<String, Object> result = new java.util.HashMap<>();
        result.put("duckdbPath", "duckdb/finance-2.duckdb");
        result.put("embed", "m@c1");
        result.put("documentList", List.of(document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, true)));
        result.put("stages", Map.of("documents", "skipped"));
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, result, null);
        service.pollUnfinished();

        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(service.activeVersion().orElseThrow().getId()).isEqualTo(first);
    }

    @Test
    void 지문이_없는_새_판도_완료하고_다음_적재는_전체를_다시_만든다() {
        service.start(null);
        ai.status = succeeded("duckdb/finance-1.duckdb");
        service.pollUnfinished();
        DataVersion version = service.activeVersion().orElseThrow();
        assertThat(version.getStageFingerprints()).isNull();

        service.start(null);
        DataSyncRequest sent = ai.started.getLast();
        assertThat(sent.activeVersion().stageFingerprints()).isNull();  // 워커는 지문이 없으면 전체를 다시 만든다
    }

    private static JobStatusResponse succeeded(String path) {
        return new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("duckdbPath", path, "filings", 12), null);
    }

    @Test
    void 적재가_끝나면_링크별_IR_수집_결과를_링크_표에_남긴다() {
        // #945: 수집기(#915)의 collected[*].ir.links. 실패한 링크는 이유를, 나머지는 성공으로 남긴다
        jdbc.update("insert into app.company_ir_link (company_id, fiscal_period, url, published_date, url_set_at)"
                + " select id, '2025Q3', 'https://ir.example.com/home', date '2025-11-05', timestamp '2026-01-01 00:00'"
                + " from app.company where corp_code = '00190321'");
        jdbc.update("insert into app.company_ir_link (company_id, fiscal_period, url, published_date, url_set_at)"
                + " select id, '2025Q2', 'https://ir.example.com/q2.pdf', date '2025-08-07', timestamp '2026-01-01 00:00'"
                + " from app.company where corp_code = '00190321'");
        try {
            service.start(admin);
            ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("duckdbPath", "duckdb/finance-9.duckdb",
                    "collected", Map.of("00190321", Map.of("ir", Map.of("links", Map.of("saved", 1, "failed", List.of(
                            Map.of("fiscal_period", "2025Q3", "url", "https://ir.example.com/home", "reason", "not_pdf"))))))),
                    null);

            service.pollUnfinished();

            assertThat(jdbc.queryForList("select fiscal_period, last_status, coalesce(last_reason, '') as reason"
                    + " from app.company_ir_link order by fiscal_period")).containsExactly(
                    Map.of("fiscal_period", "2025Q2", "last_status", "OK", "reason", ""),
                    Map.of("fiscal_period", "2025Q3", "last_status", "FAILED", "reason", "not_pdf"));
        } finally {
            jdbc.update("delete from app.company_ir_link");
        }
    }

    @Test
    void 성공하면_알림용_요약을_실행에_저장한다() {
        DataSyncRun run = service.start(admin).run();
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", "duckdb/finance-9.duckdb", "filings", 126,
                        "collected", Map.of("00159023", Map.of("saved", 2, "exists", 30)),
                        "loaded", Map.of("news", Map.of("articles", 3812)),
                        "stages", Map.of("news", "rebuilt"),
                        "timings", List.of(Map.of("step", "collect", "seconds", 12.5, "skipped", false))), null);

        service.pollUnfinished();

        com.telescope.research.datasync.dto.DataSyncReport report =
                DataSyncJson.readReport(runRepository.findById(run.getId()).orElseThrow().getReport());
        assertThat(report.filings()).isEqualTo(126);
        assertThat(report.collected("xbrl", "new")).isEqualTo(2);
        assertThat(report.loaded("news", "articles")).isEqualTo(3812);
        assertThat(report.stages()).containsEntry("news", "rebuilt");
        assertThat(report.seconds("collect")).isEqualTo(12.5);
    }

    @Test
    void 문서_단계에_경고가_있어도_재무_판을_켜고_이력에_경고를_저장한다() {
        DataSyncRun run = service.start(admin).run();
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", "duckdb/finance-7.duckdb", "failedSteps", List.of("documents", "repair"),
                        "rawOnly", 2, "parsePending", 3), null);

        service.pollUnfinished();

        DataSyncRunResponse shown = service.recentRuns().getFirst();
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.active()).isTrue();
        assertThat(shown.errorMessage()).isNull();
        assertThat(shown.warnings().failedSteps()).containsExactly("documents", "repair");
        assertThat(shown.warnings().rawOnly()).isEqualTo(2);
        assertThat(shown.warnings().parsePending()).isEqualTo(3);
        assertThat(runRepository.findById(run.getId()).orElseThrow().getWarnings()).contains("parsePending");
        assertThat(service.describe(runRepository.findById(run.getId()).orElseThrow()).warnings())
                .isEqualTo(shown.warnings());
        assertThat(service.pollUnfinished()).isZero();
    }

    @Test
    void 수시공시와_선이_실패해도_재무_판을_켜고_경고로_남긴다() {
        service.start(admin);
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", "duckdb/finance-8.duckdb", "failedSteps", List.of("disclosures", "links")), null);

        service.pollUnfinished();

        DataSyncRunResponse shown = service.recentRuns().getFirst();
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.active()).isTrue();  // 수시공시·선도 판 유지 조건(S20)에 들지 않는다(#512)
        assertThat(shown.warnings().failedSteps()).containsExactly("disclosures", "links");
        assertThat(shown.warnings().versionKept()).isFalse();
    }

    @Test
    void 뉴스와_시세가_실패해도_재무_판을_켜고_경고로_남긴다() {
        service.start(admin);
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", "duckdb/finance-8.duckdb", "failedSteps", List.of("news", "market")), null);

        service.pollUnfinished();

        DataSyncRunResponse shown = service.recentRuns().getFirst();
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.active()).isTrue();  // 뉴스·시세는 판 유지 조건(S20)에 들지 않는다
        assertThat(shown.warnings().failedSteps()).containsExactly("news", "market");
        assertThat(shown.warnings().versionKept()).isFalse();
    }

    @Test
    void 모르는_단계는_계약_위반이라_판을_켜지_않는다() {
        DataSyncRun run = service.start(admin).run();
        ai.status = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", "duckdb/finance-9.duckdb", "failedSteps", List.of("weather")), null);

        service.pollUnfinished();

        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(service.activeVersion()).isEmpty();
    }

    @Test
    void 경고_필드가_없는_기존_작업_결과도_활성화할_수_있다() {
        DataSyncRun run = service.start(admin).run();
        assertThat(service.recentRuns().getFirst().warnings()).isNull();
        ai.status = succeeded("duckdb/finance-7.duckdb");

        service.pollUnfinished();

        assertThat(service.activeVersion().orElseThrow().getDataSyncRunId()).isEqualTo(run.getId());
        assertThat(service.recentRuns().getFirst().warnings().failedSteps()).isEmpty();
        assertThat(service.recentRuns().getFirst().warnings().rawOnly()).isZero();
        assertThat(service.recentRuns().getFirst().warnings().parsePending()).isZero();
    }

    @Test
    void 경고_형식이_잘못되면_판_전환과_경고_저장을_함께_되돌린다() {
        DataSyncRun first = service.start(admin).run();
        ai.status = succeeded("duckdb/finance-first.duckdb");
        service.pollUnfinished();
        DataSyncRun next = service.start(admin).run();
        ai.status = new JobStatusResponse("ext-2", AiJobStatus.SUCCEEDED,
                Map.of("duckdbPath", "duckdb/finance-next.duckdb", "rawOnly", -1), null);

        service.pollUnfinished();

        assertThat(service.activeVersion().orElseThrow().getDataSyncRunId()).isEqualTo(first.getId());
        assertThat(runRepository.findById(next.getId()).orElseThrow().getWarnings()).isNull();
        assertThat(jobRepository.findById(next.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 준비된_공용_문서를_등록해_새_판에_묶고_임베딩_모델을_남긴다() {
        DataSyncRun run = service.start(admin).run();
        ai.status = withDocuments("duckdb/finance-7.duckdb", "m@c1", List.of(
                document("dart:20260515000123", "dart:20260515000123@aaa", "00159023", "DART", "2026-05-15", null, true),
                document("ir:00190321:1Q26", "ir:00190321:1Q26@bbb", "00190321", "IR", "2026-05-08", null, true),
                // 잠정실적 글은 원본 파일이 따로 없어 지문이 빈 문자열로 온다
                with(document("prelim:20260430000077", "prelim:20260430000077@ccc", "00159023", "PRELIM", "2026-04-30",
                        null, true), "sha256", ""),
                document("dart:20260101000001", null, "00159023", "DART", "2026-01-01", null, false),
                // 사유에 예외 원문·경로가 섞여 오면 코드로 바꾼다
                with(document("ir:00159023:4Q25", null, "00159023", "IR", "2026-02-01", null, false),
                        "reason", "load_failed:/work/raw/ir/secret.pdf Boom")));

        service.pollUnfinished();

        DataVersion version = service.activeVersion().orElseThrow();
        assertThat(version.getDataSyncRunId()).isEqualTo(run.getId());
        assertThat(version.getEmbed()).isEqualTo("m@c1");
        List<DocumentVersion> registered = documentVersionRepository.findWithDocumentByIdIn(
                versionDocumentRepository.findByDataVersionId(version.getId()).stream()
                        .map(DataVersionDocument::getDocumentVersionId).toList());
        assertThat(registered).extracting(DocumentVersion::getDocVersion)
                .containsExactlyInAnyOrder("dart:20260515000123@aaa", "ir:00190321:1Q26@bbb", "prelim:20260430000077@ccc");
        assertThat(registered).filteredOn(v -> v.getDocVersion().startsWith("prelim:")).singleElement()
                .satisfies(v -> {
                    assertThat(v.getSha256()).isNull();
                    assertThat(v.getSource()).isEqualTo("DART 전자공시");
                });
        assertThat(registered).filteredOn(v -> v.getDocVersion().startsWith("ir:")).singleElement().satisfies(v -> {
            assertThat(v.getDocument().getCompany()).isEqualTo("KT");
            assertThat(v.getDocument().getDocumentType()).isEqualTo("IR");
            assertThat(v.getDocument().getDocumentKey()).isEqualTo("ir:00190321:1Q26");
            assertThat(v.getSource()).isEqualTo("회사 IR");
            assertThat(v.getPublishedDate()).isEqualTo(LocalDate.of(2026, 5, 8));
            assertThat(v.getFileStorageKey()).isNull();
            assertThat(v.getUploadedBy()).isNull();
            assertThat(v.getCanvasId()).isNull();
            assertThat(v.getJobId()).isEqualTo(run.getJobId());
            assertThat(v.getVersionNo()).isEqualTo(1);
        });
        assertThat(service.recentRuns().getFirst().warnings().notReadyDocuments()).containsExactly(
                new DataSyncWarnings.NotReadyDocument("dart:20260101000001", null, "DART", "stored_count_mismatch"),
                new DataSyncWarnings.NotReadyDocument("ir:00159023:4Q25", null, "IR", "unknown"));
        // 받은 목록 전체(준비·실패, 원본·문서 JSON 위치)는 실행 이력에 추적용으로 남는다
        String history = runRepository.findById(run.getId()).orElseThrow().getDocuments();
        assertThat(history).contains("\"sourceFile\": \"dart/00159023/dart:20260515000123.zip\"")
                .contains("\"docJson\": \"versions/dart_20260515000123@aaa.json\"")
                .contains("dart:20260101000001");
    }

    @Test
    void 다음_배치는_같은_내용_버전을_재사용하고_바뀐_내용은_같은_문서의_다음_버전이다() {
        service.start(admin);
        ai.status = withDocuments("duckdb/finance-1.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, true),
                document("ir:00159023:B", "ir:00159023:B@v1", "00159023", "IR", "2026-02-01", null, true)));
        service.pollUnfinished();
        DataVersion first = service.activeVersion().orElseThrow();
        Long reusedId = documentVersionRepository.findWithDocumentByDocVersionIn(List.of("dart:A@v1")).getFirst().getId();

        service.start(admin);
        // 정정공시가 나와 A는 종료일이 생겼다(내용 버전은 그대로), B는 내용이 바뀌었다
        ai.status = withDocuments("duckdb/finance-2.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", "2026-04-20", true),
                document("ir:00159023:B", "ir:00159023:B@v2", "00159023", "IR", "2026-02-01", null, true)));
        service.pollUnfinished();
        DataVersion second = service.activeVersion().orElseThrow();

        assertThat(second.getId()).isNotEqualTo(first.getId());
        Map<Long, DataVersionDocument> members = versionDocumentRepository.findByDataVersionId(second.getId()).stream()
                .collect(java.util.stream.Collectors.toMap(DataVersionDocument::getDocumentVersionId, m -> m));
        assertThat(members).containsKey(reusedId);
        assertThat(members.get(reusedId).getValidTo()).isEqualTo(LocalDate.of(2026, 4, 20));
        // 이전 판의 목록은 그대로다(종료일 없음)
        assertThat(versionDocumentRepository.findByDataVersionId(first.getId()))
                .filteredOn(m -> m.getDocumentVersionId().equals(reusedId)).singleElement()
                .satisfies(m -> assertThat(m.getValidTo()).isNull());
        DocumentVersion changed = documentVersionRepository.findWithDocumentByDocVersionIn(List.of("ir:00159023:B@v2")).getFirst();
        assertThat(changed.getVersionNo()).isEqualTo(2);
        assertThat(members).containsKey(changed.getId()).hasSize(2);
        assertThat(jdbc.queryForObject("select count(*) from app.document where document_key is not null", Integer.class))
                .isEqualTo(2);
    }

    @Test
    void 요약은_이미_등록한_내용_버전에도_붙고_같은_요약_버전은_한_번만_쌓인다() {
        Map<String, Object> plain = document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, true);
        Map<String, Object> first = with(with(plain, "summary", "첫 요약"), "summaryVersion", "s1");
        Map<String, Object> second = with(with(plain, "summary", "새 요약"), "summaryVersion", "s2");

        for (Map<String, Object> item : List.of(plain, first, first, second)) {
            service.start(admin);
            ai.status = withDocuments("duckdb/finance-1.duckdb", "m@c1", List.of(item));
            service.pollUnfinished();
        }

        assertThat(jdbc.queryForList("select summary from app.document_summary order by id", String.class))
                .containsExactly("첫 요약", "새 요약");
    }

    @Test
    void 공시와_IR이_모두_실패하면_지금_판을_유지하고_다음_성공에서_바꾼다() {
        service.start(admin);
        ai.status = withDocuments("duckdb/finance-1.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, true)));
        service.pollUnfinished();
        DataVersion first = service.activeVersion().orElseThrow();

        // 잠정실적 글만 성공해도 공시·IR은 모두 실패한 것이다
        DataSyncRun failed = service.start(admin).run();
        ai.status = withDocuments("duckdb/finance-2.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, false),
                document("prelim:B", "prelim:B@v1", "00159023", "PRELIM", "2026-04-30", null, true)));
        service.pollUnfinished();

        assertThat(service.activeVersion().orElseThrow().getId()).isEqualTo(first.getId());
        DataSyncRunResponse shown = service.recentRuns().getFirst();
        assertThat(shown.id()).isEqualTo(failed.getId());
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.dataVersionId()).isNull();
        assertThat(shown.warnings().notReadyDocuments()).hasSize(1);
        assertThat(shown.warnings().versionKept()).isTrue();

        // 문서 정보가 전혀 없는 이전 worker 결과여도 유지한 이유가 이력에 남는다
        service.start(admin);
        ai.status = succeeded("duckdb/finance-old-worker.duckdb");
        service.pollUnfinished();
        assertThat(service.activeVersion().orElseThrow().getId()).isEqualTo(first.getId());
        assertThat(service.recentRuns().getFirst().warnings().versionKept()).isTrue();

        // 일부만 실패하면 새 판으로 바꾼다
        DataSyncRun next = service.start(admin).run();
        ai.status = withDocuments("duckdb/finance-3.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, false),
                document("ir:C", "ir:C@v1", "00159023", "IR", "2026-02-01", null, true)));
        service.pollUnfinished();
        assertThat(service.activeVersion().orElseThrow().getDataSyncRunId()).isEqualTo(next.getId());
        assertThat(service.recentRuns().getFirst().warnings().versionKept()).isFalse();
    }

    @Test
    void 지금_판에도_공시와_IR이_없으면_문서가_모두_실패해도_새_판을_켠다() {
        service.start(admin);
        ai.status = succeeded("duckdb/finance-1.duckdb");
        service.pollUnfinished();

        DataSyncRun next = service.start(admin).run();
        ai.status = withDocuments("duckdb/finance-2.duckdb", "m@c1", List.of(
                document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, false)));
        service.pollUnfinished();

        assertThat(service.activeVersion().orElseThrow().getDataSyncRunId()).isEqualTo(next.getId());
    }

    static java.util.stream.Stream<Arguments> invalidDocuments() {
        Map<String, Object> ok = document("dart:A", "dart:A@v1", "00159023", "DART", "2026-03-02", null, true);
        return java.util.stream.Stream.of(
                Arguments.of("내용 버전이 문서 키로 시작하지 않음", "m@c1", List.of(with(ok, "docVersion", "dart:B@v1"))),
                Arguments.of("이름이 없는 회사", "m@c1", List.of(with(ok, "corpCode", "99999999"))),
                Arguments.of("모르는 문서 종류", "m@c1", List.of(with(ok, "docType", "NEWS"))),
                Arguments.of("발행일 형식", "m@c1", List.of(with(ok, "publishedDate", "2026/03/02"))),
                Arguments.of("준비 여부가 없음", "m@c1", List.of(with(ok, "ready", null))),
                Arguments.of("준비된 문서에 모델 없음", null, List.of(ok)));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("invalidDocuments")
    void 문서_목록이_계약과_다르면_판_전환과_문서_등록을_함께_되돌린다(String name, String embed, List<Map<String, Object>> documents) {
        DataSyncRun first = service.start(admin).run();
        ai.status = succeeded("duckdb/finance-first.duckdb");
        service.pollUnfinished();
        DataSyncRun next = service.start(admin).run();
        ai.status = withDocuments("duckdb/finance-next.duckdb", embed, documents);

        service.pollUnfinished();

        assertThat(service.activeVersion().orElseThrow().getDataSyncRunId()).isEqualTo(first.getId());
        assertThat(runRepository.findById(next.getId()).orElseThrow().getWarnings()).isNull();
        assertThat(jobRepository.findById(next.getJobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(jdbc.queryForObject("select count(*) from app.document_version where doc_version is not null",
                Integer.class)).isZero();
    }

    private static JobStatusResponse withDocuments(String path, String embed, List<Map<String, Object>> documents) {
        Map<String, Object> result = new java.util.HashMap<>();
        result.put("duckdbPath", path);
        result.put("embed", embed);
        result.put("documentList", documents);
        return new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, result, null);
    }

    /** 적재 결과 목록의 문서 항목 하나(ai 계약 document-loading.md 5.4 모양). */
    private static Map<String, Object> document(String key, String docVersion, String corpCode, String type,
                                                String publishedDate, String validTo, boolean ready) {
        Map<String, Object> item = new java.util.HashMap<>();
        item.put("documentKey", key);
        item.put("docVersion", docVersion);
        item.put("corpCode", corpCode);
        item.put("docType", type);
        item.put("title", "제목 " + key);
        item.put("publishedDate", publishedDate);
        item.put("validTo", validTo);
        item.put("sha256", "ab".repeat(32));
        item.put("sourceFile", "dart/" + corpCode + "/" + key + ".zip");
        item.put("docJson", docVersion == null ? null : "versions/" + docVersion.replace(':', '_') + ".json");
        item.put("ready", ready);
        item.put("reason", ready ? null : "stored_count_mismatch");
        return item;
    }

    private static Map<String, Object> with(Map<String, Object> item, String field, Object value) {
        Map<String, Object> copy = new java.util.HashMap<>(item);
        copy.put(field, value);
        return copy;
    }

    @TestConfiguration
    static class TestBeans {

        @Bean
        MutableClock clock() {
            return new MutableClock();
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        @Bean
        FakeAi fakeAi() {
            return new FakeAi();
        }

        @Bean
        DataSyncReporterTest.RecordingSlack recordingSlack() {
            return new DataSyncReporterTest.RecordingSlack();
        }
    }

    /** 시간을 앞으로 돌릴 수 있는 시계. 각 테스트 앞뒤({@code clean})에서 {@link #TODAY} 0시로 되돌린다. */
    static class MutableClock extends Clock {

        private volatile Instant now;

        MutableClock() {
            reset();
        }

        void reset() {
            now = TODAY.atStartOfDay(ZoneId.systemDefault()).toInstant();
        }

        void advance(Duration duration) {
            now = now.plus(duration);
        }

        @Override
        public ZoneId getZone() {
            return ZoneId.systemDefault();
        }

        @Override
        public Clock withZone(ZoneId zone) {
            throw new UnsupportedOperationException();
        }

        @Override
        public Instant instant() {
            return now;
        }
    }

    /** 적재 시작 응답과 상태 응답을 정할 수 있는 ai 서비스 대역. 동시 호출에 안전하다. */
    static class FakeAi implements PythonAiClient {

        final List<DataSyncRequest> started = new CopyOnWriteArrayList<>();
        final AtomicInteger seq = new AtomicInteger();
        volatile RuntimeException startError;
        volatile JobStatusResponse status;

        /** 상태 조회가 던질 예외. 워커에 닿지 못하는 경우를 흉내 낸다(#874). */
        volatile RuntimeException statusError;

        void reset() {
            started.clear();
            seq.set(0);
            startError = null;
            statusError = null;
            status = new JobStatusResponse("ext-1", AiJobStatus.RUNNING, null, null);
        }

        @Override
        public JobStartResponse startDataSync(DataSyncRequest request) {
            started.add(request);
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-" + seq.incrementAndGet());
        }

        @Override
        public JobStatusResponse getJobStatus(com.telescope.research.job.entity.JobType jobType, String jobId) {
            if (statusError != null) {
                throw statusError;
            }
            return status;
        }

        @Override
        public JobStartResponse startDocumentPreparation(DocumentPreparationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startAnalysis(AnalysisRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startSummary(com.telescope.research.infra.python.SummaryRequest request) {
            throw new UnsupportedOperationException();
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
        public JobStartResponse startEvaluation(com.telescope.research.infra.python.EvaluationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override

        public JobStartResponse startCardPlan(com.telescope.research.infra.python.CardPlanRequest request) {

            throw new UnsupportedOperationException();

        }


        @Override
        public JobStartResponse startPrediction(PredictionRequest request) {
            throw new UnsupportedOperationException();
        }
    }
}
