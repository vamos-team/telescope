package com.telescope.research.company.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.TestCompanies;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;

import static org.assertj.core.api.Assertions.assertThat;

/** 회사 표 마이그레이션(V43)과 읽기(#899). 시드가 예전 설정(company-names·company-aliases)과 같은지 본다. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class})
class JpaCompanyCatalogTest {

    @Autowired
    CompanyCatalog catalog;

    @Test
    void 마이그레이션이_넣은_4곳을_순서대로_읽는다() {
        assertThat(catalog.all()).containsExactlyElementsOf(TestCompanies.SEED);
    }

    @Test
    void 예전_설정과_같은_이름_대응과_별칭을_만든다() {
        assertThat(catalog.namesByCorpCode()).containsExactlyInAnyOrderEntriesOf(java.util.Map.of(
                "00159023", "SKT", "00243988", "SKB", "00190321", "KT", "00231363", "LGU+"));
        assertThat(catalog.aliasToName())
                .containsEntry("sk텔레콤", "SKT").containsEntry("케이티", "KT")
                .containsEntry("lgu", "LGU+").containsEntry("lg유플러스", "LGU+").containsEntry("유플러스", "LGU+")
                .containsEntry("sk브로드밴드", "SKB").containsEntry("lgu+", "LGU+");
    }
}
