package com.telescope.research.document.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.DocumentResponse;
import com.telescope.research.document.dto.PublicDocument;
import com.telescope.research.document.repository.DocumentSummaryRepository;
import com.telescope.research.document.repository.DocumentVersionRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import com.telescope.research.datasync.service.DataSyncProperties;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 공용 문서 목록·검색. 실제 PostgreSQL에서 활성 판의 문서만 나오는지까지 본다. 테스트마다 되돌린다. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, PublicDocumentRegistrar.class})
class PublicDocumentListServiceTest {

    static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    /** 오늘은 2026-12-03이다. */
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-12-03T03:00:00Z"), SEOUL);

    @Autowired PublicDocumentRegistrar registrar;
    @Autowired DocumentVersionRepository versionRepository;
    @Autowired DocumentSummaryRepository summaryRepository;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired JdbcTemplate jdbc;

    PublicDocumentListService service;
    Long jobId;
    Long active;

    @BeforeEach
    void setUp() {
        DataSyncService dataSync = Mockito.mock(DataSyncService.class);
        Mockito.when(dataSync.activeVersion()).thenAnswer(call -> dataVersionRepository.findByActiveTrue());
        DataSyncProperties props = new DataSyncProperties(List.of(), 5, Map.of("00159023", "SKT", "00243988", "SKB", "00190321", "KT", "00231363", "LGU+"), Map.of("SKT", List.of("sk텔레콤"), "KT", List.of("케이티"), "LGU+", List.of("lgu", "lg유플러스", "유플러스"), "SKB", List.of("sk브로드밴드")));
        service = new PublicDocumentListService(dataSync, props, versionRepository, summaryRepository, Mockito.mock(NewsDocumentService.class), CLOCK);
        jdbc.update("update app.data_version set is_active = false");
        jobId = job();
        active = dataVersion();
        add(active, "ir:skt-1q", "IR", "SKT", "SK텔레콤 2026년 1분기 실적발표", "2026-05-08", null);
        add(active, "ir:kt-3q", "IR", "KT", "케이티 2026년 3분기 실적발표", "2026-11-07", null);
        add(active, "dart:skt-q3", "DART", "SKT", "분기보고서 (2026.09)", "2026-11-16", null);
        add(active, "prelim:skt", "PRELIM", "SKT", "연결재무제표기준영업(잠정)실적", "2026-11-05", null);
    }

    @Test
    void 조건이_없으면_활성_판의_문서를_발행일_최신순으로_돌려준다() {
        List<DocumentListItem> items = service.list(null, null, null);

        assertThat(items).extracting(i -> i.doc().kind()).containsExactly("dart", "ir", "prelim", "ir");
        assertThat(items).allSatisfy(i -> assertThat(i.why()).isEmpty());
        assertThat(items.getFirst().doc().publisher()).isEqualTo("DART 전자공시");
        assertThat(items.getFirst().doc().uploaded()).isFalse();
    }

    @Test
    void 요약이_있는_문서는_가장_최근_요약과_그_버전을_함께_돌려준다() {
        for (String version : List.of("s1", "s2")) {
            registrar.register(jobId, List.of(new PublicDocument("dart:skt-q3", "dart:skt-q3@f1", "SKT", "DART",
                    "분기보고서 (2026.09)", LocalDate.parse("2026-11-16"), null, null, "요약 " + version, version)));
        }

        assertThat(service.list(List.of("dart"), null, null)).extracting(i -> ((DocumentResponse) i.doc()).summary()).containsExactly("요약 s2");
        assertThat(service.list(List.of("dart"), null, null)).extracting(i -> ((DocumentResponse) i.doc()).summaryVersion()).containsExactly("s2");
        assertThat(service.list(List.of("ir"), null, null)).extracting(i -> ((DocumentResponse) i.doc()).summary()).containsOnlyNulls();
        assertThat(service.list(List.of("ir"), null, null)).extracting(i -> ((DocumentResponse) i.doc()).summaryVersion()).containsOnlyNulls();
    }

    @Test
    void 종류와_회사로_좁힌다() {
        assertThat(titles(List.of("ir", "ar"), null, null))
                .containsExactly("케이티 2026년 3분기 실적발표", "SK텔레콤 2026년 1분기 실적발표");
        assertThat(titles(List.of("IR"), "skt", null)).containsExactly("SK텔레콤 2026년 1분기 실적발표");
        assertThat(titles(List.of("news"), null, null)).isEmpty();
    }

    @Test
    void 검색어의_회사로_거르고_제목에_맞은_낱말이_많은_순이다() {
        List<DocumentListItem> items = service.list(null, null, "SK텔레콤 1분기 실적");

        assertThat(items).extracting(i -> i.doc().title())
                .containsExactly("SK텔레콤 2026년 1분기 실적발표", "연결재무제표기준영업(잠정)실적");
        assertThat(items.getFirst().why()).isEqualTo("회사 SKT · 제목: 1분기 · 제목: 실적");
        assertThat(titles(null, null, "KT")).containsExactly("케이티 2026년 3분기 실적발표");
        assertThat(titles(null, null, "SKT 감가상각비")).isEmpty();
    }

    @Test
    void 다른_판의_문서와_정정으로_대체된_문서는_나오지_않는다() {
        add(active, "dart:old", "DART", "SKT", "정정 전 보고서", "2026-08-13", "2026-09-01");
        add(active, "dart:later", "DART", "SKT", "나중에 대체될 보고서", "2026-08-13", "2027-01-01");
        jdbc.update("update app.data_version set is_active = false where id = ?", active);
        Long next = dataVersion();
        assertThat(titles(null, null, null)).isEmpty();

        jdbc.update("update app.data_version set is_active = false where id = ?", next);
        jdbc.update("update app.data_version set is_active = true where id = ?", active);
        assertThat(titles(List.of("dart"), null, null)).containsExactly("분기보고서 (2026.09)", "나중에 대체될 보고서");
    }

    @Test
    void 적재된_판이_없으면_빈_목록이다() {
        jdbc.update("update app.data_version set is_active = false");

        assertThat(service.list(null, null, null)).isEmpty();
    }

    @Test
    void 업로드_문서와_모르는_종류는_C001이다() {
        for (String kind : List.of("internal", "blog")) {
            assertThatThrownBy(() -> service.list(List.of("ir", kind), null, null))
                    .isInstanceOfSatisfying(BusinessException.class,
                            e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT));
        }
    }

    private List<String> titles(List<String> kinds, String company, String q) {
        return service.list(kinds, company, q).stream().map(i -> i.doc().title()).toList();
    }

    private Long job() {
        return jdbc.queryForObject("insert into app.job (job_type, status) values ('DATA_SYNC', 'SUCCEEDED') returning id", Long.class);
    }

    /** 활성 판을 하나 만든다. */
    private Long dataVersion() {
        Long runId = jdbc.queryForObject(
                "insert into app.data_sync_run (source, job_id) values ('dart_xbrl', ?) returning id", Long.class, job());
        return dataVersionRepository.saveAndFlush(DataVersion.activeOf(runId, "duckdb/x.duckdb", null)).getId();
    }

    /** 공용 문서를 등록하고 판에 넣는다. */
    private void add(Long dataVersionId, String key, String type, String company, String title, String published, String validTo) {
        LocalDate until = validTo == null ? null : LocalDate.parse(validTo);
        Long versionId = registrar.register(jobId, List.of(new PublicDocument(
                key, key + "@f1", company, type, title, LocalDate.parse(published), until, null, null, null))).getFirst().documentVersionId();
        versionRepository.flush();
        jdbc.update("insert into app.data_version_document (data_version_id, document_version_id, valid_to) values (?, ?, ?)",
                dataVersionId, versionId, until);
    }
}
