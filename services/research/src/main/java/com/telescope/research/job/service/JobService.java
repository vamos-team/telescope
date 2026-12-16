package com.telescope.research.job.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.infra.python.AiCallRejectedException;
import com.telescope.research.infra.python.AiJobNotFoundException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.AnalystInsightRequest;
import com.telescope.research.infra.python.AnalystViewRequest;
import com.telescope.research.infra.python.ReportRequest;
import com.telescope.research.infra.python.CardPlanRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.EvaluationRequest;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.infra.python.LlmAware;
import com.telescope.research.infra.python.LlmRef;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.infra.python.SummaryRequest;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobOutbox;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobOutboxRepository;
import com.telescope.research.job.repository.JobRepository;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;

/**
 * 작업 상태 관리.
 *
 * <p>다른 도메인(document)은 작업을 시작할 때 이 순서로 쓴다.
 * <ol>
 *   <li>대상 저장과 같은 트랜잭션에서 {@link #create} (QUEUED)</li>
 *   <li>트랜잭션 밖에서 ai 서비스 시작 요청</li>
 *   <li>성공하면 {@link #markStarted}, 실패하면 {@link #markFailed}</li>
 * </ol>
 *
 * <p>분석·질문 생성(analysis, prediction)과 자료 준비(document-preparation, #861) 등 {@code RESENDABLE} 종류는
 * 시작 요청을 이 서비스가 보낸다(#64).
 * <ol>
 *   <li>대상 저장과 같은 트랜잭션에서 {@link #create}와 {@link #queueStartRequest} (요청을 작업에 저장)</li>
 *   <li>커밋한 뒤 {@link #send}</li>
 * </ol>
 * ai가 응답하며 거절했을 때만 실패로 끝낸다. 응답을 못 받았거나 접수 번호를 저장하지 못하면 QUEUED로 두고,
 * 다음 상태 조회({@link #getJob}) 때 저장한 요청을 그대로 다시 보낸다. ai는 같은 실행 번호의 요청에 같은 작업을
 * 돌려주므로(ai-contract 2.14 C8) 두 번 돌지 않는다.
 *
 * <p>Kafka로 보내는 종류({@code app.job.transport.<종류>=kafka}, #214)는 {@link #queueStartRequest}가 같은 트랜잭션에서
 * 요청을 아웃박스({@link JobOutbox})에 쓴다. 발행은 {@link JobOutboxRelay}가 커밋된 행만 하므로 {@link #send}는 아무것도 하지 않는다.
 * HTTP 다시 보내기용 요청은 저장하지 않는다(두 길로 나가지 않게).
 *
 * <p>작업이 끝나면 결과는 대상 도메인의 {@link JobResultHandler}가 저장한다. 결과 저장과 완료 확정은 한 트랜잭션이다(#63).
 */
@Slf4j
@Service
public class JobService {

    /** 결과 저장이 한도만큼 실패해 포기할 때 남기는 사유. 사용자에게 보인다. */
    static final String RESULT_SAVE_FAILED_MESSAGE = "작업 결과를 저장하지 못했습니다.";

    /** 저장한 시작 요청을 읽지 못해 보내지 못했을 때 남기는 사유. 사용자에게 보인다. */
    static final String START_REQUEST_UNREADABLE_MESSAGE = "작업 요청을 읽지 못해 시작하지 못했습니다.";

    /** 이 서비스가 시작 요청을 저장해 보내고 다시 보내는 작업 종류와 그 요청 형식. */
    /** ai에 오래 닿지 못해 research가 끝낸 작업의 사유(#590). 화면에 그대로 보인다. */
    public static final String STALE_MESSAGE = "작업 상태를 오래 확인하지 못해 중단했습니다. 다시 시도해 주세요.";

    /** 독 메시지로 여러 번 실행에 실패해 끝낸 작업의 사유(#805, Q7). 화면에 그대로 보인다. */
    public static final String POISON_MESSAGE = "작업을 여러 번 처리하지 못했습니다. 다시 시도해 주세요.";

    private static final Map<JobType, Class<?>> RESENDABLE = Map.of(
            JobType.DOCUMENT_PREPARATION, DocumentPreparationRequest.class,
            JobType.ANALYSIS, AnalysisRequest.class,
            JobType.PREDICTION, PredictionRequest.class,
            JobType.CARD_PLAN, CardPlanRequest.class,
            JobType.EVALUATION, EvaluationRequest.class,
            JobType.SUMMARY, SummaryRequest.class,
            JobType.ANALYST_VIEW, AnalystViewRequest.class,
            JobType.ANALYST_INSIGHT, AnalystInsightRequest.class,
            JobType.REPORT, ReportRequest.class);

    private final JobRepository jobRepository;
    private final JobOutboxRepository outboxRepository;
    private final JobTransports transports;
    private final JobLlmResolver llmResolver;
    /** 주기 갱신이 지난번에 본 마지막 작업 ID. 다음 주기는 그다음부터 본다(#590). */
    private final AtomicLong reconcileCursor = new AtomicLong();
    /** ai에 처음 닿지 못한 시각(작업 ID별). ai가 답하거나 작업이 끝나면 지운다(#590). 이 서버의 메모리에만 있다. */
    private final Map<Long, LocalDateTime> unansweredSince = new ConcurrentHashMap<>();
    private final PythonAiClient aiClient;
    private final TransactionTemplate tx;
    private final Clock clock;
    private final Map<JobType, JobResultHandler> resultHandlers;
    private final int resultSaveMaxAttempts;
    private final int maxAttempts;

    /**
     * 의존성과 작업 종류별 결과 처리기를 받는다.
     *
     * @param transports            작업 종류별 전송 방식(HTTP·Kafka)과 요청 토픽
     * @param resultHandlers        대상 도메인이 등록한 처리기. 아직 없는 작업 종류도 있다
     * @param resultSaveMaxAttempts 결과 저장 실패를 몇 번까지 다시 시도할지({@code app.job.result-save-max-attempts})
     * @param maxAttempts           Kafka 작업을 몇 번까지 실행할지. 서로 다른 실행 번호의 RUNNING이 이 수를 넘으면 독 메시지로 보고
     *                              끝내고 취소한다({@code app.job.max-attempts}, #805 Q7)
     * @throws IllegalStateException 같은 작업 종류의 처리기가 둘 이상이거나 한도가 1보다 작을 때
     */
    public JobService(JobRepository jobRepository, JobOutboxRepository outboxRepository, JobTransports transports,
                      PythonAiClient aiClient, TransactionTemplate tx, Clock clock,
                      List<JobResultHandler> resultHandlers, int resultSaveMaxAttempts, int maxAttempts) {
        this(jobRepository, outboxRepository, transports, aiClient, tx, clock, resultHandlers, resultSaveMaxAttempts,
                maxAttempts, JobLlmResolver.NONE);
    }

    /**
     * 스프링이 쓰는 생성자.
     *
     * @param llmResolvers 작업 요청에 실을 LLM 설정을 정한다(#986, 관리자 AI 설정). 빈이 없으면(테스트 슬라이스 등) 싣지 않는다
     */
    @Autowired
    public JobService(JobRepository jobRepository, JobOutboxRepository outboxRepository, JobTransports transports,
                      PythonAiClient aiClient, TransactionTemplate tx, Clock clock,
                      List<JobResultHandler> resultHandlers,
                      @Value("${app.job.result-save-max-attempts:5}") int resultSaveMaxAttempts,
                      @Value("${app.job.max-attempts:3}") int maxAttempts,
                      ObjectProvider<JobLlmResolver> llmResolvers) {
        this(jobRepository, outboxRepository, transports, aiClient, tx, clock, resultHandlers, resultSaveMaxAttempts,
                maxAttempts, llmResolvers.getIfAvailable(() -> JobLlmResolver.NONE));
    }

    /** @param llmResolver 작업 요청에 실을 LLM 설정을 정한다(#986). 관리자 AI 설정이 없으면 {@link JobLlmResolver#NONE} */
    public JobService(JobRepository jobRepository, JobOutboxRepository outboxRepository, JobTransports transports,
                      PythonAiClient aiClient, TransactionTemplate tx, Clock clock,
                      List<JobResultHandler> resultHandlers, int resultSaveMaxAttempts, int maxAttempts,
                      JobLlmResolver llmResolver) {
        if (resultSaveMaxAttempts < 1) {
            throw new IllegalStateException("app.job.result-save-max-attempts는 1 이상이어야 합니다.");
        }
        if (maxAttempts < 1) {
            throw new IllegalStateException("app.job.max-attempts는 1 이상이어야 합니다.");
        }
        this.jobRepository = jobRepository;
        this.outboxRepository = outboxRepository;
        this.transports = transports;
        this.aiClient = aiClient;
        this.tx = tx;
        this.clock = clock;
        this.resultHandlers = indexByJobType(resultHandlers);
        this.resultSaveMaxAttempts = resultSaveMaxAttempts;
        this.maxAttempts = maxAttempts;
        this.llmResolver = llmResolver;
    }

    @Transactional
    public Job create(JobType jobType) {
        return jobRepository.save(Job.create(jobType));
    }

    /**
     * AI를 부르지 않고 이미 끝난 작업을 만든다(#679). 다른 실행의 결과를 옮겨 만든 실행(둘러보기 연간 결과 → 캔버스)처럼, 실행에는
     * 작업이 있어야 하지만 실제로 돌릴 일이 없을 때 쓴다. 시작 요청을 두지 않으므로 ai로 보내거나 다시 보내지 않는다.
     */
    @Transactional
    public Job createSucceeded(JobType jobType) {
        Job job = Job.create(jobType);
        job.start(now());
        job.succeed(now());
        return jobRepository.save(job);
    }

    /** 작업 종류. ai를 부르지 않는다. 없는 작업이면 {@code 404 C002}. */
    @Transactional(readOnly = true)
    public JobType typeOf(Long jobId) {
        return findOrThrow(jobId).getJobType();
    }

    @Transactional
    public void markStarted(Long jobId, String externalJobId) {
        Job job = findOrThrow(jobId);
        job.assignExternalJobId(externalJobId);
        job.start(now());
    }

    @Transactional
    public void markFailed(Long jobId, String errorMessage) {
        findOrThrow(jobId).fail(errorMessage, now());
    }

    /**
     * 작업 종류에 맞는 LLM 설정(#986). {@link #queueStartRequest}를 거치지 않고 직접 보내는 작업(재무 데이터 적재)이 요청에 싣는다.
     * 관리자 AI 설정이 꺼져 있으면 {@code null}.
     */
    public LlmRef llmFor(JobType jobType) {
        return llmResolver.llmFor(jobType);
    }

    /**
     * 보낼 시작 요청을 저장한다. 대상 저장·{@link #create}와 같은 트랜잭션에서 부르고, 커밋한 뒤 {@link #send}한다.
     * HTTP로 보내는 종류는 작업에 저장하고({@link #send}가 보냄), Kafka로 보내는 종류는 아웃박스에 쓴다(릴레이가 보냄).
     * 어느 쪽이든 트랜잭션이 되돌려지면 요청도 남지 않는다.
     *
     * @throws IllegalArgumentException 다시 보낼 수 있는 작업 종류({@code RESENDABLE})가 아니거나 요청 형식이 다를 때
     * @throws BusinessException        이미 접수됐거나 끝난 작업이면 {@code JOB_INVALID_TRANSITION}
     */
    @Transactional
    public void queueStartRequest(Long jobId, Object request) {
        Job job = findOrThrow(jobId);
        Class<?> expected = RESENDABLE.get(job.getJobType());
        if (expected == null || !expected.isInstance(request)) {
            throw new IllegalArgumentException("작업 종류 " + job.getJobType() + "에는 이 시작 요청을 둘 수 없습니다.");
        }
        // 관리자 AI 설정의 버전·제공자·모델을 싣는다(#986). 키는 싣지 않는다(요청은 outbox·Kafka·작업 행에 저장된다, D1)
        if (request instanceof LlmAware<?> aware) {
            request = aware.withLlm(llmResolver.llmFor(job.getJobType()));
        }
        String requestJson = StartRequestJson.write(request);
        if (transports.usesKafka(job.getJobType())) {
            job.requireNotStarted();
            outboxRepository.save(JobOutbox.of(jobId, transports.requestTopic(job.getJobType()), requestJson));
            return;
        }
        job.queueStartRequest(requestJson);
    }

    /**
     * 저장한 시작 요청을 ai에 보낸다(트랜잭션 밖). 처음 보낼 때와 다시 보낼 때 같다. 보낼 것이 없으면(이미 접수됐거나
     * 끝났거나 요청이 없음) 아무것도 하지 않는다.
     * <ul>
     *   <li>ai가 응답하며 거절했다({@link AiCallRejectedException}): 접수되지 않은 것이 확실하므로 사유와 함께 실패로 끝낸다.</li>
     *   <li>응답을 받지 못했다(그 밖의 예외): 접수됐는지 모르므로 QUEUED로 두고 다음 조회 때 다시 보낸다.</li>
     *   <li>접수됐지만 번호를 저장하지 못했다: 실패로 끝내지 않는다. 다시 보내면 ai가 같은 번호를 돌려준다.</li>
     *   <li>저장한 요청을 읽지 못했다: ai를 부르지 않고 실패로 끝낸다. 다시 보내도 같은 이유로 실패한다.</li>
     * </ul>
     *
     * @return 보낸 뒤의 작업 상태
     */
    public JobResponse send(Long jobId) {
        Job job = inTx(() -> findOrThrow(jobId));
        if (!job.awaitsResend()) {
            return JobResponse.from(job);
        }
        Object request;
        try {
            request = readStartRequest(job.getJobType(), job.getStartRequest());
        } catch (RuntimeException e) {
            // 저장한 요청을 읽지 못하면(배포로 요청 형식이 바뀜 등) 보내지 않았으므로 접수되지 않은 것이 확실하다.
            // 다시 보내도 같은 이유로 실패하므로 기다리게 두지 않고 끝낸다
            log.warn("저장한 시작 요청을 읽지 못해 보내지 않음: jobId={}, reason={}", jobId, e.getClass().getSimpleName());
            try {
                return recordRejected(jobId, START_REQUEST_UNREADABLE_MESSAGE);
            } catch (RuntimeException saveError) {
                log.warn("시작 요청 읽기 실패 저장 실패: jobId={}, reason={}", jobId, saveError.getClass().getSimpleName());
                return JobResponse.from(job);
            }
        }
        String externalJobId;
        try {
            externalJobId = startOnAi(request);
        } catch (AiCallRejectedException e) {
            try {
                return recordRejected(jobId, e.getMessage());
            } catch (RuntimeException saveError) {
                // QUEUED로 남으면 다음 조회 때 다시 보내고, ai는 같은 거절을 돌려준다
                log.warn("작업 시작 거절 저장 실패: jobId={}, reason={}", jobId, saveError.getClass().getSimpleName());
                return JobResponse.from(job);
            }
        } catch (RuntimeException e) {
            log.warn("작업 시작 응답을 받지 못함, 다음 조회 때 다시 보냄: jobId={}, reason={}", jobId, e.getClass().getSimpleName());
            return JobResponse.from(job);
        }
        try {
            return recordStarted(jobId, externalJobId);
        } catch (RuntimeException e) {
            log.warn("작업 접수 번호 저장 실패, 다음 조회 때 다시 보냄: jobId={}, reason={}", jobId, e.getClass().getSimpleName());
            return JobResponse.from(job);
        }
    }

    /** 작업이 끝났는지(SUCCEEDED·FAILED). ai를 부르지 않고 저장된 상태만 본다. 없는 작업이면 404용 예외. */
    @Transactional(readOnly = true)
    public boolean isFinished(Long jobId) {
        return findOrThrow(jobId).isTerminal();
    }

    /** 이 종류의 끝나지 않은 작업 ID. 화면이 폴링하지 않는 배치(데이터 적재 등)를 서버가 직접 확인할 때 쓴다. */
    @Transactional(readOnly = true)
    public List<Long> unfinishedJobIds(JobType jobType) {
        return jobRepository.findIdsByJobTypeAndStatusIn(jobType, List.of(JobStatus.QUEUED, JobStatus.RUNNING));
    }

    /**
     * 이 종류의 작업 중 ai 접수 번호를 아직 저장하지 못한 것(QUEUED). 시작 직후 서버가 멈췄거나, 시작 응답을 받지 못했거나,
     * 받은 번호를 저장하지 못한 경우다. 같은 요청을 다시 보내도 되는 작업(데이터 적재)만 이 목록으로 다시 보낸다.
     */
    @Transactional(readOnly = true)
    public List<Long> unsentJobIds(JobType jobType) {
        return jobRepository.findIdsByJobTypeAndStatusAndExternalJobIdIsNull(jobType, JobStatus.QUEUED);
    }

    /** 여러 작업의 저장된 상태를 ID별로 돌려준다(목록 화면용). ai를 부르지 않는다. */
    @Transactional(readOnly = true)
    public Map<Long, JobResponse> peek(Collection<Long> jobIds) {
        Map<Long, JobResponse> byId = new LinkedHashMap<>();
        for (Job job : jobRepository.findByIdIn(jobIds)) {
            byId.put(job.getId(), JobResponse.from(job));
        }
        return byId;
    }

    /**
     * 작업 상태를 조회한다. 아직 끝나지 않은 작업이면 ai 서비스의 최신 상태를 받아 저장한 뒤 돌려준다.
     *
     * <p>화면이 조회할 때 갱신하고, 아무도 조회하지 않는 작업은 {@link #reconcileUnfinished}가 주기적으로 같은 길로 갱신한다(#590).
     * ai 호출은 트랜잭션 밖에서 한다. 저장할 때는 행을 잠그고 다시 읽으므로, 그 사이 다른 요청이
     * 먼저 종료시켰다면 그 상태가 유지된다({@link Job#syncFrom}).
     */
    public JobResponse getJob(Long jobId) {
        return refresh(jobId).job();
    }

    /**
     * 한 번 갱신한 결과. {@code aiAnswered}는 이번 갱신에서 ai가 상태를 알려 줬는지다(작업이 없다는 답 포함).
     * 이미 끝난 작업은 물어볼 필요가 없어 true, ai 접수 번호가 없거나 ai 호출이 실패했으면 false다.
     */
    record Refresh(JobResponse job, boolean aiAnswered) {
    }

    /**
     * {@link #getJob}과 같고, ai가 답했는지를 함께 돌려준다. 화면 조회든 주기 갱신이든 ai가 답했거나 작업이 끝났으면
     * "연속으로 닿지 못함" 기록({@link #unansweredSince})을 지운다. 그래서 주기 갱신이 실패한 직후 화면 조회가 성공하면
     * 만료가 취소된다(#590, CodeRabbit 리뷰 반영).
     */
    Refresh refresh(Long jobId) {
        Refresh refreshed = refreshOnce(jobId);
        if (refreshed.aiAnswered() || refreshed.job().status().isTerminal()) {
            unansweredSince.remove(jobId);
        }
        return refreshed;
    }

    /** 한 번 갱신한다. 답했는지 기록은 {@link #refresh}가 맡는다. */
    private Refresh refreshOnce(Long jobId) {
        Job job = inTx(() -> findOrThrow(jobId));
        // 설정이 kafka여도 바꾸기 전에 HTTP로 시작한 작업(접수 번호·저장한 시작 요청이 있음)은 Kafka 상태 이벤트가 오지 않는다.
        // 그 작업은 끝날 때까지 HTTP로 묻고 다시 보낸다. 안 그러면 RUNNING으로 남고 미응답 만료에도 걸리지 않는다(#861).
        if (transports.usesKafka(job.getJobType()) && !job.startedOverHttp()) {
            // Kafka 작업은 상태를 Kafka 이벤트(JobStatusListener)로 받는다. HTTP로 묻지 않고 저장된 상태를 돌려준다(#810).
            // 단, QUEUED인 채 RUNNING이 오지 않는 작업은 소비자 중단 등으로 멈춘 것일 수 있어 "미응답"으로 보아(answered=false)
            // 주기 갱신이 staleAfter 뒤 끝내게 한다(#816, Q7). RUNNING이면 진행 중이라 답한 것으로 본다(job-shell 시간 상한이
            // 끝내고 그 FAILED 상태를 보낸다).
            boolean answered = job.getStatus() != JobStatus.QUEUED;
            return new Refresh(JobResponse.from(job), answered);
        }
        if (job.awaitsResend()) {
            // 접수됐는지 모르는 분석·질문 생성: 저장한 요청을 다시 보낸다(#64)
            send(jobId);
            job = inTx(() -> findOrThrow(jobId));
        }
        if (job.isTerminal()) {
            return new Refresh(JobResponse.from(job), true);
        }
        if (job.getExternalJobId() == null) {
            return new Refresh(JobResponse.from(job), false);
        }

        JobStatusResponse ai;
        try {
            ai = aiClient.getJobStatus(job.getJobType(), job.getExternalJobId());
        } catch (AiJobNotFoundException e) {
            // ai 쪽에서 작업이 사라졌다(예: Stub은 재시작하면 상태를 잃는다). 더 기다려도 끝나지 않는다.
            return new Refresh(applyAiStatus(jobId, JobStatus.FAILED, "ai 서비스에서 작업을 찾을 수 없습니다.", null), true);
        } catch (RuntimeException e) {
            // 일시적 오류일 수 있으므로 상태는 그대로 두고, 다음 폴링에서 다시 시도한다.
            log.warn("ai 작업 상태 조회 실패: jobId={}, reason={}", jobId, e.getMessage());
            return new Refresh(JobResponse.from(job), false);
        }
        if (ai.status() == AiJobStatus.SUCCEEDED) {
            return new Refresh(completeWithResult(jobId, ai), true);
        }
        return new Refresh(applyAiStatus(jobId, toJobStatus(ai.status()), ai.errorMessage(), ai), true);
    }

    /**
     * 끝나지 않은 작업을 {@code batchSize}개씩 갱신한다(#590). 화면이 폴링하지 않아도(탭을 닫음 등) 결과가 저장되고 완료로
     * 바뀌게 스케줄러가 부른다. 갱신은 {@link #getJob}과 같은 길이라 결과 저장·완료 확정·다시 보내기·저장 실패 횟수가
     * 모두 같게 처리되고, 화면 폴링과 겹쳐도 행 잠금으로 결과는 한 번만 저장된다(D5).
     *
     * <p>순환: 주기마다 지난번에 본 마지막 작업 다음부터 본다({@link #reconcileCursor}). 끝까지 보면 처음으로 돌아간다.
     * 앞쪽 작업이 계속 진행 중이어도 뒤 작업이 빠지지 않는다. 재무 데이터 적재는 빼고 센다
     * ({@code DataSyncScheduler}가 다시 보내기까지 따로 맡는다).
     *
     * <p>오래된 작업 정리: ai에 <b>연속으로</b> {@code staleAfter} 동안 닿지 못한 작업(접수 번호 없음·ai 호출 실패)만
     * {@link #STALE_MESSAGE}로 끝낸다. 처음 닿지 못한 시각을 기록하고, 그 사이 누구의 조회든 ai가 한 번 답하면 기록을 지운다.
     * ai가 아직 진행 중이라고 답하는 작업은 끝내지 않는다. ai가 실행 시간 상한으로 직접 끝내고, research가 먼저 끝내면
     * ai가 나중에 낸 결과를 버리게 돼 두 서비스의 상태가 어긋나기 때문이다({@code ai-server-design.md} A10).
     * 기록은 이 서버의 메모리에 있다. 재시작하면 처음부터 다시 잰다(끝내는 시점이 늦어질 뿐 잘못 끝내지는 않는다).
     *
     * @return 이번에 확인한 작업 수와 오래돼 끝낸 작업 수
     */
    public ReconcileResult reconcileUnfinished(int batchSize, Duration staleAfter) {
        long after = reconcileCursor.get();
        List<Long> ids = unfinishedAfter(after, batchSize);
        if (ids.isEmpty() && after > 0) {
            ids = unfinishedAfter(0, batchSize);
        }
        reconcileCursor.set(ids.size() < batchSize ? 0 : ids.get(ids.size() - 1));

        int expired = 0;
        for (Long id : ids) {
            try {
                if (refreshOrExpire(id, staleAfter)) {
                    expired++;
                }
            } catch (RuntimeException e) {
                // 한 작업의 실패가 나머지 확인을 막지 않는다. 다음 주기에 다시 본다
                log.warn("작업 주기 갱신 실패: jobId={}, reason={}", id, e.getClass().getSimpleName());
            }
        }
        return new ReconcileResult(ids.size(), expired);
    }

    /**
     * 작업 하나를 갱신하고, ai에 <b>연속으로</b> {@code staleAfter} 동안 닿지 못했으면 {@link #STALE_MESSAGE}로 끝낸다.
     * 주기 갱신({@link #reconcileUnfinished})과 재무 데이터 적재 확인({@code DataSyncService.pollUnfinished}, #874)이 같은 규칙을 쓴다.
     * ai가 진행 중이라고 답하면 끝내지 않는다.
     *
     * @return 이번에 오래돼 끝냈는지
     */
    public boolean refreshOrExpire(Long jobId, Duration staleAfter) {
        Refresh refreshed = refresh(jobId);
        if (refreshed.aiAnswered() || refreshed.job().status().isTerminal()) {
            return false;
        }
        unansweredSince.putIfAbsent(jobId, now());
        return expireIfStale(jobId, staleAfter);
    }

    /** 재무 데이터 적재를 뺀 끝나지 않은 작업 중 {@code after}보다 큰 ID를 작은 것부터 {@code limit}개. */
    private List<Long> unfinishedAfter(long after, int limit) {
        return jobRepository.findUnfinishedIdsAfter(JobType.DATA_SYNC, List.of(JobStatus.QUEUED, JobStatus.RUNNING),
                after, PageRequest.of(0, limit));
    }

    /**
     * 주기 갱신 한 번의 결과.
     *
     * @param checked 확인한 작업 수
     * @param expired ai에 오래 닿지 못해 끝낸 작업 수
     */
    public record ReconcileResult(int checked, int expired) {
    }

    /**
     * 행을 잠근 뒤, 아직 끝나지 않았고 ai에 처음 닿지 못한 때부터 {@code staleAfter}가 지났으면 실패로 끝낸다.
     * 잠금 안에서 기록을 다시 읽으므로, 그 사이 다른 조회가 ai 응답을 받아 기록을 지웠으면 끝내지 않는다.
     */
    private boolean expireIfStale(Long jobId, Duration staleAfter) {
        return inTx(() -> {
            Job job = lockOrThrow(jobId);
            if (job.isTerminal()) {
                unansweredSince.remove(jobId);
                return false;
            }
            LocalDateTime since = unansweredSince.get(jobId);
            LocalDateTime now = now();
            if (since == null || !since.plus(staleAfter).isBefore(now)) {
                return false;
            }
            job.fail(STALE_MESSAGE, now);
            // Kafka 작업이면 취소 이벤트도 같은 트랜잭션에서 남긴다(#816). 요청이 아웃박스에 남아 있다 뒤늦게 발행·실행되거나
            // 이미 발행된 요청이 뒤늦게 실행돼도, job-shell이 취소 목록을 보고 건너뛴다(결과는 어차피 종료 가드로 버려짐).
            if (transports.usesKafka(job.getJobType()) && !job.startedOverHttp()) {
                outboxRepository.save(JobOutbox.of(jobId, JobTransports.CANCEL_TOPIC, "{}"));
            }
            unansweredSince.remove(jobId);
            log.warn("ai에 오래 닿지 못한 작업을 실패로 끝냈다: jobId={}, jobType={}, unansweredSince={}", jobId, job.getJobType(), since);
            return true;
        });
    }

    /**
     * ai가 끝났다고 알려 준 작업의 결과를 저장하고 완료로 확정한다.
     *
     * <p>작업 행을 잠근 한 트랜잭션에서 처리기 저장과 완료 확정을 함께 한다. 잠근 뒤 다시 읽었을 때 이미 끝났으면
     * (다른 요청이 먼저 처리) 처리기를 부르지 않아 결과가 두 번 저장되지 않는다. 저장이 실패하면 둘 다 되돌리고,
     * 실패 횟수만 따로 기록해 다음 조회에서 다시 시도한다. 한도에 닿으면 FAILED로 끝낸다.
     * 처리기가 없는 작업 종류는 경고만 남기고 완료한다(대상 도메인이 처리기를 붙이기 전까지의 동작).
     */
    /**
     * Kafka 상태 이벤트(#795·#803)를 반영한다. 폴링 경로({@link #completeWithResult}·{@link #applyAiStatus})와 같은 저장·전이를
     * 쓰되, 실패하면 {@link #recordResultSaveFailure}로 삼키지 않고 예외를 던진다. 받는 쪽(상태 소비자)이 오프셋을 커밋하지 않고
     * 다시 받게 하려는 것이다(최소 한 번 처리). 이미 끝난 작업은 그대로 둔다(멱등).
     *
     * <p>실행 번호({@code attemptId})로 겹친 실행을 가린다(Q5). {@code RUNNING}은 새 실행 번호만 반영하고(현재 번호·시도 횟수
     * 갱신), 최종 상태({@code SUCCEEDED}·{@code FAILED})는 현재 실행 번호와 같을 때만 반영한다. 그래서 새 실행이 시작된 뒤
     * 끝난 예전 실행의 상태가 새 실행을 덮지 않는다. {@code attemptId}가 {@code null}이면(HTTP 등) 실행 번호를 가리지 않는다.
     *
     * @param attemptId job-shell 실행 번호. Kafka 작업에만 있고, 없으면 종료 상태 가드로만 멱등을 지킨다
     * @param result    {@code SUCCEEDED}일 때 파일에서 읽은 결과 본문. 그 밖에는 {@code null}
     */
    void applyStatusEvent(Long jobId, String attemptId, JobStatus status, String errorMessage, Object result,
                          OffsetDateTime startedAt, OffsetDateTime finishedAt) {
        // Kafka 상태를 받은 것은 ai가 답한 것과 같다. 혹시 쌓인 미응답 기록이 있으면 지워 주기 갱신이 만료시키지 않게 한다
        // (#810, #802 지적). 평소에는 refreshOnce의 Kafka 가드가 Kafka 작업을 미응답으로 쌓지 않는다.
        unansweredSince.remove(jobId);
        if (status == JobStatus.RUNNING) {
            inTx(() -> {
                Job job = lockOrThrow(jobId);
                // 새 실행 번호의 RUNNING만 반영한다. 같은 번호를 다시 받으면(리밸런스·재시작) 아무것도 하지 않는다(Q5).
                if (job.isTerminal() || !job.beginAttempt(attemptId)) {
                    return job;
                }
                // 독 메시지: 서로 다른 실행 번호가 한도를 넘으면 끝내고 취소 이벤트를 아웃박스에 쓴다(같은 트랜잭션, Q7).
                if (job.getAttempts() > maxAttempts) {
                    job.fail(POISON_MESSAGE, now());
                    outboxRepository.save(JobOutbox.of(jobId, JobTransports.CANCEL_TOPIC, "{}"));
                } else {
                    job.syncFrom(JobStatus.RUNNING, errorMessage, now(), local(startedAt), local(finishedAt));
                }
                return job;
            });
            return;
        }
        if (status != JobStatus.SUCCEEDED) {
            inTx(() -> {
                Job job = lockOrThrow(jobId);
                // 현재 실행 번호의 FAILED만 반영한다. 새 실행이 시작된 뒤 끝난 예전 실행의 실패는 버린다(Q4·Q5).
                if (!job.isTerminal() && job.isCurrentAttempt(attemptId)) {
                    job.syncFrom(status, errorMessage, now(), local(startedAt), local(finishedAt));
                }
                return job;
            });
            return;
        }
        Object prepared = prepareResult(jobId, result);
        inTx(() -> {
            Job job = lockOrThrow(jobId);
            // 끝났거나 예전 실행의 SUCCEEDED면 버린다(Q5).
            if (job.isTerminal() || !job.isCurrentAttempt(attemptId)) {
                return job;
            }
            JobResultHandler handler = resultHandlers.get(job.getJobType());
            if (handler == null) {
                log.warn("결과 처리기가 없어 결과를 저장하지 않고 완료한다: jobId={}, jobType={}", jobId, job.getJobType());
            } else {
                handler.saveResult(jobId, prepared);
            }
            job.syncFrom(JobStatus.SUCCEEDED, null, now(), local(startedAt), local(finishedAt));
            return job;
        });
    }

    private JobResponse completeWithResult(Long jobId, JobStatusResponse ai) {
        Object result;
        try {
            result = prepareResult(jobId, ai.result());
        } catch (BusinessException e) {
            throw e;
        } catch (RuntimeException e) {
            log.warn("작업 결과 준비 실패, 다음 조회에서 다시 시도한다: jobId={}, reason={}", jobId, e.getClass().getSimpleName());
            return recordResultSaveFailure(jobId);
        }
        try {
            return inTx(() -> {
                Job job = lockOrThrow(jobId);
                if (job.isTerminal()) {
                    return JobResponse.from(job);
                }
                JobResultHandler handler = resultHandlers.get(job.getJobType());
                if (handler == null) {
                    // TODO(#63 후속): 대상 도메인(#111 등)이 처리기를 붙이면 결과가 저장된다. 그 전까지 결과는 버려진다
                    log.warn("결과 처리기가 없어 결과를 저장하지 않고 완료한다: jobId={}, jobType={}", jobId, job.getJobType());
                } else {
                    handler.saveResult(jobId, result);
                }
                job.syncFrom(JobStatus.SUCCEEDED, null, now(), local(ai.startedAt()), local(ai.finishedAt()));
                return JobResponse.from(job);
            });
        } catch (BusinessException e) {
            throw e;
        } catch (RuntimeException e) {
            // 결과 본문이 섞일 수 있어 예외 종류만 남긴다
            log.warn("작업 결과 저장 실패, 다음 조회에서 다시 시도한다: jobId={}, reason={}", jobId, e.getClass().getSimpleName());
            return recordResultSaveFailure(jobId);
        }
    }

    /**
     * 저장 전 준비(#759). 트랜잭션·행 잠금 밖에서 처리기의 {@link JobResultHandler#prepareResult}를 부른다.
     * 이미 끝난 작업이거나 처리기가 없으면 결과를 그대로 둔다(끝났는지는 저장 때 잠근 뒤 다시 본다).
     */
    private Object prepareResult(Long jobId, Object result) {
        Job job = inTx(() -> findOrThrow(jobId));
        JobResultHandler handler = resultHandlers.get(job.getJobType());
        if (handler == null || job.isTerminal()) {
            return result;
        }
        return handler.prepareResult(jobId, result);
    }

    /** 결과 저장 실패를 새 트랜잭션에서 기록한다(저장 트랜잭션은 이미 되돌려졌다). 한도에 닿으면 FAILED가 된다. */
    private JobResponse recordResultSaveFailure(Long jobId) {
        return inTx(() -> {
            Job job = lockOrThrow(jobId);
            if (job.recordResultSaveFailure(resultSaveMaxAttempts, RESULT_SAVE_FAILED_MESSAGE, now())) {
                log.error("결과 저장이 {}번 실패해 작업을 FAILED로 끝냈다: jobId={}", resultSaveMaxAttempts, jobId);
            }
            return JobResponse.from(job);
        });
    }

    /** 저장한 요청 JSON을 작업 종류에 맞는 요청 형식으로 읽는다. 읽지 못하면 예외를 던진다. */
    private Object readStartRequest(JobType jobType, String requestJson) {
        Class<?> type = RESENDABLE.get(jobType);
        if (type == null) {
            throw new IllegalStateException("시작 요청을 다시 보낼 수 없는 작업 종류: " + jobType);
        }
        return StartRequestJson.read(requestJson, type);
    }

    /** 읽은 요청을 형식에 맞는 시작 호출로 보내고 ai 접수 번호를 돌려준다. */
    private String startOnAi(Object request) {
        return switch (request) {
            case DocumentPreparationRequest preparation -> aiClient.startDocumentPreparation(preparation).jobId();
            case AnalysisRequest analysis -> aiClient.startAnalysis(analysis).jobId();
            case PredictionRequest prediction -> aiClient.startPrediction(prediction).jobId();
            case CardPlanRequest cardPlan -> aiClient.startCardPlan(cardPlan).jobId();
            case EvaluationRequest evaluation -> aiClient.startEvaluation(evaluation).jobId();
            case SummaryRequest summary -> aiClient.startSummary(summary).jobId();
            case AnalystViewRequest analystView -> aiClient.startAnalystView(analystView).jobId();
            case AnalystInsightRequest insight -> aiClient.startAnalystInsight(insight).jobId();
            case ReportRequest report -> aiClient.startReport(report).jobId();
            default -> throw new IllegalStateException("보낼 수 없는 시작 요청 형식: " + request.getClass().getSimpleName());
        };
    }

    /**
     * 접수 번호를 저장하고 시작으로 바꾼다. 행을 잠근 뒤 다시 읽어, 같은 작업을 동시에 보낸 다른 요청이 먼저 저장했으면
     * 그대로 둔다(ai는 같은 번호를 돌려준다).
     */
    private JobResponse recordStarted(Long jobId, String externalJobId) {
        return inTx(() -> {
            Job job = lockOrThrow(jobId);
            if (job.awaitsResend()) {
                job.assignExternalJobId(externalJobId);
                job.start(now());
            }
            return JobResponse.from(job);
        });
    }

    /** ai가 거절한 작업을 사유와 함께 실패로 끝낸다. 그 사이 다른 요청이 먼저 시작시켰으면 그대로 둔다. */
    private JobResponse recordRejected(Long jobId, String errorMessage) {
        return inTx(() -> {
            Job job = lockOrThrow(jobId);
            if (job.awaitsResend()) {
                job.fail(errorMessage, now());
            }
            return JobResponse.from(job);
        });
    }

    /**
     * ai가 알려 준 진행 중·실패 상태를 행을 잠근 뒤 반영한다. 완료는 {@link #completeWithResult}가 맡는다.
     * {@code ai}가 있으면 ai가 실제로 시작·종료한 시각을 함께 남긴다(#580). ai가 작업을 모를 때처럼 응답이 없으면 {@code null}.
     */
    private JobResponse applyAiStatus(Long jobId, JobStatus aiStatus, String errorMessage, JobStatusResponse ai) {
        return inTx(() -> {
            Job job = lockOrThrow(jobId);
            job.syncFrom(aiStatus, errorMessage, now(),
                    ai == null ? null : local(ai.startedAt()), ai == null ? null : local(ai.finishedAt()));
            return JobResponse.from(job);
        });
    }

    private JobStatus toJobStatus(AiJobStatus aiStatus) {
        return switch (aiStatus) {
            case QUEUED -> JobStatus.QUEUED;
            case RUNNING -> JobStatus.RUNNING;
            case SUCCEEDED -> JobStatus.SUCCEEDED;
            case FAILED -> JobStatus.FAILED;
        };
    }

    /** 작업 행을 잠가 다시 읽는다. 같은 작업의 동시 갱신을 한 줄로 세운다. */
    private Job lockOrThrow(Long jobId) {
        return jobRepository.findByIdForUpdate(jobId).orElseThrow(() -> notFound(jobId));
    }

    /** 처리기를 작업 종류로 찾을 수 있게 모은다. 같은 종류가 둘이면 어느 쪽이 저장할지 모호하므로 기동을 멈춘다. */
    private static Map<JobType, JobResultHandler> indexByJobType(List<JobResultHandler> handlers) {
        Map<JobType, JobResultHandler> byType = new EnumMap<>(JobType.class);
        for (JobResultHandler handler : handlers) {
            JobResultHandler previous = byType.putIfAbsent(handler.jobType(), handler);
            if (previous != null) {
                throw new IllegalStateException("작업 종류 " + handler.jobType() + "의 결과 처리기가 둘 이상입니다.");
            }
        }
        return byType;
    }

    private Job findOrThrow(Long jobId) {
        return jobRepository.findById(jobId).orElseThrow(() -> notFound(jobId));
    }

    private BusinessException notFound(Long jobId) {
        return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "ID " + jobId + "번 작업을 찾을 수 없습니다.");
    }

    private <T> T inTx(Supplier<T> action) {
        return Objects.requireNonNull(tx.execute(status -> action.get()));
    }

    private LocalDateTime now() {
        return LocalDateTime.now(clock);
    }

    /** ai가 준 시각(시간대 포함)을 이 서버 시계의 시간대 기준 시각으로 바꾼다. 작업 시각은 모두 이 기준이다. 없으면 {@code null}. */
    private LocalDateTime local(OffsetDateTime time) {
        return time == null ? null : time.atZoneSameInstant(clock.getZone()).toLocalDateTime();
    }
}
