package com.telescope.research.company.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.dto.CompanyAdminResponse;
import com.telescope.research.company.dto.CompanyCreateRequest;
import com.telescope.research.company.dto.CompanyCreatedResponse;
import com.telescope.research.company.dto.CompanyUpdateRequest;
import com.telescope.research.company.entity.Industry;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 관리자 대상 회사 추가·수정·끄기(#902). 실제 회사 표(시드 4곳)에 쓰고, 목록 조회기가 바로 따르는지 본다. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, CompanyAdminService.class, JpaCompanyCatalog.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class CompanyAdminServiceTest {

    static final Long ADMIN = 1L;

    @Autowired CompanyAdminService service;
    @Autowired CompanyCatalog catalog;
    @Autowired JdbcTemplate jdbc;

    @AfterEach
    void cleanUp() {
        // 시드 4곳만 남기고 모든 칸을 마이그레이션 값(V43·V44)으로 되돌린다. 단언이 실패해도 늘 돈다(PR #907 리뷰)
        jdbc.update("delete from app.company where corp_code not in ('00159023','00190321','00231363','00243988')");
        restore("00159023", "SK텔레콤", "017670", "[\"sk텔레콤\"]", "[\"SK텔레콤\"]", 1);
        restore("00190321", "KT", "030200", "[\"케이티\"]", "[\"KT\"]", 2);
        restore("00231363", "LG유플러스", "032640", "[\"lgu\", \"lg유플러스\", \"유플러스\"]", "[\"LG유플러스\"]", 3);
        restore("00243988", "SK브로드밴드", null, "[\"sk브로드밴드\"]", "[\"SK브로드밴드\"]", 4);
    }

    void restore(String corpCode, String name, String stockCode, String aliases, String newsQueries, int order) {
        jdbc.update("update app.company set name = ?, stock_code = ?, aliases = ?::jsonb, news_queries = ?::jsonb,"
                + " display_order = ?, enabled = true, industry = 'TELECOM', updated_by = null where corp_code = ?",
                name, stockCode, aliases, newsQueries, order, corpCode);
    }

    static CompanyCreateRequest samsung() {
        return new CompanyCreateRequest(" 00126380 ", "삼성전자", "삼성전자", "005930", List.of("삼성", " Samsung ", "samsung", ""),
                List.of("삼성전자"));
    }

    @Test
    void 추가하면_켠_상태로_맨_뒤에_두고_안내를_돌려준다() {
        CompanyCreatedResponse created = service.create(ADMIN, samsung());

        CompanyAdminResponse c = created.company();
        assertThat(c.corpCode()).isEqualTo("00126380");
        assertThat(c.enabled()).isTrue();
        assertThat(c.listed()).isTrue();
        assertThat(c.displayOrder()).isEqualTo(5);
        assertThat(c.updatedBy()).isEqualTo(ADMIN);
        // 별칭은 소문자로, 공백·중복·빈 값은 뺀다
        assertThat(c.aliases()).containsExactly("삼성", "samsung");
        assertThat(created.notice()).contains("적재 시간").contains("CPU");
        // 목록 조회기가 바로 따른다(캐시 없음)
        assertThat(catalog.enabledShortNames()).containsExactly("SKT", "KT", "LGU+", "SKB", "삼성전자");
        assertThat(catalog.aliasToName()).containsEntry("samsung", "삼성전자");
    }

    @Test
    void 이미_있는_고유번호나_짧은_이름은_C004로_거절한다() {
        assertThatThrownBy(() -> service.create(ADMIN, new CompanyCreateRequest("00159023", "SKT2", "x", null, null, null)))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.DUPLICATE_VALUE));
        assertThatThrownBy(() -> service.create(ADMIN, new CompanyCreateRequest("00126380", "skt", "x", null, null, null)))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.DUPLICATE_VALUE));
    }

    @Test
    void 별칭이_다른_회사의_이름이나_별칭과_겹치면_C004로_거절한다() {
        // 검색어 'sk텔레콤'이 두 회사로 갈리면 안 된다
        assertThatThrownBy(() -> service.create(ADMIN, new CompanyCreateRequest("00126380", "SKX", "x", null, List.of("SK텔레콤"), null)))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.DUPLICATE_VALUE);
                    assertThat(e.getMessage()).contains("SKT");
                });
        assertThatThrownBy(() -> service.update(ADMIN, "00190321", new CompanyUpdateRequest(null, null, List.of("kt", "lgu"), null, null, null)))
                .isInstanceOf(BusinessException.class);
    }

    @Test
    void 형식이_틀리면_C001로_거절한다() {
        assertThatThrownBy(() -> service.create(ADMIN, new CompanyCreateRequest("1234", "X", "x", null, null, null)))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT));
        assertThatThrownBy(() -> service.create(ADMIN, new CompanyCreateRequest("00126380", "A B", "x", null, null, null)))
                .isInstanceOf(BusinessException.class).hasMessageContaining("shortName");
        assertThatThrownBy(() -> service.create(ADMIN, new CompanyCreateRequest("00126380", "X", "x", "5930", null, null)))
                .isInstanceOf(BusinessException.class).hasMessageContaining("stockCode");
        assertThatThrownBy(() -> service.create(ADMIN, new CompanyCreateRequest("00126380", "X", " ", null, null, null)))
                .isInstanceOf(BusinessException.class).hasMessageContaining("name");
    }

    @Test
    void 끄면_적재_대상과_화면_목록에서_빠지고_이름_대응에는_남는다() {
        CompanyAdminResponse off = service.update(ADMIN, "00243988", new CompanyUpdateRequest(null, null, null, null, false, null));

        assertThat(off.enabled()).isFalse();
        assertThat(off.updatedBy()).isEqualTo(ADMIN);
        assertThat(catalog.enabledCorpCodes()).doesNotContain("00243988");
        assertThat(catalog.namesByCorpCode()).containsEntry("00243988", "SKB");
        assertThat(service.listAll()).extracting(CompanyAdminResponse::corpCode).contains("00243988");
    }

    @Test
    void 비운_칸은_그대로_두고_빈_종목코드는_비상장으로_바꾼다() {
        CompanyAdminResponse c = service.update(ADMIN, "00190321",
                new CompanyUpdateRequest("케이티", "", null, List.of("KT", "케이티"), null, 7));

        assertThat(c.name()).isEqualTo("케이티");
        assertThat(c.stockCode()).isNull();
        assertThat(c.listed()).isFalse();
        assertThat(c.aliases()).containsExactly("케이티");
        assertThat(c.newsQueries()).containsExactly("KT", "케이티");
        assertThat(c.displayOrder()).isEqualTo(7);
        assertThat(catalog.listedShortNames()).doesNotContain("KT");
    }

    @Test
    void 줄바꿈_없는_공백도_공백으로_보고_지운다() {
        // Java strip()은 NBSP를 남기지만 job-shell(Python)은 지워 빈 값으로 거절한다. 두 쪽 판정을 맞춘다(PR #907 리뷰)
        CompanyAdminResponse c = service.update(ADMIN, "00190321",
                new CompanyUpdateRequest("\u00a0KT\u00a0", null, null, List.of("\u00a0", " KT\u2007"), null, null));

        assertThat(c.name()).isEqualTo("KT");
        assertThat(c.newsQueries()).containsExactly("KT");
        assertThatThrownBy(() -> service.update(ADMIN, "00190321", new CompanyUpdateRequest("\u00a0", null, null, null, null, null)))
                .isInstanceOf(BusinessException.class).hasMessageContaining("name");
    }

    @Test
    void 목록_순서는_상한을_넘길_수_없고_상한에_닿으면_추가를_막는다() {
        // 상한이 없으면 가장 큰 순서 + 1이 정수 넘침으로 음수가 되어 새 회사가 맨 앞에 온다(PR #907 리뷰)
        assertThatThrownBy(() -> service.update(ADMIN, "00190321",
                new CompanyUpdateRequest(null, null, null, null, null, Integer.MAX_VALUE)))
                .isInstanceOf(BusinessException.class).hasMessageContaining("displayOrder");

        service.update(ADMIN, "00243988", new CompanyUpdateRequest(null, null, null, null, null, CompanyAdminService.DISPLAY_ORDER_MAX));
        assertThatThrownBy(() -> service.create(ADMIN, samsung()))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT));
    }

    @Test
    void 바꾸지_않은_칸은_다른_요청이_저장한_값을_되돌리지_않는다() {
        // 한 관리자가 끈 뒤 다른 관리자가 이름만 바꿔도 꺼진 상태가 남는다(@DynamicUpdate, PR #907 리뷰)
        service.update(ADMIN, "00243988", new CompanyUpdateRequest(null, null, null, null, false, null));
        service.update(2L, "00243988", new CompanyUpdateRequest("SK브로드밴드(주)", null, null, null, null, null));

        assertThat(service.listAll()).filteredOn(c -> c.corpCode().equals("00243988"))
                .singleElement().satisfies(c -> {
                    assertThat(c.enabled()).isFalse();
                    assertThat(c.name()).isEqualTo("SK브로드밴드(주)");
                });
    }

    @Test
    void 업종은_목록에서_고르고_비우면_통신이며_목록_밖은_C001() {
        // 마이그레이션(V46)이 지금 4곳을 통신으로 채웠다
        assertThat(catalog.all()).allSatisfy(c -> assertThat(c.industry()).isEqualTo(Industry.TELECOM));
        CompanyAdminResponse added = service.create(ADMIN, samsung()).company();       // 업종을 보내지 않음
        assertThat(added.industry()).isEqualTo("TELECOM");
        assertThat(added.industryName()).isEqualTo("통신");

        for (String bad : List.of("통신", "telecom", "BANK")) {                          // 이름·소문자·목록 밖은 거절
            assertThatThrownBy(() -> service.update(ADMIN, "00126380",
                    new CompanyUpdateRequest(null, null, null, null, null, null, bad)))
                    .isInstanceOfSatisfying(BusinessException.class,
                            e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT));
        }
        assertThat(service.update(ADMIN, "00126380", new CompanyUpdateRequest(null, null, null, null, null, null,
                " TELECOM ")).industry()).isEqualTo("TELECOM");
        assertThat(CompanyAdminService.industries()).extracting("code", "name")
                .containsExactly(org.assertj.core.groups.Tuple.tuple("TELECOM", "통신"));
    }

    @Test
    void 없는_회사를_고치면_C002() {
        assertThatThrownBy(() -> service.update(ADMIN, "99999999", new CompanyUpdateRequest("x", null, null, null, null, null)))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND));
    }
}
