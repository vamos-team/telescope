package com.telescope.research.analysis.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;

import java.time.LocalDate;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 질문 근거 범위: 분석 결과에 남은, 넘긴 주장의 근거만 인정한다(A21). */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, AnalysisEvidenceService.class})
class AnalysisEvidenceServiceTest {

    @Autowired AnalysisEvidenceService service;
    @Autowired AnalysisRunRepository runRepository;
    @Autowired JobRepository jobRepository;

    @Test
    void 넘긴_주장의_근거만_질문_근거로_인정한다() {
        AnalysisRun run = AnalysisRun.start(1L, 0L, "{\"cards\": [{\"kind\": \"table\", \"tableId\": \"T\", \"rows\": [1, 2], \"cols\": [0]}]}",
                "[]", LocalDate.of(2026, 3, 31), null, jobRepository.save(Job.create(JobType.ANALYSIS)).getId(), 3L, null);
        run.complete("""
                {"schemaVersion": 1, "review": {"claims": [
                  {"id": "c1", "evidence": [{"cite": "[T#r1c0]", "publishedDate": "2026-03-10"}]},
                  {"id": "c2", "evidence": [{"cite": "[T#r2c0]", "publishedDate": "2026-03-10"}]}
                ]}}""", 0);
        Long id = runRepository.save(run).getId();

        QuestionScope scope = service.questionScope(id, List.of("c1"));

        assertThat(scope.allows("[T#r1c0]")).isTrue();
        // 캔버스에 있어도 넘기지 않은 주장의 근거는 인정하지 않는다
        assertThat(scope.allows("[T#r2c0]")).isFalse();
        assertThatThrownBy(() -> service.questionScope(999_999_999L, List.of("c1")))
                .isInstanceOf(IllegalStateException.class);
    }
}
