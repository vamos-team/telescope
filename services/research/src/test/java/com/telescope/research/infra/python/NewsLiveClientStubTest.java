package com.telescope.research.infra.python;

import org.junit.jupiter.api.Test;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 뉴스 실시간 검색 가짜 구현(#686)이 실제 구현처럼 검색한 회사의 짧은 이름을 카드에 싣는지. */
class NewsLiveClientStubTest {

    @Test
    void 가짜_카드에도_검색한_회사의_짧은_이름이_들어간다() {
        var stub = new NewsLiveClientStub(Map.of("00190321", "KT"));

        assertThat(stub.search("망 투자", "00190321", 30)).hasSize(2)
                .allSatisfy(card -> assertThat(card.company()).isEqualTo("KT"));
        assertThat(stub.search("망 투자", "99999999", 1)).singleElement()
                .satisfies(card -> assertThat(card.company()).isEmpty());
    }
}
