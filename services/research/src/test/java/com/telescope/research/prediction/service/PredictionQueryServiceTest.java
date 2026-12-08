package com.telescope.research.prediction.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.dto.QuestionResult;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
import com.telescope.research.job.service.JobTransports;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 분석 하나 조회에 붙는 질문 생성 결과: 최근 실행의 진행 상태와, 최근에 성공한 실행의 질문·가정. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, PredictionQueryService.class, JobService.class, JobTransports.class,
        PredictionQueryServiceTest.TestBeans.class})
class PredictionQueryServiceTest {

    private static final LocalDateTime NOW = LocalDateTime.of(2026, 12, 1, 10, 0);

    @Autowired PredictionQueryService queryService;
    @Autowired PredictionRunRepository predictionRepository;
    @Autowired AnalysisRunRepository analysisRepository;
    @Autowired JobRepository jobRepository;

    @Test
    void 질문을_만든_적이_없으면_모두_비어_있다() {
        assertThat(queryService.of(analysis())).isEqualTo(QuestionResult.NONE);
    }

    @Test
    void 성공한_실행이_없으면_진행_중이어도_모두_null이다() {
        Long analysisId = analysis();
        run(analysisId, JobStatus.RUNNING, null);
        run(analysisId, JobStatus.FAILED, null);

        assertThat(queryService.of(analysisId)).isEqualTo(QuestionResult.NONE);
    }

    @Test
    void 다시_만드는_중이거나_실패해도_가장_최근에_성공한_실행의_결과를_보인다() {
        Long analysisId = analysis();
        run(analysisId, JobStatus.SUCCEEDED, """
                {"schemaVersion": 1, "questions": [{"id": "q1", "q": "예전 질문"}], "assumptions": []}""");
        run(analysisId, JobStatus.SUCCEEDED, """
                {"schemaVersion": 1, "report": {"title": "최근 리포트", "summary": "요지", "sections": []},
                 "questions": [{"id": "q1", "q": "최근 질문"}],
                 "assumptions": [{"id": "a1", "tag": "da"}],
                 "meta": {"signals": {"surprise": 0.3, "missingInputs": ["주가", "직전 리포트"]}}}""");
        run(analysisId, JobStatus.FAILED, null);
        run(analysisId, JobStatus.RUNNING, null);

        QuestionResult result = queryService.of(analysisId);

        assertThat(result.report()).isEqualTo(Map.of("title", "최근 리포트", "summary", "요지", "sections", List.of()));
        assertThat(result.questions()).containsExactly(Map.of("id", "q1", "q", "최근 질문"));
        assertThat(result.assumptions()).containsExactly(Map.of("id", "a1", "tag", "da"));
        assertThat(result.missingInputs()).containsExactly("주가", "직전 리포트");
    }

    @Test
    void 성공했는데_질문이_0개면_빈_목록이고_빠진_입력이_없으면_null이다() {
        Long analysisId = analysis();
        run(analysisId, JobStatus.SUCCEEDED, """
                {"schemaVersion": 1, "questions": [], "assumptions": []}""");

        QuestionResult result = queryService.of(analysisId);

        assertThat(result.questions()).isEmpty();
        assertThat(result.assumptions()).isEmpty();
        // 리포트가 없는 이전 결과는 null
        assertThat(result.report()).isNull();
        // 빠진 입력이 없으면 null(화면은 배열이 오면 안내 줄을 그린다)
        assertThat(result.missingInputs()).isNull();
    }

    private Long analysis() {
        return analysisRepository.save(AnalysisRun.start(1L, 0L, "{\"cards\": []}", "[]", LocalDate.of(2026, 3, 31),
                null, jobRepository.save(Job.create(JobType.ANALYSIS)).getId(), 3L, null)).getId();
    }

    private PredictionRun run(Long analysisId, JobStatus status, String result) {
        Job job = Job.create(JobType.PREDICTION);
        if (status != JobStatus.QUEUED) {
            job.assignExternalJobId("ext-" + System.nanoTime());
            job.start(NOW);
        }
        if (status == JobStatus.SUCCEEDED) {
            job.succeed(NOW);
        } else if (status == JobStatus.FAILED) {
            job.fail("실패", NOW);
        }
        Long jobId = jobRepository.save(job).getId();
        PredictionRun run = PredictionRun.start(analysisId, LocalDate.of(2026, 3, 31), jobId, 3L, "[\"c1\"]");
        if (result != null) {
            run.complete(result, 0);
        }
        return predictionRepository.save(run);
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
        PythonAiClient pythonAiClient() {
            return Mockito.mock(PythonAiClient.class);
        }
    }
}
