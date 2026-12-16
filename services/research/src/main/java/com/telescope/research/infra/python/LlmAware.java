package com.telescope.research.infra.python;

/**
 * LLM 설정({@link LlmRef})을 실을 수 있는 작업 요청(#986). 작업을 보낼 때 {@code JobService}가 작업 종류에 맞는 설정을 채운다.
 *
 * @param <T> 요청 형식
 */
public interface LlmAware<T> {

    /** 이 요청에 LLM 설정을 실은 새 요청. {@code null}이면 싣지 않는다(ai는 env로 돈다). */
    T withLlm(LlmRef llm);
}
