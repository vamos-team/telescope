package com.telescope.research.job.service;

import com.telescope.research.infra.python.LlmRef;
import com.telescope.research.job.entity.JobType;

/**
 * 작업 종류에 맞는 LLM 설정을 정한다(#986). 관리자 AI 설정({@code aisetting})이 구현한다.
 * {@code null}이면 요청에 싣지 않고 ai는 env(#983)로 돈다.
 */
@FunctionalInterface
public interface JobLlmResolver {

    /** 설정을 쓰지 않는 기본 구현. */
    JobLlmResolver NONE = jobType -> null;

    LlmRef llmFor(JobType jobType);
}
