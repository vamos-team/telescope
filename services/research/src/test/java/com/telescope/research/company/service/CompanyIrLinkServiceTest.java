package com.telescope.research.company.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.dto.CompanyIrLinkRequest;
import com.telescope.research.company.dto.CompanyIrLinkResponse;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.util.List;
import java.util.function.Consumer;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 회사·분기별 IR 링크 관리(#914). 실제 표에 쓰고, 적재 요청에 쓰는 회사별 링크 목록이 바로 따르는지 본다. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, CompanyIrLinkService.class, JpaCompanyCatalog.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class CompanyIrLinkServiceTest {

    static final Long ADMIN = 1L;
    static final String KT = "00190321";

    @Autowired CompanyIrLinkService service;
    @Autowired CompanyCatalog catalog;
    @Autowired JdbcTemplate jdbc;

    @AfterEach
    void cleanUp() {
        jdbc.update("delete from app.company_ir_link");
    }

    static CompanyIrLinkRequest link(String period, String url, String date) {
        return new CompanyIrLinkRequest(period, url, date);
    }

    static Consumer<Throwable> code(ErrorCode expected) {
        return e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(expected);
    }

    @Test
    void 추가하면_분기_순서로_보이고_적재용_목록이_바로_따른다() {
        service.create(ADMIN, KT, link("2025q3", " https://ir.example.com/q3.pdf ", "2025-11-05"));
        CompanyIrLinkResponse q2 = service.create(ADMIN, KT, link("2025Q2", "http://ir.example.com/q2.pdf", "2025-08-07"));

        assertThat(q2.updatedBy()).isEqualTo(ADMIN);
        assertThat(service.list(KT)).extracting(CompanyIrLinkResponse::fiscalPeriod).containsExactly("2025Q2", "2025Q3");
        assertThat(service.list(KT).get(1).url()).isEqualTo("https://ir.example.com/q3.pdf");   // 공백은 지운다
        assertThat(catalog.irLinksByCorpCode()).containsOnlyKeys(KT);
        assertThat(catalog.irLinksByCorpCode().get(KT)).containsExactly(
                new IrLinkInfo("2025Q2", "http://ir.example.com/q2.pdf", LocalDate.of(2025, 8, 7)),
                new IrLinkInfo("2025Q3", "https://ir.example.com/q3.pdf", LocalDate.of(2025, 11, 5)));
    }

    @Test
    void 같은_분기는_C004이고_형식이_틀리면_C001이다() {
        service.create(ADMIN, KT, link("2025Q3", "https://a.example/q3.pdf", "2025-11-05"));
        assertThatThrownBy(() -> service.create(ADMIN, KT, link("2025Q3", "https://a.example/x.pdf", "2025-11-06")))
                .satisfies(code(ErrorCode.DUPLICATE_VALUE));
        for (CompanyIrLinkRequest bad : List.of(
                link("2025Q5", "https://a.example/x.pdf", "2025-11-05"),
                link("2025-3", "https://a.example/x.pdf", "2025-11-05"),
                link("2025Q1", "ftp://a.example/x.pdf", "2025-05-05"),
                link("2025Q1", "https:///x.pdf", "2025-05-05"),
                link("2025Q1", "https://a.example/" + "x".repeat(CompanyIrLinkService.URL_MAX), "2025-05-05"),
                link("2025Q1", "https://a.example/x.pdf", null),
                link("2025Q1", "https://a.example/x.pdf", "2025/05/05"))) {
            assertThatThrownBy(() -> service.create(ADMIN, KT, bad)).satisfies(code(ErrorCode.INVALID_INPUT));
        }
    }

    @Test
    void 주소와_발표일만_고치고_지우면_적재용_목록에서_빠진다() {
        service.create(ADMIN, KT, link("2025Q3", "https://a.example/q3.pdf", "2025-11-05"));

        CompanyIrLinkResponse changed = service.update(2L, KT, "2025q3", link(null, "https://a.example/q3-v2.pdf", null));
        assertThat(changed.url()).isEqualTo("https://a.example/q3-v2.pdf");
        assertThat(changed.publishedDate()).isEqualTo(LocalDate.of(2025, 11, 5));          // 비운 칸은 그대로
        assertThat(changed.updatedBy()).isEqualTo(2L);
        assertThat(service.update(2L, KT, "2025Q3", link(null, null, "2025-11-06")).publishedDate())
                .isEqualTo(LocalDate.of(2025, 11, 6));

        service.delete(KT, "2025Q3");
        assertThat(service.list(KT)).isEmpty();
        assertThat(catalog.irLinksByCorpCode()).isEmpty();
    }

    @Test
    void 없는_회사나_링크는_C002() {
        assertThatThrownBy(() -> service.list("99999999")).satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
        assertThatThrownBy(() -> service.update(ADMIN, KT, "2024Q1", link(null, "https://a.example/x.pdf", null)))
                .satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
        assertThatThrownBy(() -> service.delete(KT, "2024Q1")).satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
    }
}
