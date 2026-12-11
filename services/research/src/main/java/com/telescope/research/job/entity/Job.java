package com.telescope.research.job.entity;

import com.telescope.common.entity.BaseTimeEntity;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDateTime;

/**
 * 오래 걸리는 작업(자료 준비, 분석, 예측)의 상태.
 * 대상(DocumentVersion 등)이 {@code jobId}로 이 Job을 가리키며, Job은 대상을 모른다.
 *
 * MVP: 소유자 컬럼이 없고 낙관적 락({@code @Version})도 없다. 같은 작업의 동시 갱신은
 * 서비스가 행 잠금({@code JobRepository#findByIdForUpdate})으로 직렬화해 막는다.
 */
@Getter
@Entity
@Table(name = "job")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Job extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 30)
    private JobType jobType;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private JobStatus status;

    @Column(length = 100)
    private String externalJobId;

    private String errorMessage;

    private LocalDateTime startedAt;

    private LocalDateTime finishedAt;

    /** 결과 저장에 실패한 횟수. 한도에 닿으면 작업을 FAILED로 끝낸다(#63). */
    @Column(nullable = false)
    private int resultSaveFailures;

    /**
     * Kafka로 받은 작업의 지금 반영 중인 실행 번호(job-shell attemptId, #803, job-queue.md Q5).
     * 상태 소비자는 이 번호의 최종 상태만 반영해 겹친 실행이 서로를 덮지 않게 한다. HTTP 경로 작업은 {@code null}이다.
     */
    @Column(length = 64)
    private String currentAttemptId;

    /** 서로 다른 실행 번호의 {@code RUNNING}을 센 시도 횟수(독 메시지 한도 판단, #803 Q7). HTTP 경로 작업은 0이다. */
    @Column(nullable = false)
    private int attempts;

    /**
     * ai에 보낼 시작 요청 JSON(#64). 접수됐는지 모를 때 같은 요청을 다시 보내려고 둔다.
     * 시작(접수)되거나 실패로 끝나면 비운다. 변환은 서비스가 한다.
     */
    @JdbcTypeCode(SqlTypes.JSON)
    private String startRequest;

    private Job(JobType jobType) {
        this.jobType = jobType;
        this.status = JobStatus.QUEUED;
    }

    public static Job create(JobType jobType) {
        return new Job(jobType);
    }

    public boolean isTerminal() {
        return status.isTerminal();
    }

    public void assignExternalJobId(String externalJobId) {
        this.externalJobId = externalJobId;
    }

    /**
     * 보낼 시작 요청을 둔다. 아직 ai에 접수되지 않은 작업(QUEUED, 접수 번호 없음)에만 둘 수 있다.
     *
     * @throws BusinessException 이미 접수됐거나 끝난 작업이면 {@code JOB_INVALID_TRANSITION}
     */
    public void queueStartRequest(String requestJson) {
        requireNotStarted();
        this.startRequest = requestJson;
    }

    /**
     * 아직 ai에 접수되지 않은 작업(QUEUED, 접수 번호 없음)인지 확인한다. 시작 요청을 두기 전에 부른다
     * (HTTP는 {@link #queueStartRequest}, Kafka는 아웃박스에 쓰기 전).
     *
     * @throws BusinessException 이미 접수됐거나 끝난 작업이면 {@code JOB_INVALID_TRANSITION}
     */
    public void requireNotStarted() {
        if (status != JobStatus.QUEUED || externalJobId != null) {
            throw new BusinessException(ErrorCode.JOB_INVALID_TRANSITION, "이미 시작했거나 끝난 작업에는 시작 요청을 둘 수 없습니다.");
        }
    }

    /**
     * HTTP로 시작한 작업인지. ai 접수 번호나 다시 보낼 시작 요청이 있으면 HTTP 길로 시작한 것이다. Kafka로 보낸 작업은
     * 요청을 아웃박스에만 두고 접수 번호를 받지 않아 둘 다 없다. 전송 설정을 kafka로 바꾸기 전에 HTTP로 시작한 작업을
     * 가려, 바꾼 뒤에도 HTTP로 상태를 묻게 하는 데 쓴다(#861).
     */
    public boolean startedOverHttp() {
        return externalJobId != null || startRequest != null;
    }

    /** 접수 번호가 없어 시작 요청을 다시 보내야 하는 상태인지. */
    public boolean awaitsResend() {
        return status == JobStatus.QUEUED && externalJobId == null && startRequest != null;
    }

    public void start(LocalDateTime now) {
        transitionTo(JobStatus.RUNNING);
        this.startedAt = now;
        this.startRequest = null;
    }

    public void succeed(LocalDateTime now) {
        transitionTo(JobStatus.SUCCEEDED);
        this.finishedAt = now;
    }

    public void fail(String errorMessage, LocalDateTime now) {
        transitionTo(JobStatus.FAILED);
        this.errorMessage = errorMessage;
        this.finishedAt = now;
        this.startRequest = null;
    }

    /**
     * ai 서비스가 알려 준 상태를 반영한다. 시각은 반영하는 지금({@code now})으로 남긴다.
     * ai가 시각을 주면 {@link #syncFrom(JobStatus, String, LocalDateTime, LocalDateTime, LocalDateTime)}를 쓴다.
     */
    public void syncFrom(JobStatus aiStatus, String aiErrorMessage, LocalDateTime now) {
        syncFrom(aiStatus, aiErrorMessage, now, null, null);
    }

    /**
     * ai 서비스가 알려 준 상태와 시각을 반영한다. 폴링 때마다 호출되므로 예외 대신 무시하는 경우가 있다.
     *  이미 종료됐으면 아무것도 하지 않는다.
     *  ai가 QUEUED라고 해도 되돌리지 않는다.
     *  RUNNING을 건너뛰고 바로 SUCCEEDED를 받으면 시작 처리 후 완료한다.
     *
     * <p>시각(#580): 조회한 시각이 아니라 ai가 실제로 시작·종료한 시각({@code aiStartedAt}, {@code aiFinishedAt})을 남긴다.
     * 시작 시각은 접수할 때 넣어 둔 값(접수 시각)을 ai가 실제로 시작한 시각으로 고친다. 그래서 {@code startedAt - createdAt}이
     * ai 대기열에서 기다린 시간이 된다. ai가 시각을 주지 않으면(예전 ai) 지금까지처럼 {@code now}를 쓴다.
     * 두 서버의 시계가 조금 어긋나도 시작이 접수보다, 종료가 시작보다 앞서지 않게 맞춘다.
     */
    public void syncFrom(JobStatus aiStatus, String aiErrorMessage, LocalDateTime now,
                         LocalDateTime aiStartedAt, LocalDateTime aiFinishedAt) {
        if (isTerminal()) {
            return;
        }
        if (status == aiStatus) {
            correctStartedAt(aiStartedAt);
            return;
        }
        switch (aiStatus) {
            case QUEUED -> { }
            case RUNNING -> start(aiStartedAt != null ? aiStartedAt : now);
            case SUCCEEDED -> {
                if (status == JobStatus.QUEUED) {
                    start(aiStartedAt != null ? aiStartedAt : now);
                } else {
                    correctStartedAt(aiStartedAt);
                }
                succeed(finishTime(aiFinishedAt, now));
            }
            case FAILED -> {
                correctStartedAt(aiStartedAt);
                fail(aiErrorMessage, finishTime(aiFinishedAt, now));
            }
        }
    }

    /**
     * ai가 실제로 시작한 시각을 알면 시작 시각을 그 값으로 고친다. 다만 접수 시각(지금 값)보다 앞서면 고치지 않는다.
     * ai는 접수받은 뒤에야 시작하므로 앞선다면 두 서버의 시계 차이다. 접수 시각은 이 서버 시계로 찍어 생성 시각보다 늦으므로,
     * 이렇게 두면 대기 시간({@code startedAt - createdAt})이 음수가 되지 않는다. 같은 값이 반복돼도 결과는 같다.
     */
    private void correctStartedAt(LocalDateTime aiStartedAt) {
        if (aiStartedAt != null && (startedAt == null || !aiStartedAt.isBefore(startedAt))) {
            this.startedAt = aiStartedAt;
        }
    }

    /** 종료 시각: ai 값이 있으면 그 값, 없으면 지금. 시작보다 앞서면(시계 차이) 시작 시각으로 맞춘다. */
    private LocalDateTime finishTime(LocalDateTime aiFinishedAt, LocalDateTime now) {
        LocalDateTime finished = aiFinishedAt != null ? aiFinishedAt : now;
        return startedAt != null && finished.isBefore(startedAt) ? startedAt : finished;
    }

    /**
     * 결과 저장 실패를 한 번 기록한다. 한도({@code maxAttempts})에 닿으면 사유와 함께 FAILED로 끝낸다.
     * 이미 끝난 작업이면 아무것도 하지 않는다(다른 요청이 먼저 끝냈을 수 있다).
     *
     * @return 이번 기록으로 작업을 포기했으면 true
     */
    public boolean recordResultSaveFailure(int maxAttempts, String errorMessage, LocalDateTime now) {
        if (isTerminal()) {
            return false;
        }
        resultSaveFailures++;
        if (resultSaveFailures < maxAttempts) {
            return false;
        }
        fail(errorMessage, now);
        return true;
    }

    /**
     * Kafka {@code RUNNING}을 받았을 때 실행 번호를 반영한다(#803, job-queue.md Q5·Q7). 새 실행 번호면 현재 번호를 바꾸고
     * 시도 횟수를 올린다. 같은 번호면 다시 받은 것이라 아무것도 하지 않는다. {@code attemptId}가 없으면(HTTP 등) 새 실행으로 본다.
     *
     * @return 새 실행이면 true
     */
    public boolean beginAttempt(String attemptId) {
        if (attemptId != null && attemptId.equals(currentAttemptId)) {
            return false;
        }
        currentAttemptId = attemptId;
        attempts++;
        return true;
    }

    /**
     * 최종 상태(SUCCEEDED·FAILED)를 이 실행 번호로 반영해도 되는지(#803 Q5). 현재 실행 번호와 같을 때만 반영한다.
     * 이미 새 실행이 시작된 뒤 끝난 예전 실행의 상태는 버린다. {@code attemptId}가 없으면(HTTP 등) 늘 허용한다.
     */
    public boolean isCurrentAttempt(String attemptId) {
        return attemptId == null || attemptId.equals(currentAttemptId);
    }

    private void transitionTo(JobStatus next) {
        if (!status.canTransitionTo(next)) {
            throw new BusinessException(ErrorCode.JOB_INVALID_TRANSITION,
                    "작업 상태를 " + status + "에서 " + next + "(으)로 바꿀 수 없습니다.");
        }
        this.status = next;
    }
}
