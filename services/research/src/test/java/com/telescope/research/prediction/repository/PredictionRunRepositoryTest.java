package com.telescope.research.prediction.repository;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.prediction.entity.PredictionRun;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;

import java.time.LocalDate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * V21이 적용된 PostgreSQL에서 {@code ddl-auto: validate}를 통과하고, 질문 생성 실행의 JSON 컬럼이
 * 그대로 저장·조회되는지 확인한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class})
class PredictionRunRepositoryTest {

    @Autowired PredictionRunRepository predictionRepository;
    @Autowired AnalysisRunRepository analysisRepository;
    @Autowired JobRepository jobRepository;
    @Autowired EntityManager em;

    @Test
    void 넘긴_주장을_저장하고_결과는_한_번만_채운다() {
        Long analysisId = analysis();
        PredictionRun run = predictionRepository.saveAndFlush(run(analysisId));
        em.clear();

        PredictionRun found = predictionRepository.findByJobId(run.getJobId()).orElseThrow();
        assertThat(found.getSelectedClaimIds()).isEqualTo("[\"c1\", \"c3\"]");
        assertThat(found.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(found.getResult()).isNull();

        found.complete("{\"schemaVersion\": 1, \"questions\": [], \"assumptions\": []}", 1);
        predictionRepository.saveAndFlush(found);
        em.clear();

        PredictionRun completed = predictionRepository.findById(run.getId()).orElseThrow();
        assertThat(completed.getResult()).contains("questions");
        assertThat(completed.getDroppedCiteCount()).isEqualTo(1);
        assertThatThrownBy(() -> completed.complete("{}", 0)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void 분석의_실행을_최근_것부터_읽는다() {
        Long analysisId = analysis();
        Long first = predictionRepository.save(run(analysisId)).getId();
        Long second = predictionRepository.save(run(analysisId)).getId();
        predictionRepository.save(run(analysis()));

        assertThat(predictionRepository.findByAnalysisRunIdOrderByIdDesc(analysisId))
                .extracting(PredictionRun::getId).containsExactly(second, first);
    }

    @Test
    void 번호와_작업_번호만_최근_것부터_읽는다() {
        Long analysisId = analysis();
        PredictionRun first = predictionRepository.save(run(analysisId));
        PredictionRun second = predictionRepository.save(run(analysisId));

        assertThat(predictionRepository.findRefsByAnalysisRunId(analysisId)).containsExactly(
                new PredictionRunRef(second.getId(), second.getJobId()),
                new PredictionRunRef(first.getId(), first.getJobId()));
    }

    private Long analysis() {
        Long jobId = jobRepository.save(Job.create(JobType.ANALYSIS)).getId();
        return analysisRepository.save(AnalysisRun.start(1L, 0L, "{\"cards\": []}", "[]",
                LocalDate.of(2026, 3, 31), null, jobId, 3L, null)).getId();
    }

    private PredictionRun run(Long analysisId) {
        Long jobId = jobRepository.save(Job.create(JobType.PREDICTION)).getId();
        return PredictionRun.start(analysisId, LocalDate.of(2026, 3, 31), jobId, 3L, "[\"c1\", \"c3\"]");
    }
}
