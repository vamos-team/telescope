package com.telescope.research.infra.python;

import org.junit.jupiter.api.Test;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 뉴스 실시간 검색 가짜 구현(#686)이 실제 구현처럼 검색한 회사의 짧은 이름을 카드에 싣는지. */
class NewsLiveClientStubTest {

    @Test
    void 가짜_카드에도_검색한_회사의_짧은_이름이_들어간다() {
        var stub = new NewsLiveClientStub(Map.of("00190321", "KT"));

        assertThat(stub.search("망 투자", "00190321", 30, "date")).hasSize(2)
                .allSatisfy(card -> assertThat(card.company()).isEqualTo("KT"));
        assertThat(stub.search("망 투자", "99999999", 1, "date")).singleElement()
                .satisfies(card -> assertThat(card.company()).isEmpty());
    }

    @Test
    void 관련도순_가짜_결과는_과거_발행일이라_최신순과_구분된다() {
        var stub = new NewsLiveClientStub(Map.of("00159023", "SKT"));
        String today = java.time.LocalDate.now().toString();

        assertThat(stub.search("유심 해킹", "00159023", 30, "date")).allSatisfy(c -> assertThat(c.date()).isEqualTo(today));
        assertThat(stub.search("유심 해킹", "00159023", 30, "sim")).allSatisfy(c -> assertThat(c.date()).isLessThan(today));
    }
}
