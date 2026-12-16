package com.telescope.research.infra.python;

/**
 * ai(Python) 서비스 호출 인터페이스.
 *
 * <p>기능 패키지(document, job, analysis, prediction 등)는 이 인터페이스에만 의존하고,
 * 구현체({@link PythonAiClientStub} 또는 {@link PythonAiClientHttp})는 설정 {@code infra.python-ai-client.mode}로 교체한다.
 * AGENTS.md의 "외부 시스템은 infra 인터페이스로만 접근한다" 규칙에 따른다.
 *
 * <p>TODO(가칭): 메서드 시그니처와 DTO 필드는 ai 담당자와 아직 조율하지 않은 초안이다.
 * 실제 ai/ FastAPI 엔드포인트 계약이 나오면 다시 맞춘다.
 */
import com.telescope.research.job.entity.JobType;

public interface PythonAiClient {

    /**
     * 자료 준비(ingest) 작업을 시작한다.
     */
    JobStartResponse startDocumentPreparation(DocumentPreparationRequest request);

    /**
     * 분석(근거 점검) 작업을 시작한다.
     */
    JobStartResponse startAnalysis(AnalysisRequest request);

    /**
     * 예상 질문 생성 작업을 시작한다.
     */
    JobStartResponse startPrediction(PredictionRequest request);

    /**
     * 프롬프트 카드 구성 작업을 시작한다(#527). 문장으로 캔버스 카드·연결 배치안을 만든다.
     */
    JobStartResponse startCardPlan(CardPlanRequest request);

    /**
     * 예측 평가 작업을 시작한다(#289). 질문 생성 결과를 기준 시점 이후 리포트·실적과 견준다.
     */
    JobStartResponse startEvaluation(EvaluationRequest request);

    /**
     * 정리 작업을 시작한다(#630). 고른 근거 카드를 지시한 방식으로 주장 목록·정리 본문으로 정리한다.
     */
    JobStartResponse startSummary(SummaryRequest request);

    /**
     * 애널리스트 의견 작업을 시작한다(#657). 고른 카드로 예측모델의 투자의견·목표가 방향과 아젠다 요약을 만든다.
     */
    JobStartResponse startAnalystView(AnalystViewRequest request);

    /**
     * 둘러보기 연간 애널리스트 Agent 작업을 시작한다(#669). 고른 카드 없이 서버가 정한 문서로 회사·연도 결과를 만든다.
     */
    JobStartResponse startAnalystInsight(AnalystInsightRequest request);

    /**
     * 보고서 한 편(묶음 하나)의 생성 작업을 시작한다(#830, ai-contract 2.21). 판이 없어도 보낸다.
     */
    JobStartResponse startReport(ReportRequest request);

    /**
     * 재무 데이터 적재 작업(DART 수집 → 새 DuckDB 파일)을 시작한다(#135).
     */
    JobStartResponse startDataSync(DataSyncRequest request);

    /**
     * 작업 상태를 조회한다. 상태 폴링 용도로 반복 호출된다.
     *
     * @param jobType 작업 종류. 상태 조회를 작업을 시작한 서비스(에이전트/ingest)로 보내는 데 쓴다
     * @param jobId {@link JobStartResponse#jobId()}로 발급받은 식별자
     * @throws AiJobNotFoundException jobId에 해당하는 작업이 없으면 던진다. 그 외 호출 실패(네트워크 등)는 다른 RuntimeException으로 구분된다
     *         (실제 구현은 {@link AiCallFailedException})
     */
    JobStatusResponse getJobStatus(JobType jobType, String jobId);

    /**
     * LLM 연결 확인(#986, D8). 에이전트가 키·모델로 짧은 호출을 해 보고 결과만 돌려준다. 키를 저장하지 않는다.
     * 기본 구현은 지원하지 않음을 알린다(ai 쪽 구현은 #988).
     *
     * @throws AiCallFailedException ai에 닿지 못했을 때
     */
    default LlmTestResult testLlm(LlmTestRequest request) {
        return new LlmTestResult(false, "이 ai 서비스는 연결 확인을 지원하지 않습니다.");
    }
}
