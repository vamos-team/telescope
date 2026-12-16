package com.telescope.research.infra.python;

/**
 * LLM 연결 확인 요청(#986, D8, ai-contract 2.22). 관리자 화면의 "연결 확인"에서 ai에 짧은 호출을 부탁한다.
 * 키가 실리지만 HTTP로 한 번 가고 작업 요청처럼 저장되지 않는다.
 *
 * @param provider {@code openai} · {@code anthropic}
 * @param model    시험할 모델
 * @param apiKey   시험할 키
 */
public record LlmTestRequest(String provider, String model, String apiKey) {

    @Override
    public String toString() {
        return "LlmTestRequest[provider=" + provider + ", model=" + model + ", apiKey=***]";
    }
}
