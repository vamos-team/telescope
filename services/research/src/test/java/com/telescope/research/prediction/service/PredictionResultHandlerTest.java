package com.telescope.research.prediction.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.analysis.service.AnalysisEvidenceService;
import com.telescope.research.analysis.service.EvidenceScope;
import com.telescope.research.analysis.service.QuestionScope;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRepository;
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
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.when;

/** 질문 생성 결과의 근거 확인(범위 C10, 가정의 기준 시점 C9), ID 부여, 저장. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, PredictionResultHandler.class,
        PredictionResultHandlerTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class PredictionResultHandlerTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final EvidenceScope SCOPE = EvidenceScope.of(JSON.readTree("""
            [{"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [3, 5], "cols": [0, 1]}]"""),
            List.of(41L));

    @Autowired PredictionResultHandler handler;
    @Autowired PredictionRunRepository predictionRepository;
    @Autowired AnalysisRunRepository analysisRepository;
    @Autowired JobRepository jobRepository;
    @Autowired AnalysisEvidenceService analysisEvidence;
    @Autowired TransactionTemplate tx;

    @BeforeEach
    void setUp() {
        Mockito.reset(analysisEvidence);
        when(analysisEvidence.evidenceScope(anyLong())).thenReturn(SCOPE);
        // 질문 근거: 허용 문서(41)와 넘긴 주장 c1의 근거(r3c1)만 인정한다
        when(analysisEvidence.questionScope(anyLong(), any())).thenReturn(
                QuestionScope.of(List.of(41L), List.of("[SKT_2026Q1_is#r3c1]")));
    }

    @Test
    void 범위_밖_근거와_기준_시점_뒤_가정을_빼고_질문과_가정에_ID를_붙여_저장한다() {
        PredictionRun run = run();

        save(run, """
                {"schemaVersion": 1,
                 "questions": [
                   {"q": "감가상각비 증가 폭은?", "level": "높음", "cite": ["[SKT_2026Q1_is#r3c1]", "[doc:99]"]},
                   {"q": "근거가 모두 밖인 질문", "level": "보통", "cite": ["[c_01]"]},
                   {"q": "근거가 없는 질문", "level": "보통"},
                   {"q": "주장 근거가 아닌 표 셀(기준 시점 확인 불가)", "level": "보통", "cite": ["[SKT_2026Q1_is#r5c0]"]},
                   {"id": "ai-7", "q": "문서 근거 질문", "level": "보통", "cite": ["[doc:41]"]}
                 ],
                 "assumptions": [
                   {"tag": "da", "name": "감가상각비", "value": 1, "cite": "[SKT_2026Q1_is#r5c0]", "publishedDate": "2026-03-18"},
                   {"tag": "capex", "name": "CapEx", "value": 2, "cite": "[SKT_2026Q1_is#r5c0]", "publishedDate": "2026-05-14"},
                   {"tag": "x", "name": "범위 밖", "value": 3, "cite": "[doc:99]", "publishedDate": "2026-02-01"},
                   {"tag": "y", "name": "발행일 없음", "value": 4, "cite": "[doc:41]"}
                 ],
                 "meta": {"signals": {"surprise": 0.3}, "warnings": ["주가 자료가 없습니다."]}}
                """);

        PredictionRun saved = predictionRepository.findById(run.getId()).orElseThrow();
        // 질문 근거 3개(doc:99, c_01, 주장 근거가 아닌 r5c0) + 근거 없는 질문 1 + 가정 3개
        assertThat(saved.getDroppedCiteCount()).isEqualTo(7);
        JsonNode result = JSON.readTree(saved.getResult());
        assertThat(result.path("questions")).extracting(q -> q.path("id").asString() + ":" + q.path("q").asString())
                .containsExactly("q1:감가상각비 증가 폭은?", "q2:문서 근거 질문");
        assertThat(result.path("questions").get(0).path("cite")).extracting(JsonNode::asString)
                .containsExactly("[SKT_2026Q1_is#r3c1]");
        assertThat(result.path("assumptions")).extracting(a -> a.path("id").asString() + ":" + a.path("tag").asString())
                .containsExactly("a1:da");
        assertThat(result.path("meta").path("signals").path("surprise").asDouble()).isEqualTo(0.3);
    }

    @Test
    void 리포트_절도_질문과_같은_범위로_거르고_근거가_남지_않은_절은_뺀다() {
        PredictionRun run = run();

        save(run, """
                {"schemaVersion": 1,
                 "report": {"title": "수수료 부담 속 AI 투자 검증", "summary": "요지",
                   "sections": [
                     {"heading": "수수료", "body": "본문1", "cite": ["[SKT_2026Q1_is#r3c1]", "[doc:99]"]},
                     {"heading": "범위 밖", "body": "본문2", "cite": ["[c_01]"]},
                     {"heading": "근거 없음", "body": "본문3"},
                     {"heading": "문서", "body": "본문4", "cite": ["[doc:41]"]}
                   ]},
                 "questions": [], "assumptions": []}
                """);

        PredictionRun saved = predictionRepository.findById(run.getId()).orElseThrow();
        // 절 근거 2개(doc:99, c_01) + 근거 목록 없는 절 1
        assertThat(saved.getDroppedCiteCount()).isEqualTo(3);
        JsonNode report = JSON.readTree(saved.getResult()).path("report");
        assertThat(report.path("title").asString()).isEqualTo("수수료 부담 속 AI 투자 검증");
        assertThat(report.path("sections")).extracting(sec -> sec.path("heading").asString())
                .containsExactly("수수료", "문서");
        assertThat(report.path("sections").get(0).path("cite")).extracting(JsonNode::asString)
                .containsExactly("[SKT_2026Q1_is#r3c1]");
    }

    @Test
    void 리포트가_객체가_아니면_비우고_센다() {
        PredictionRun run = run();

        save(run, """
                {"schemaVersion": 1, "report": "리포트", "questions": [], "assumptions": []}""");

        PredictionRun saved = predictionRepository.findById(run.getId()).orElseThrow();
        assertThat(saved.getDroppedCiteCount()).isEqualTo(1);
        assertThat(JSON.readTree(saved.getResult()).path("report").isNull()).isTrue();
    }

    @Test
    void 목록_자리에_목록이_아닌_값이_오면_비우고_센다() {
        PredictionRun run = run();

        save(run, """
                {"schemaVersion": 1, "questions": {"q": "하나"}, "assumptions": "없음"}""");

        PredictionRun saved = predictionRepository.findById(run.getId()).orElseThrow();
        assertThat(saved.getDroppedCiteCount()).isEqualTo(2);
        JsonNode result = JSON.readTree(saved.getResult());
        assertThat(result.path("questions").isArray()).isTrue();
        assertThat(result.path("questions").isEmpty()).isTrue();
        assertThat(result.path("assumptions").isEmpty()).isTrue();
    }

    @Test
    void 질문과_가정이_없는_결과는_받은_그대로_저장한다() {
        PredictionRun run = run();

        tx.executeWithoutResult(s -> handler.saveResult(run.getJobId(), Map.of("fake", true)));

        PredictionRun saved = predictionRepository.findById(run.getId()).orElseThrow();
        assertThat(saved.getResult()).contains("fake");
        assertThat(saved.getDroppedCiteCount()).isZero();
    }

    @Test
    void 작업에_연결된_실행이_없으면_예외로_다시_시도하게_한다() {
        Long jobId = jobRepository.save(Job.create(JobType.PREDICTION)).getId();

        assertThatThrownBy(() -> tx.executeWithoutResult(s -> handler.saveResult(jobId, Map.of())))
                .isInstanceOf(IllegalStateException.class);
    }

    private void save(PredictionRun run, String json) {
        tx.executeWithoutResult(s -> handler.saveResult(run.getJobId(), JSON.readValue(json, Map.class)));
    }

    private PredictionRun run() {
        Long analysisId = analysisRepository.save(AnalysisRun.start(1L, 0L, "{\"cards\": []}", "[]",
                LocalDate.of(2026, 3, 31), null, jobRepository.save(Job.create(JobType.ANALYSIS)).getId(), 3L, null))
                .getId();
        Long jobId = jobRepository.save(Job.create(JobType.PREDICTION)).getId();
        return predictionRepository.save(PredictionRun.start(analysisId, LocalDate.of(2026, 3, 31), jobId, 3L, "[\"c1\"]"));
    }

    @TestConfiguration
    static class TestBeans {

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        @Bean
        AnalysisEvidenceService analysisEvidence() {
            return Mockito.mock(AnalysisEvidenceService.class);
        }
    }
}
