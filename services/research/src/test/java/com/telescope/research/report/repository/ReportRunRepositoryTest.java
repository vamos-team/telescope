package com.telescope.research.report.repository;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.report.entity.Report;
import com.telescope.research.report.entity.ReportRun;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;

import java.time.LocalDate;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * V42가 적용된 PostgreSQL에서 {@code ddl-auto: validate}를 통과하고, 보고서 한 행과 묶음마다의 실행이 그대로 저장·조회되는지
 * 확인한다(#830). 재무 데이터 판이 없어도 보고서를 만든다(ai-contract 2.21).
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class})
class ReportRunRepositoryTest {

    @Autowired ReportRepository reportRepository;
    @Autowired ReportRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired EntityManager em;

    @Test
    void 판_없이_보고서와_묶음_실행_둘을_저장하고_작업과_묶음_차례로_찾는다() {
        Report report = reportRepository.saveAndFlush(Report.start(5L, 120L,
                "{\"quarter\": \"2026년 4분기\", \"cards\": [], \"links\": []}", LocalDate.of(2026, 12, 31), null, "[]",
                "[\"b\", \"a\"]", 7L, "web"));
        ReportRun second = runRepository.save(run(report.getId(), 1, "b"));
        ReportRun first = runRepository.save(run(report.getId(), 0, "a"));
        runRepository.flush();
        em.clear();

        Report found = reportRepository.findById(report.getId()).orElseThrow();
        assertThat(found.getDataVersionId()).isNull();
        assertThat(found.getBundleKeys()).contains("\"a\"");
        assertThat(runRepository.findByReportIdOrderByBundleIndex(report.getId()))
                .extracting(ReportRun::getBundleIndex).containsExactly(0, 1);
        assertThat(runRepository.findByJobId(second.getJobId()).orElseThrow().getBundleKey()).isEqualTo("b");
        assertThat(runRepository.findByJobId(first.getJobId()).orElseThrow().getResult()).isNull();
    }

    @Test
    void 결과는_한_번만_저장한다() {
        Report report = reportRepository.saveAndFlush(Report.start(5L, 1L, "{}", LocalDate.of(2026, 12, 31), null,
                "[]", "[]", 7L, "web"));
        ReportRun run = runRepository.saveAndFlush(run(report.getId(), 0, "a"));
        em.clear();

        ReportRun found = runRepository.findById(run.getId()).orElseThrow();
        found.complete("{\"schemaVersion\": 1}");
        runRepository.saveAndFlush(found);
        em.clear();

        ReportRun completed = runRepository.findById(run.getId()).orElseThrow();
        assertThat(completed.getResult()).contains("schemaVersion");
        assertThatThrownBy(() -> completed.complete("{}")).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void 캔버스의_보고서는_최근_것부터() {
        Long older = reportRepository.save(Report.start(5L, 1L, "{}", LocalDate.of(2026, 12, 31), null, "[]", "[]", 7L,
                "web")).getId();
        Long newer = reportRepository.save(Report.start(5L, 2L, "{}", LocalDate.of(2026, 12, 31), null, "[]", "[]", 7L,
                "web")).getId();
        reportRepository.save(Report.start(6L, 1L, "{}", LocalDate.of(2026, 12, 31), null, "[]", "[]", 7L, "web"));

        assertThat(reportRepository.findByCanvasIdOrderByIdDesc(5L)).extracting(Report::getId)
                .isEqualTo(List.of(newer, older));
    }

    private ReportRun run(Long reportId, int bundleIndex, String key) {
        Long jobId = jobRepository.save(Job.create(JobType.REPORT)).getId();
        return ReportRun.start(reportId, bundleIndex, key, "묶음 " + key, "[\"m1\"]", jobId);
    }
}
