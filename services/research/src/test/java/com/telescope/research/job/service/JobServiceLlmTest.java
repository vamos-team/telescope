package com.telescope.research.job.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.CardPlanRequest;
import com.telescope.research.infra.python.LlmRef;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobOutboxRepository;
import com.telescope.research.job.repository.JobRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.time.LocalDate;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 작업 요청에 관리자 AI 설정(#986)이 실리는지 본다. HTTP 전송(작업 행에 저장)과 Kafka 전송(outbox에 저장) 모두
 * 설정 버전·제공자·모델만 싣고 키는 싣지 않는다(D1).
 */
@DataJpaTest(properties = {"app.job.transport.card-plan=kafka"})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JobService.class, JobTransports.class,
        JobServiceTest.TestBeans.class, JobServiceLlmTest.Llm.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class JobServiceLlmTest {

    static final LlmRef LLM = new LlmRef(7L, "anthropic", "claude-opus-5-5");
    static final JsonMapper JSON = JsonMapper.builder().build();

    @Autowired JobService jobService;
    @Autowired JobRepository jobRepository;
    @Autowired JobOutboxRepository outboxRepository;
    @Autowired JobServiceTest.FakeAiClient aiClient;

    @BeforeEach
    void setUp() {
        aiClient.reset();
    }

    @AfterEach
    void tearDown() {
        outboxRepository.deleteAll();
        jobRepository.deleteAll();
    }

    static AnalysisRequest analysis() {
        return new AnalysisRequest("12", LocalDate.of(2026, 3, 31), "설비투자", null,
                List.of(new AllowedDocument("17", "41", AllowedDocument.Role.EVIDENCE, "SKT", LocalDate.of(2026, 2, 10), null)),
                new AnalysisRequest.CanvasSnapshot(5L, 1L, "2026년 1분기", List.of(), List.of()));
    }

    @Test
    void HTTP_작업은_저장한_요청에_설정이_실리고_다시_읽어_보낼_때도_남는다() {
        Job job = jobService.create(JobType.ANALYSIS);
        jobService.queueStartRequest(job.getId(), analysis());

        String stored = jobRepository.findById(job.getId()).orElseThrow().getStartRequest();
        assertLlmOnly(stored);

        jobService.send(job.getId());
        assertThat(aiClient.startRequests).singleElement()
                .satisfies(r -> assertThat(((AnalysisRequest) r).llm()).isEqualTo(LLM));
    }

    @Test
    void Kafka_작업은_outbox에_설정만_싣는다() {
        Job job = jobService.create(JobType.CARD_PLAN);
        jobService.queueStartRequest(job.getId(), new CardPlanRequest("3", LocalDate.of(2026, 3, 31), "매출 카드", null,
                List.of(), new AnalysisRequest.CanvasSnapshot(5L, 1L, "2026년 1분기", List.of(), List.of())));

        assertThat(outboxRepository.findAll()).singleElement().satisfies(row -> assertLlmOnly(row.getPayload()));
    }

    @Test
    void 설정이_없는_작업_종류는_llm_칸이_없다() {
        Job job = jobService.create(JobType.PREDICTION);
        jobService.queueStartRequest(job.getId(), new com.telescope.research.infra.python.PredictionRequest("1", "2",
                LocalDate.of(2026, 3, 31), null, List.of(), java.util.Map.of()));

        assertThat(jobRepository.findById(job.getId()).orElseThrow().getStartRequest()).doesNotContain("\"llm\"");
    }

    /** 저장된 요청 JSON의 llm이 버전·제공자·모델뿐이고, 요청 어디에도 키 칸이 없다. jsonb는 공백·순서를 바꿔 저장해 파싱해서 본다. */
    static void assertLlmOnly(String json) {
        JsonNode llm = JSON.readTree(json).get("llm");
        assertThat(llm.get("settingVersion").asLong()).isEqualTo(7L);
        assertThat(llm.get("provider").asString()).isEqualTo("anthropic");
        assertThat(llm.get("model").asString()).isEqualTo("claude-opus-5-5");
        assertThat(llm.propertyNames()).containsExactlyInAnyOrder("settingVersion", "provider", "model");
        assertThat(json).doesNotContainIgnoringCase("apiKey").doesNotContain("sk-");
    }

    /** 분석·카드 구성에만 설정을 돌려주는 대역(관리자 설정이 있는 상황). */
    @TestConfiguration
    static class Llm {
        @Bean
        JobLlmResolver jobLlmResolver() {
            return jobType -> jobType == JobType.ANALYSIS || jobType == JobType.CARD_PLAN ? LLM : null;
        }
    }
}
