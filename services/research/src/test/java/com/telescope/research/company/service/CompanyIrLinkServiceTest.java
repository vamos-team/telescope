package com.telescope.research.company.service;

import com.telescope.common.config.ClockConfig;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.dto.CompanyIrLinkRequest;
import com.telescope.research.company.dto.CompanyIrLinkResponse;
import com.telescope.research.company.entity.CompanyIrLink;
import com.telescope.research.company.repository.CompanyIrLinkRepository;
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
import java.time.LocalDateTime;
import java.util.Map;
import java.util.List;
import java.util.function.Consumer;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 회사·분기별 IR 링크 관리(#914). 실제 표에 쓰고, 적재 요청에 쓰는 회사별 링크 목록이 바로 따르는지 본다. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, ClockConfig.class, CompanyIrLinkService.class,
        JpaCompanyCatalog.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class CompanyIrLinkServiceTest {

    static final Long ADMIN = 1L;
    static final String KT = "00190321";

    @Autowired CompanyIrLinkService service;
    @Autowired CompanyCatalog catalog;
    @Autowired JdbcTemplate jdbc;
    @Autowired CompanyIrLinkRepository repository;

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

    static Map<String, Object> collected(String corp, Map<String, Object> links) {
        return Map.of(corp, Map.of("ir", Map.of("links", links)));
    }

    @Test
    void 적재_결과로_링크마다_성공과_실패를_남기고_주소를_고치면_지운다() {
        service.create(ADMIN, KT, link("2025Q3", "https://a.example/home", "2025-11-05"));
        service.create(ADMIN, KT, link("2025Q2", "https://a.example/q2.pdf", "2025-08-07"));
        LocalDateTime sent = LocalDateTime.now().plusMinutes(1);   // 두 링크 모두 요청 전에 넣었다

        service.recordResults(7L, sent, collected(KT, Map.of("saved", 1, "failed", List.of(
                Map.of("fiscal_period", "2025Q3", "url", "https://a.example/home", "reason", "not_pdf")))));
        List<CompanyIrLinkResponse> got = service.list(KT);
        assertThat(got.get(0).lastStatus()).isEqualTo("OK");
        assertThat(got.get(0).lastReason()).isNull();
        assertThat(got.get(1).lastStatus()).isEqualTo("FAILED");
        assertThat(got.get(1).lastReason()).isEqualTo("not_pdf");
        assertThat(got.get(1).lastTriedAt()).isNotNull();

        // 주소를 고치면 새 주소는 아직 받아 보지 않았으므로 결과를 지운다
        CompanyIrLinkResponse fixed = service.update(ADMIN, KT, "2025Q3", link(null, "https://a.example/q3.pdf", null));
        assertThat(fixed.lastStatus()).isNull();
        assertThat(fixed.lastReason()).isNull();
        // 발행일만 고치면 결과는 그대로
        assertThat(service.update(ADMIN, KT, "2025Q2", link(null, null, "2025-08-08")).lastStatus()).isEqualTo("OK");
    }

    @Test
    void 요청_뒤에_바꾼_주소나_결과가_없는_회사는_그대로_둔다() {
        LocalDateTime sent = LocalDateTime.now().minusMinutes(1);  // 링크를 요청 뒤에 넣었다
        service.create(ADMIN, KT, link("2025Q3", "https://a.example/q3.pdf", "2025-11-05"));

        service.recordResults(8L, sent, collected(KT, Map.of("saved", 0, "failed", List.of())));
        assertThat(service.list(KT).get(0).lastStatus()).isNull();          // 이 적재는 새 주소를 받지 않았다
        service.recordResults(8L, LocalDateTime.now().plusMinutes(1), Map.of(KT, Map.of("ir", Map.of("saved", 1))));
        assertThat(service.list(KT).get(0).lastStatus()).isNull();          // 예전 수집기(links 없음)
        service.recordResults(8L, LocalDateTime.now().plusMinutes(1), "모양이 틀린 결과");
        service.recordResults(8L, LocalDateTime.now().plusMinutes(1), null);
        assertThat(service.list(KT).get(0).lastStatus()).isNull();
        // 다른 주소의 실패는 이 링크의 것이 아니다
        service.recordResults(9L, LocalDateTime.now().plusMinutes(1), collected(KT, Map.of("failed", List.of(
                Map.of("fiscal_period", "2025Q3", "url", "https://a.example/old", "reason", "not_pdf")))));
        assertThat(service.list(KT).get(0).lastStatus()).isEqualTo("OK");
    }

    @Test
    void 실패_목록이_없거나_모양이_틀리면_성공으로_남기지_않는다() {
        // PR #950 리뷰: "실패 없음"과 "모양이 틀림"을 나눈다. 수집기는 정상 결과에 늘 failed 목록을 넣는다
        service.create(ADMIN, KT, link("2025Q3", "https://a.example/q3.pdf", "2025-11-05"));
        LocalDateTime sent = LocalDateTime.now().plusMinutes(1);
        for (Map<String, Object> bad : List.<Map<String, Object>>of(
                Map.of("saved", 1),                                        // failed 없음
                Map.of("failed", "broken"),                                // 목록이 아님
                Map.of("failed", List.of("문자열 항목")))) {                  // 객체가 아닌 항목
            service.recordResults(7L, sent, collected(KT, bad));
            assertThat(service.list(KT).get(0).lastStatus()).isNull();
        }
        service.recordResults(7L, sent, collected(KT, Map.of("failed", List.of())));   // 빈 목록은 성공
        assertThat(service.list(KT).get(0).lastStatus()).isEqualTo("OK");
    }

    @Test
    void 요청_뒤에_같은_주소로_되돌린_링크에는_예전_실패를_남기지_않는다() {
        // PR #950 리뷰: A→B→A로 고치면 주소 시각이 새로워져, 그 전에 보낸 적재의 A 실패는 이 링크의 것이 아니다
        service.create(ADMIN, KT, link("2025Q3", "https://a.example/A", "2025-11-05"));
        LocalDateTime sent = LocalDateTime.now();
        service.update(ADMIN, KT, "2025Q3", link(null, "https://a.example/B", null));
        service.update(ADMIN, KT, "2025Q3", link(null, "https://a.example/A", null));

        service.recordResults(7L, sent, collected(KT, Map.of("failed", List.of(
                Map.of("fiscal_period", "2025Q3", "url", "https://a.example/A", "reason", "not_pdf")))));
        assertThat(service.list(KT).get(0).lastStatus()).isNull();
    }

    @Test
    void 결과는_읽은_뒤_주소가_바뀌지_않았을_때만_쓴다() {
        // PR #950 리뷰: 결과 반영이 링크를 읽은 뒤 관리자가 주소를 고쳐 커밋하면, 결과로 그 수정을 덮지 않는다
        service.create(ADMIN, KT, link("2025Q3", "https://a.example/A", "2025-11-05"));
        CompanyIrLink read = repository.findAll().get(0);                   // 결과 반영이 읽은 값
        service.update(ADMIN, KT, "2025Q3", link(null, "https://a.example/B", null));   // 그사이 관리자 수정

        int changed = repository.recordResult(read.getId(), read.getUrl(), read.getUrlSetAt(), "FAILED", "not_pdf",
                LocalDateTime.now(), 7L);
        assertThat(changed).isZero();
        CompanyIrLinkResponse now = service.list(KT).get(0);
        assertThat(now.url()).isEqualTo("https://a.example/B");
        assertThat(now.lastStatus()).isNull();
    }

    @Test
    void 없는_회사나_링크는_C002() {
        assertThatThrownBy(() -> service.list("99999999")).satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
        assertThatThrownBy(() -> service.update(ADMIN, KT, "2024Q1", link(null, "https://a.example/x.pdf", null)))
                .satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
        assertThatThrownBy(() -> service.delete(KT, "2024Q1")).satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
    }
}
