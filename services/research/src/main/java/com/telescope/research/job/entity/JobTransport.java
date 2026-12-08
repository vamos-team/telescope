package com.telescope.research.job.entity;

/**
 * 작업 시작 요청을 ai에 보내는 방식(#214). 작업 종류마다 설정 {@code app.job.transport.<종류>}로 고른다.
 */
public enum JobTransport {
    /** 지금 방식. research가 ai에 HTTP로 시작을 요청하고 상태를 묻는다. */
    HTTP,
    /** 아웃박스에 요청을 저장하고 릴레이가 Kafka 요청 토픽으로 발행한다. */
    KAFKA
}
