package com.telescope.research.infra.python;

/**
 * 작업이 쓸 LLM 설정(#986, ai-contract 2.22). 관리자 AI 설정이 켜져 있을 때만 작업 요청에 싣는다. 없으면 ai는 env(#983)로 돈다.
 *
 * <p>API 키는 싣지 않는다. 작업 요청은 {@code job_outbox}·Kafka·{@code job.start_request}에 저장되므로, ai가 실행할 때
 * {@code settingVersion}으로 research 내부 API({@code GET /internal/v1/ai-settings/{version}/key})에서 받는다.
 *
 * @param settingVersion 관리자 AI 설정 버전({@code ai_setting.id})
 * @param provider       {@code openai} · {@code anthropic}
 * @param model          이 작업에 쓸 모델(기능별 모델 → 기본 모델 순서로 research가 정한 값)
 */
public record LlmRef(Long settingVersion, String provider, String model) {
}
