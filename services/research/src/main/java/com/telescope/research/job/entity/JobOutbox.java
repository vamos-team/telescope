package com.telescope.research.job.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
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
 * Kafka로 보낼 메시지 한 건(#214 아웃박스). 작업({@link Job}) 상태를 바꾸는 트랜잭션에서 함께 저장하고,
 * 릴레이가 커밋된 행을 발행한 뒤 보낸 시각을 남긴다. 보낸 행은 지우지 않는다. 작업 하나에 토픽마다 하나다.
 */
@Getter
@Entity
@Table(name = "job_outbox")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class JobOutbox extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** 요청을 보낼 작업. 메시지 키({@code jobId})로도 쓴다. */
    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false, length = 200)
    private String topic;

    /** 봉투의 payload(JSON). ai 시작 요청 본문과 같은 모양이다. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String payload;

    private LocalDateTime sentAt;

    /** 다시 보내도 안 되는 실패로 보내지 않기로 한 시각. 이때 작업은 실패로 끝난다. */
    private LocalDateTime discardedAt;

    @Column(nullable = false)
    private int publishFailures;

    private JobOutbox(Long jobId, String topic, String payload) {
        this.jobId = jobId;
        this.topic = topic;
        this.payload = payload;
    }

    /** 보낼 요청을 만든다. 저장은 작업을 만드는 트랜잭션에서 한다. */
    public static JobOutbox of(Long jobId, String topic, String payload) {
        return new JobOutbox(jobId, topic, payload);
    }

    /** 브로커가 받았다고 확인한 뒤 보낸 시각을 남긴다. */
    public void markSent(LocalDateTime now) {
        this.sentAt = now;
    }

    /** 발행 실패를 센다. 행은 보내지 않은 채로 남아 다음 주기에 다시 보낸다. */
    public void recordPublishFailure() {
        this.publishFailures++;
    }

    /** 다시 보내도 같은 실패라 보내지 않기로 한다. 릴레이는 이 행을 다시 읽지 않는다. */
    public void discard(LocalDateTime now) {
        this.publishFailures++;
        this.discardedAt = now;
    }
}
