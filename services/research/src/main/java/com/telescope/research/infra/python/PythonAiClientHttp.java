package com.telescope.research.infra.python;

import com.telescope.research.job.entity.JobType;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.util.StringUtils;

/**
 * ai/server를 HTTP로 호출하는 {@link PythonAiClient} 구현({@code infra.python-ai-client.mode=http}).
 *
 * <p>경로·응답은 {@code docs/backend/ai-contract.md} 2.4, 오류 구분은 2.5, 인증·타임아웃은 2.10을 따른다.
 * <ul>
 *   <li>시작 호출: {@code POST /internal/v1/jobs/{종류}} → {@code 202 {"jobId"}}. 실패(타임아웃·연결 실패·
 *       {@code 4xx}/{@code 5xx}, 미등록 작업의 {@code 501} 포함)는 {@link AiCallFailedException}.
 *       호출한 쪽이 작업을 {@code FAILED}로 끝내고 자동 재시도하지 않는다.</li>
 *   <li>상태 조회: {@code GET /internal/v1/jobs/{jobId}}. {@code 404}만 {@link AiJobNotFoundException}이고,
 *       그 밖의 실패는 {@link AiCallFailedException}(일시 오류, 다음 폴링에서 재시도).</li>
 * </ul>
 *
 * <p>로그와 예외 메시지에 요청·응답 본문과 비밀키를 남기지 않는다. 빈 등록은 {@link PythonAiClientConfig}가 한다.
 */
@Slf4j
public class PythonAiClientHttp implements PythonAiClient {

    static final String JOBS_PATH = "/internal/v1/jobs";
    static final String LLM_TEST_PATH = "/internal/v1/llm/test";

    private final RestClient agentStartClient;
    private final RestClient agentStatusClient;
    private final RestClient ingestStartClient;
    private final RestClient ingestStatusClient;

    /**
     * 에이전트(분석·예측)와 ingest(자료 준비·적재)별로 시작·상태 클라이언트를 받는다.
     * 작업 종류에 따라 시작과 상태 조회를 각 서비스로 보낸다(각 서비스가 자기 작업 상태를 가진다).
     * 각 클라이언트는 주소·{@code X-Internal-Api-Key} 헤더·타임아웃이 설정돼 있어야 한다.
     */
    public PythonAiClientHttp(RestClient agentStartClient, RestClient agentStatusClient,
                              RestClient ingestStartClient, RestClient ingestStatusClient) {
        this.agentStartClient = agentStartClient;
        this.agentStatusClient = agentStatusClient;
        this.ingestStartClient = ingestStartClient;
        this.ingestStatusClient = ingestStatusClient;
    }

    /** 분석·예측·카드 구성·평가·정리·애널리스트 의견·보고서는 에이전트, 자료 준비·적재는 ingest가 맡는다. */
    private static boolean isAgent(JobType jobType) {
        return jobType == JobType.ANALYSIS || jobType == JobType.PREDICTION || jobType == JobType.CARD_PLAN
                || jobType == JobType.EVALUATION || jobType == JobType.SUMMARY || jobType == JobType.ANALYST_VIEW
                || jobType == JobType.ANALYST_INSIGHT || jobType == JobType.REPORT;
    }

    /** 자료 준비 작업을 시작한다. */
    @Override
    public JobStartResponse startDocumentPreparation(DocumentPreparationRequest request) {
        return start(ingestStartClient, "document-preparation", request);
    }

    /** 분석 작업을 시작한다. */
    @Override
    public JobStartResponse startAnalysis(AnalysisRequest request) {
        return start(agentStartClient, "analysis", request);
    }

    /** 예상 질문 작업을 시작한다. */
    @Override
    public JobStartResponse startPrediction(PredictionRequest request) {
        return start(agentStartClient, "prediction", request);
    }

    /** 프롬프트 카드 구성 작업을 시작한다(#527). 에이전트가 맡는다. */
    @Override
    public JobStartResponse startCardPlan(CardPlanRequest request) {
        return start(agentStartClient, "card-plan", request);
    }

    /** 예측 평가 작업을 시작한다(#289). 에이전트가 맡는다. */
    @Override
    public JobStartResponse startEvaluation(EvaluationRequest request) {
        return start(agentStartClient, "evaluation", request);
    }

    /** 정리 작업을 시작한다(#630). 에이전트가 맡는다. */
    @Override
    public JobStartResponse startSummary(SummaryRequest request) {
        return start(agentStartClient, "summary", request);
    }

    /** 애널리스트 의견 작업을 시작한다(#657). 에이전트가 맡는다. */
    @Override
    public JobStartResponse startAnalystView(AnalystViewRequest request) {
        return start(agentStartClient, "analyst-view", request);
    }

    /** 보고서 생성 작업을 시작한다(#830). 에이전트가 맡는다. */
    @Override
    public JobStartResponse startReport(ReportRequest request) {
        return start(agentStartClient, "report", request);
    }

    /** 둘러보기 연간 애널리스트 Agent 작업을 시작한다(#669). 에이전트가 맡는다. */
    @Override
    public JobStartResponse startAnalystInsight(AnalystInsightRequest request) {
        return start(agentStartClient, "analyst-insight", request);
    }

    /** 재무 데이터 적재 작업을 시작한다(#135). */
    @Override
    public JobStartResponse startDataSync(DataSyncRequest request) {
        return start(ingestStartClient, "data-sync", request);
    }

    /**
     * 작업 상태를 조회한다.
     *
     * @throws AiJobNotFoundException ai/server가 {@code 404}(모르는 jobId)로 답했을 때
     * @throws AiCallFailedException  그 밖의 실패. 일시 오류로 본다
     */
    @Override
    public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
        RestClient statusClient = isAgent(jobType) ? agentStatusClient : ingestStatusClient;
        JobStatusResponse response;
        try {
            response = statusClient.get()
                    .uri(JOBS_PATH + "/{jobId}", jobId)
                    .retrieve()
                    .body(JobStatusResponse.class);
        } catch (HttpClientErrorException.NotFound e) {
            throw new AiJobNotFoundException(jobId);
        } catch (RestClientException e) {
            log.warn("ai 작업 상태 조회 실패: jobId={}, reason={}", jobId, describe(e));
            throw new AiCallFailedException("ai 서비스의 작업 상태를 확인하지 못했습니다.", e);
        }
        if (response == null || response.status() == null) {
            throw new AiCallFailedException("ai 서비스의 작업 상태 응답 형식이 올바르지 않습니다.");
        }
        return response;
    }

    /** 작업 종류별 시작 경로로 요청을 보내고 발급받은 jobId를 돌려준다. */
    /**
     * LLM 연결 확인(#986). 에이전트의 {@code POST /internal/v1/llm/test}를 부른다(ai 구현은 #988). 아직 없으면({@code 404})
     * 지원하지 않음으로 돌려준다. 로그에는 요청 본문(키)을 남기지 않는다.
     */
    @Override
    public LlmTestResult testLlm(LlmTestRequest request) {
        try {
            LlmTestResult result = agentStartClient.post().uri(LLM_TEST_PATH).body(request).retrieve().body(LlmTestResult.class);
            if (result == null) {
                throw new AiCallFailedException("ai 서비스의 연결 확인 응답 형식이 올바르지 않습니다.");
            }
            return result;
        } catch (RestClientResponseException e) {
            log.warn("ai 연결 확인 거절: status={}", e.getStatusCode().value());
            if (e.getStatusCode().value() == HttpStatus.NOT_FOUND.value()) {
                return new LlmTestResult(false, "이 ai 서비스는 연결 확인을 지원하지 않습니다.");
            }
            throw new AiCallFailedException("ai 서비스가 연결 확인을 거절했습니다.", e);
        } catch (RestClientException e) {
            log.warn("ai 연결 확인 실패: reason={}", describe(e));
            throw new AiCallFailedException("ai 서비스에 연결 확인을 요청하지 못했습니다.", e);
        }
    }

    private JobStartResponse start(RestClient startClient, String jobKind, Object request) {
        JobStartResponse response;
        try {
            response = startClient.post()
                    .uri(JOBS_PATH + "/" + jobKind)
                    .body(request)
                    .retrieve()
                    .body(JobStartResponse.class);
        } catch (RestClientResponseException e) {
            log.warn("ai 작업 시작 거절: kind={}, status={}", jobKind, e.getStatusCode().value());
            throw new AiCallRejectedException(startRejectedMessage(e), e);
        } catch (RestClientException e) {
            log.warn("ai 작업 시작 실패: kind={}, reason={}", jobKind, describe(e));
            throw new AiCallFailedException("ai 서비스에 작업을 시작하지 못했습니다.", e);
        }
        if (response == null || !StringUtils.hasText(response.jobId())) {
            throw new AiCallFailedException("ai 서비스의 작업 시작 응답 형식이 올바르지 않습니다.");
        }
        return response;
    }

    /** 시작 거절의 사용자용 문구. 미등록 작업({@code 501}, #86)만 따로 알린다. */
    private static String startRejectedMessage(RestClientResponseException e) {
        if (e.getStatusCode().value() == HttpStatus.NOT_IMPLEMENTED.value()) {
            return "ai 서비스가 아직 지원하지 않는 작업입니다.";
        }
        return "ai 서비스가 작업 시작을 거절했습니다.";
    }

    /** 로그용 실패 요약. 응답 본문이 섞이지 않도록 예외 종류와 상태 코드만 쓴다. */
    private static String describe(RestClientException e) {
        if (e instanceof RestClientResponseException r) {
            return "status=" + r.getStatusCode().value();
        }
        return e.getClass().getSimpleName();
    }
}
