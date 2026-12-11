package com.telescope.research.company.service;

import com.telescope.research.company.TestCompanies;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/** 회사 목록 규칙(#899). 켜진 회사·켜진 상장사·이름 대응·별칭을 회사 표 순서대로 돌려준다. */
class CompanyCatalogTest {

    private static final CompanyInfo SKT = new CompanyInfo("00159023", "SKT", "SK텔레콤", "017670", List.of("sk텔레콤"), true);
    private static final CompanyInfo OFF = new CompanyInfo("00000001", "OFF", "꺼진회사", "000001", List.of("오프"), false);
    private static final CompanyInfo SKB = new CompanyInfo("00243988", "SKB", "SK브로드밴드", null, List.of("sk브로드밴드"), true);
    private final CompanyCatalog catalog = CompanyCatalog.of(List.of(SKT, OFF, SKB));

    @Test
    void 시드는_예전_설정과_같은_목록을_만든다() {
        CompanyCatalog seed = TestCompanies.seed();

        // 3사만 쓰던 곳(애널리스트·대시보드·요약 차트)은 켜진 상장사, SKB까지 쓰던 곳은 켜진 회사 전체
        assertThat(seed.listedShortNames()).containsExactly("SKT", "KT", "LGU+");
        assertThat(seed.enabledShortNames()).containsExactly("SKT", "KT", "LGU+", "SKB");
        assertThat(seed.enabledCorpCodes()).containsExactly("00159023", "00190321", "00231363", "00243988");
    }

    @Test
    void 켜진_회사와_켜진_상장사는_순서를_지키고_꺼진_회사를_뺀다() {
        assertThat(catalog.enabledShortNames()).containsExactly("SKT", "SKB");
        assertThat(catalog.listedShortNames()).containsExactly("SKT");
        assertThat(catalog.enabledCorpCodes()).containsExactly("00159023", "00243988");
    }

    @Test
    void 이름_대응은_꺼진_회사도_담는다() {
        // 지난 판·문서의 회사 고유번호가 계속 이름으로 바뀌어야 한다
        assertThat(catalog.namesByCorpCode()).containsEntry("00000001", "OFF").containsEntry("00159023", "SKT");
        assertThat(catalog.corpCodesByName()).containsEntry("OFF", "00000001");
    }

    @Test
    void 별칭은_켜진_회사의_짧은_이름과_별칭을_소문자로_대응한다() {
        assertThat(catalog.aliasToName())
                .containsEntry("skt", "SKT")
                .containsEntry("sk텔레콤", "SKT")
                .containsEntry("sk브로드밴드", "SKB")
                .doesNotContainKeys("off", "오프");
    }

    @Test
    void 고른_회사는_대소문자와_공백을_무시하고_켜진_회사의_표기로_돌려준다() {
        assertThat(catalog.enabledShortName(" skt ")).contains("SKT");
        assertThat(catalog.enabledShortName("off")).isEmpty();
        assertThat(catalog.enabledShortName(null)).isEmpty();
    }

    @Test
    void 글자_정리는_유니코드_공백도_앞뒤에서_지운다() {
        assertThat(CompanyText.clean("\u00a0 KT\u2007\t")).isEqualTo("KT");
        assertThat(CompanyText.clean(null)).isEmpty();
        assertThat(CompanyText.isBlank("\u00a0\u202f")).isTrue();
        assertThat(CompanyText.clean("K T")).isEqualTo("K T");
    }
}
