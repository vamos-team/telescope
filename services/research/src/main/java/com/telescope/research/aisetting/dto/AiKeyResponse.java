package com.telescope.research.aisetting.dto;

/**
 * 키 조회 내부 API 응답(#986, ai-contract 2.22). ai가 작업을 실행할 때 설정 버전으로 받는다. 저장·로그에 남기지 않는다.
 *
 * @param provider {@code openai} · {@code anthropic}
 * @param apiKey   API 키 원문
 */
public record AiKeyResponse(String provider, String apiKey) {

    @Override
    public String toString() {
        return "AiKeyResponse[provider=" + provider + ", apiKey=***]";
    }
}
