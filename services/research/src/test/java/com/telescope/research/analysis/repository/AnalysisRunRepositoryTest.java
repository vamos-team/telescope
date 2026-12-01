package com.telescope.research.analysis.repository;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;

import java.time.LocalDate;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * V20이 적용된 PostgreSQL에서 {@code ddl-auto: validate}를 통과하고, 분석 실행의 JSON 컬럼과
 * 비어 있을 수 있는 재무 데이터 판이 그대로 저장·조회되는지 확인한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class})
class AnalysisRunRepositoryTest {

    @Autowired AnalysisRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JdbcTemplate jdbc;
    @Autowired EntityManager em;

    @Test
    void 재무_데이터_판_없이_저장하고_결과는_한_번만_채운다() {
        AnalysisRun run = runRepository.saveAndFlush(run(5L));
        em.clear();

        AnalysisRun found = runRepository.findByJobId(run.getJobId()).orElseThrow();
        assertThat(found.getDataVersionId()).isNull();
        assertThat(found.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(found.getCanvasSnapshot()).contains("\"cards\"");
        assertThat(found.getCanvasWarnings()).isEqualTo("[\"비교 카드 c9의 원본 카드가 없습니다.\"]");
        assertThat(found.getResult()).isNull();

        found.complete("{\"schemaVersion\": 1, \"review\": {}}", 2);
        runRepository.saveAndFlush(found);
        em.clear();

        AnalysisRun completed = runRepository.findById(run.getId()).orElseThrow();
        assertThat(completed.getResult()).contains("schemaVersion");
        assertThat(completed.getDroppedCiteCount()).isEqualTo(2);
        assertThatThrownBy(() -> completed.complete("{}", 0)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void 캔버스의_목록은_최근_것부터_목록_필드만_읽는다() {
        AnalysisRun first = runRepository.save(run(7L));
        Long second = runRepository.save(run(7L)).getId();
        runRepository.saveAndFlush(run(8L));
        em.clear();

        List<AnalysisRunSummary> summaries = runRepository.findSummariesByCanvasId(7L);
        assertThat(summaries).extracting(AnalysisRunSummary::id).containsExactly(second, first.getId());
        AnalysisRunSummary last = summaries.getLast();
        assertThat(last.jobId()).isEqualTo(first.getJobId());
        assertThat(last.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(last.requestedBy()).isEqualTo(3L);
        assertThat(last.canvasLastSeq()).isEqualTo(120L);
        assertThat(last.userInput()).isNull();
        assertThat(last.createdAt()).isNotNull();
    }

    @Test
    void 쓰지_않던_근거_점검_테이블은_없다() {
        Integer count = jdbc.queryForObject("select count(*) from information_schema.tables"
                + " where table_schema = 'app' and table_name = 'analysis_finding'", Integer.class);
        assertThat(count).isZero();
    }

    private AnalysisRun run(Long canvasId) {
        Long jobId = jobRepository.save(Job.create(JobType.ANALYSIS)).getId();
        return AnalysisRun.start(canvasId, 120L, "{\"cards\": [], \"links\": []}",
                "[\"비교 카드 c9의 원본 카드가 없습니다.\"]", LocalDate.of(2026, 3, 31), null, jobId, 3L, null);
    }
}
