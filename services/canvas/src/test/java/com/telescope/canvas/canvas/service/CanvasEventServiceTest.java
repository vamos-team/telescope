package com.telescope.canvas.canvas.service;

import com.telescope.canvas.CanvasApplication;
import org.springframework.test.context.ContextConfiguration;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.canvas.canvas.dto.CanvasCreateRequest;
import com.telescope.canvas.canvas.dto.CanvasDetailResponse;
import com.telescope.canvas.canvas.dto.CanvasEventsRequest;
import com.telescope.canvas.canvas.dto.CanvasEventsResponse;
import com.telescope.canvas.canvas.dto.ShareMember;
import com.telescope.canvas.canvas.dto.TextConflict;
import com.telescope.canvas.canvas.entity.CanvasEvent;
import com.telescope.canvas.canvas.entity.CanvasRole;
import com.telescope.canvas.canvas.entity.CardKind;
import com.telescope.canvas.canvas.repository.CanvasEventRepository;
import com.telescope.canvas.canvas.repository.CanvasMappingRepository;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.web.RequestSource;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.event.ApplicationEvents;
import org.springframework.test.context.event.RecordApplicationEvents;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import static com.telescope.canvas.canvas.service.CanvasTestSupport.batch;
import static com.telescope.canvas.canvas.service.CanvasTestSupport.event;
import static com.telescope.canvas.canvas.service.CanvasTestSupport.ids;
import static com.telescope.canvas.canvas.service.CanvasTestSupport.user;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

/**
 * 이벤트 묶음 저장 규칙을 실제로 커밋되는 상태에서 확인한다(테스트 전체 트랜잭션 끔).
 * 규칙: {@code docs/backend/api-spec.md} 5장, 결정 이유: {@code docs/backend/canvas.md}.
 */
@DataJpaTest
@ContextConfiguration(classes = CanvasApplication.class)
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, CanvasService.class, CanvasEventService.class,
        CanvasAccessService.class, CanvasPeople.class, StubUserDirectory.class, CanvasEventServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
@RecordApplicationEvents
class CanvasEventServiceTest {

    @TestConfiguration
    static class TestBeans {
        @Bean
        Clock clock() {
            return Clock.fixed(Instant.parse("2026-11-26T00:00:00Z"), ZoneId.of("Asia/Seoul"));
        }
    }

    @Autowired CanvasService canvasService;
    @Autowired CanvasEventService eventService;
    @Autowired CanvasEventRepository eventRepository;
    @Autowired CanvasMappingRepository mappingRepository;
    @Autowired JdbcTemplate jdbc;
    @Autowired ApplicationEvents published;

    Long owner;
    Long editor;
    Long viewer;
    Long stranger;
    Long canvasId;

    @BeforeEach
    void setUp() {
        owner = user(jdbc);
        editor = user(jdbc);
        viewer = user(jdbc);
        stranger = user(jdbc);
        canvasId = canvasService.create(owner, new CanvasCreateRequest("예산 검토", "2026년 1분기", List.of())).id();
        canvasService.replaceShares(canvasId, owner, List.of(
                new ShareMember(editor, CanvasRole.EDIT), new ShareMember(viewer, CanvasRole.VIEW)));
    }

    @Test
    void 한_사람이_카드를_옮기는_동안_다른_사람이_카드_메모를_고쳐도_둘_다_반영된다() {
        UUID card = addTable(owner);

        eventService.apply(canvasId, owner, batch(event("move_card", "cardId", card, "x", 300, "y", 120)));
        eventService.apply(canvasId, editor, batch(
                event("set_card_memo", "cardId", card, "text", "감가상각비 추이 확인", "baseVersion", 0)));

        Map<String, Object> view = cardView(owner, card);
        assertThat(view.get("x")).isEqualTo(300.0);
        assertThat(view.get("y")).isEqualTo(120.0);
        assertThat(view.get("memo")).isEqualTo("감가상각비 추이 확인");
        assertThat(view.get("memoVersion")).isEqualTo(1);
    }

    @Test
    void 같은_글을_오래된_기준_버전으로_고치면_409_K003과_현재_글을_돌려주고_묶음_전체를_반영하지_않는다() {
        UUID card = addTable(owner);
        // 같은 사람이 두 창에서 고친 경우(남의 메모는 403이라 충돌까지 가지 않음)
        eventService.apply(canvasId, owner, batch(
                event("set_card_memo", "cardId", card, "text", "먼저 고친 글", "baseVersion", 0)));
        long seqBefore = lastSeq();

        CanvasEventsRequest late = batch(
                event("move_card", "cardId", card, "x", 999, "y", 999),
                event("set_card_memo", "cardId", card, "text", "늦게 고친 글", "baseVersion", 0));

        assertThatThrownBy(() -> eventService.apply(canvasId, owner, late))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CANVAS_TEXT_CONFLICT);
                    assertThat(e.getData()).isEqualTo(new TextConflict(card, "memo", "먼저 고친 글", 1));
                });
        Map<String, Object> view = cardView(owner, card);
        assertThat(view.get("memo")).isEqualTo("먼저 고친 글");
        assertThat(view.get("x")).isEqualTo(0.0);  // 같은 묶음의 이동도 반영되지 않음
        assertThat(lastSeq()).isEqualTo(seqBefore);
    }

    @Test
    void 메모_카드_본문과_선_메모도_버전으로_충돌을_막는다() {
        UUID memo = UUID.randomUUID();
        UUID table = addTable(owner);
        UUID link = UUID.randomUUID();
        CanvasEventsResponse created = eventService.apply(canvasId, owner, batch(
                event("add_memo", "cardId", memo, "text", "초안 지시"),
                event("add_link", "linkId", link, "source", table, "target", memo)));
        assertThat(created.textVersions().get(memo.toString()).text()).isEqualTo(1);

        eventService.apply(canvasId, owner, batch(
                event("edit_memo", "cardId", memo, "text", "고친 지시", "baseVersion", 1),
                event("set_link_memo", "linkId", link, "text", "이 근거로 설명", "baseVersion", 0)));

        assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(
                event("edit_memo", "cardId", memo, "text", "다른 지시", "baseVersion", 1))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_TEXT_CONFLICT);
        assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(
                event("set_link_memo", "linkId", link, "text", "다른 설명", "baseVersion", 0))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_TEXT_CONFLICT);
    }

    @Test
    void 같은_requestId를_다시_보내면_저장하지_않고_처음_응답을_돌려준다() {
        UUID card = addTable(owner);
        CanvasEventsRequest request = batch(event("move_card", "cardId", card, "x", 10, "y", 10));

        CanvasEventsResponse first = eventService.apply(canvasId, owner, request);
        int eventsAfterFirst = events().size();
        CanvasEventsResponse retry = eventService.apply(canvasId, owner, request);

        assertThat(retry).isEqualTo(first);
        assertThat(events()).hasSize(eventsAfterFirst);
    }

    @Test
    void 보기_권한은_쓰기가_막히고_권한이_없으면_보기도_막힌다() {
        UUID card = addTable(owner);

        assertThatThrownBy(() -> eventService.apply(canvasId, viewer,
                batch(event("move_card", "cardId", card, "x", 1, "y", 1))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> eventService.apply(canvasId, stranger,
                batch(event("move_card", "cardId", card, "x", 1, "y", 1))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> canvasService.open(canvasId, stranger))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThat(canvasService.open(canvasId, viewer).meta().myRole()).isEqualTo(CanvasRole.VIEW);
    }

    @Test
    void 한_묶음_안의_이동은_카드별_마지막_위치만_저장한다() {
        UUID card = addTable(owner);
        int before = events().size();

        eventService.apply(canvasId, owner, batch(
                event("move_card", "cardId", card, "x", 1, "y", 1),
                event("move_card", "cardId", card, "x", 2, "y", 2),
                event("move_card", "cardId", card, "x", 3, "y", 3)));

        assertThat(events()).hasSize(before + 1);
        assertThat(cardView(owner, card).get("x")).isEqualTo(3.0);
    }

    @Test
    void 카드를_지우면_닿는_연결과_비교_원본에서도_빠진다() {
        UUID a = addTable(owner);
        UUID b = addTable(owner);
        UUID compare = UUID.randomUUID();
        UUID link = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(
                event("create_compare", "cardId", compare, "sources", ids(a, b)),
                event("add_link", "linkId", link, "source", a, "target", b)));

        eventService.apply(canvasId, owner, batch(event("remove_card", "cardId", a)));

        CanvasDetailResponse opened = canvasService.open(canvasId, owner);
        assertThat(opened.links()).isEmpty();
        assertThat(cardView(owner, compare).get("sources")).isEqualTo(List.of(b.toString()));
        assertThat(opened.warnings()).isEmpty();
    }

    @Test
    void 다른_사람이_이미_지운_카드를_가리키는_수정은_무시하고_기록하지_않는다() {
        UUID card = addTable(owner);
        eventService.apply(canvasId, owner, batch(event("remove_card", "cardId", card)));
        int before = events().size();

        CanvasEventsResponse response = eventService.apply(canvasId, editor, batch(
                event("move_card", "cardId", card, "x", 5, "y", 5),
                event("edit_cell", "cardId", card, "r", 1, "c", 0, "value", 10)));

        assertThat(events()).hasSize(before);
        assertThat(response.lastSeq()).isEqualTo(lastSeq());
    }

    @Test
    void 이벤트_번호는_묶음이_여러_번_와도_1씩_이어진다() {
        UUID card = addTable(owner);
        eventService.apply(canvasId, owner, batch(event("move_card", "cardId", card, "x", 1, "y", 1)));
        eventService.apply(canvasId, editor, batch(event("edit_cell", "cardId", card, "r", 3, "c", 0, "value", 1.5)));

        List<Long> seqs = events().stream().map(CanvasEvent::getSeq).toList();
        for (int i = 0; i < seqs.size(); i++) {
            assertThat(seqs.get(i)).isEqualTo(i + 1L);
        }
        assertThat(lastSeq()).isEqualTo(seqs.size());
    }

    @Test
    void 두_사람이_동시에_보내도_이벤트_번호가_겹치거나_빠지지_않는다() throws Exception {
        UUID card = addTable(owner);
        long start = lastSeq();
        ExecutorService pool = Executors.newFixedThreadPool(2);
        List<Callable<Void>> tasks = new ArrayList<>();
        for (Long who : List.of(owner, editor)) {
            tasks.add(() -> {
                for (int i = 0; i < 10; i++) {
                    eventService.apply(canvasId, who, batch(event("move_card", "cardId", card, "x", i, "y", i)));
                }
                return null;
            });
        }
        for (Future<Void> f : pool.invokeAll(tasks)) {
            f.get();
        }
        pool.shutdown();

        List<Long> seqs = events().stream().map(CanvasEvent::getSeq).filter(s -> s > start).toList();
        assertThat(seqs).hasSize(20).doesNotHaveDuplicates();
        assertThat(seqs.get(seqs.size() - 1)).isEqualTo(start + 20);
    }

    @Test
    void 다시_열면_저장된_카드_연결_수정값이_그대로_복원된다() {
        UUID table = addTable(owner);
        UUID doc = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(
                event("add_doc", "cardId", doc, "docId", "news-12", "x", 40, "y", 50),
                event("edit_cell", "cardId", table, "r", 3, "c", 0, "value", 123.4),
                event("add_link", "linkId", UUID.randomUUID(), "source", table, "target", doc)));

        CanvasDetailResponse opened = canvasService.open(canvasId, editor);

        assertThat(opened.cards()).hasSize(2);
        assertThat(opened.links()).hasSize(1);
        assertThat(opened.lastSeq()).isEqualTo(lastSeq());
        assertThat(cardView(editor, table).get("edits")).isEqualTo(Map.of("3,0", 123.4));
        assertThat(cardView(editor, doc).get("docId")).isEqualTo("news-12");
    }

    @Test
    void 저장된_묶음은_커밋_후_전달용_알림을_발행한다() {
        UUID card = addTable(owner);
        published.clear();

        eventService.apply(canvasId, owner, batch(event("move_card", "cardId", card, "x", 7, "y", 7)));

        List<CanvasEventsCommitted> sent = published.stream(CanvasEventsCommitted.class).toList();
        assertThat(sent).hasSize(1);
        assertThat(sent.get(0).firstSeq()).isEqualTo(sent.get(0).lastSeq()).isEqualTo(lastSeq());
        assertThat(sent.get(0).author().id()).isEqualTo(owner);
    }

    @Test
    void 모르는_이벤트나_빠진_필드는_400으로_거절한다() {
        assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(event("fly_card", "cardId", UUID.randomUUID()))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(event("add_card", "cardId", UUID.randomUUID()))))
                .hasMessageContaining("events[0].");
    }

    @Test
    void 선_메모는_마지막으로_고친_사람을_작성자로_남기고_지우면_비운다() {
        UUID a = addTable(owner);
        UUID b = addTable(owner);
        UUID link = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_link", "linkId", link, "source", a, "target", b)));

        eventService.apply(canvasId, editor, batch(event("set_link_memo", "linkId", link, "text", "표 감소를 설명", "baseVersion", 0)));
        var written = canvasService.open(canvasId, owner).links().getFirst();
        assertThat(written.memo()).isEqualTo("표 감소를 설명");
        assertThat(written.memoVersion()).isEqualTo(1);
        assertThat(written.memoBy().id()).isEqualTo(editor);

        eventService.apply(canvasId, editor, batch(event("set_link_memo", "linkId", link, "text", "", "baseVersion", 1)));
        var cleared = canvasService.open(canvasId, owner).links().getFirst();
        assertThat(cleared.memo()).isNull();
        assertThat(cleared.memoBy()).isNull();
    }

    @Test
    void 메모는_단_사람만_고치고_지우며_소유자도_예외가_아니다() {
        UUID memo = UUID.randomUUID();
        UUID table = addTable(owner);
        UUID link = UUID.randomUUID();
        eventService.apply(canvasId, editor, batch(
                event("add_memo", "cardId", memo, "text", "편집자 메모"),
                event("add_link", "linkId", link, "source", memo, "target", table),
                event("set_link_memo", "linkId", link, "text", "편집자 선 메모", "baseVersion", 0),
                event("set_card_memo", "cardId", table, "text", "편집자 카드 메모", "baseVersion", 0)));
        long seqBefore = lastSeq();

        for (Map<String, Object> e : List.of(
                event("edit_memo", "cardId", memo, "text", "소유자가 고침", "baseVersion", 1),
                event("set_link_memo", "linkId", link, "text", "소유자가 고침", "baseVersion", 1),
                event("set_card_memo", "cardId", table, "text", "소유자가 고침", "baseVersion", 1),
                event("remove_link", "linkId", link),
                event("remove_card", "cardId", memo),
                event("remove_card", "cardId", table))) {  // 남의 카드 메모·선 메모가 같이 사라지므로
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(e)))
                    .extracting(x -> ((BusinessException) x).getErrorCode()).isEqualTo(ErrorCode.CANVAS_MEMO_NOT_MINE);
        }
        assertThat(lastSeq()).isEqualTo(seqBefore);
        assertThat(cardView(owner, table).get("memoBy")).extracting("id").isEqualTo(editor);

        eventService.apply(canvasId, editor, batch(event("edit_memo", "cardId", memo, "text", "내가 고침", "baseVersion", 1)));
        assertThat(cardView(owner, memo).get("text")).isEqualTo("내가 고침");
    }

    @Test
    void 전체_지우기는_남의_메모까지_카드와_연결을_모두_지운다() {
        UUID memo = UUID.randomUUID();
        UUID table = addTable(owner);
        eventService.apply(canvasId, editor, batch(
                event("add_memo", "cardId", memo, "text", "편집자 메모"),
                event("add_link", "linkId", UUID.randomUUID(), "source", memo, "target", table)));

        eventService.apply(canvasId, owner, batch(event("clear_cards")));

        CanvasDetailResponse opened = canvasService.open(canvasId, owner);
        assertThat(opened.cards()).isEmpty();
        assertThat(opened.links()).isEmpty();
        long seq = lastSeq();
        eventService.apply(canvasId, owner, batch(event("clear_cards")));  // 지울 것이 없으면 기록하지 않음
        assertThat(lastSeq()).isEqualTo(seq);
    }

    @Test
    void 연결은_관계_종류_없이_만들고_예전_화면이_보낸_rel은_무시한다() {
        UUID a = addTable(owner);
        UUID b = addTable(owner);

        eventService.apply(canvasId, owner, batch(event("add_link", "linkId", UUID.randomUUID(), "source", a, "target", b, "rel", "근거")));

        assertThat(canvasService.open(canvasId, owner).links()).hasSize(1);
    }

    @Test
    void 메모_카드는_memo_종류이고_카드_메모를_붙일_수_없다() {
        UUID memo = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_memo", "cardId", memo, "text", "확인할 것", "author", "무시됨")));

        Map<String, Object> view = cardView(owner, memo);
        assertThat(view.get("kind")).isEqualTo(CardKind.MEMO);
        assertThat(view.get("text")).isEqualTo("확인할 것");
        assertThat(view).doesNotContainKey("memo");
        assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(
                event("set_card_memo", "cardId", memo, "text", "x", "baseVersion", 0))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
    }

    @Test
    void 시각화_카드는_create_compare_view_chart로_원본_표에서_바로_만든다() {
        UUID a = addTable(owner);
        UUID b = addTable(owner);
        UUID chart = UUID.randomUUID();

        eventService.apply(canvasId, owner, batch(
                event("create_compare", "cardId", chart, "sources", ids(a, b, UUID.randomUUID()), "view", "chart")));

        Map<String, Object> view = cardView(owner, chart);
        assertThat(view.get("kind")).isEqualTo(CardKind.CHART);
        assertThat(view.get("sources")).isEqualTo(List.of(a.toString(), b.toString()));  // 없는 원본은 빼고 저장
        assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(
                event("create_compare", "cardId", UUID.randomUUID(), "sources", ids(a), "view", "pie"))))
                .hasMessageContaining("view");
    }

    @Test
    void 비교_카드를_지워도_시각화_카드는_남고_원본_표를_지우면_시각화_원본에서도_빠진다() {
        UUID a = addTable(owner);
        UUID b = addTable(owner);
        UUID compare = UUID.randomUUID();
        UUID chart = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(
                event("create_compare", "cardId", compare, "sources", ids(a, b)),
                event("create_compare", "cardId", chart, "sources", ids(a, b), "view", "chart")));

        eventService.apply(canvasId, owner, batch(event("remove_card", "cardId", compare)));
        assertThat(cardView(owner, chart).get("sources")).isEqualTo(List.of(a.toString(), b.toString()));

        eventService.apply(canvasId, owner, batch(event("remove_card", "cardId", a)));
        assertThat(cardView(owner, chart).get("sources")).isEqualTo(List.of(b.toString()));
        assertThat(canvasService.open(canvasId, owner).warnings()).isEmpty();
    }

    @Test
    void 예전_이벤트_이름은_더_받지_않는다() {
        UUID a = addTable(owner);
        for (String old : List.of("add_prompt", "edit_prompt", "set_card_prompt", "set_link_prompt", "set_link", "add_chart")) {
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(event(old, "cardId", a))))
                    .hasMessageContaining("알 수 없는 이벤트입니다: " + old);
        }
    }

    @Test
    void 분기_변경은_이벤트_묶음으로_보낼_수_없다() {  // #616: 소유자 전용 API를 거치지 않고 바꾸지 못하게
        assertThatThrownBy(() -> eventService.apply(canvasId, owner,
                batch(event("set_quarter", "from", "2026년 1분기", "to", "2026년 2분기"))))
                .hasMessageContaining("알 수 없는 이벤트입니다: set_quarter");
        assertThat(canvasService.open(canvasId, owner).meta().quarter()).isEqualTo("2026년 1분기");
    }

    @Test
    void 이름_변경은_이벤트_묶음으로_보낼_수_없다() {  // #930: 이름 길이 검사와 정리를 거치지 않고 기록되지 못하게
        String before = canvasService.open(canvasId, owner).meta().name();
        assertThatThrownBy(() -> eventService.apply(canvasId, owner,
                batch(event("set_name", "from", before, "to", "몰래 바꾼 이름"))))
                .hasMessageContaining("알 수 없는 이벤트입니다: set_name");
        assertThat(canvasService.open(canvasId, owner).meta().name()).isEqualTo(before);
    }

    @Test
    void 대응_취소는_대응_기록을_지우고_지울_것이_없으면_기록하지_않는다() {
        eventService.apply(canvasId, owner, batch(event("confirm_mapping", "conceptId", "da", "company", "SKT",
                "cells", List.of("t:1"), "accepted", true)));
        assertThat(mappingRepository.findByCanvasIdAndConceptIdAndCompany(canvasId, "da", "SKT")).isPresent();

        Map<String, Object> cancel = new java.util.LinkedHashMap<>();
        cancel.put("type", "confirm_mapping");
        cancel.put("conceptId", "da");
        cancel.put("company", "SKT");
        cancel.put("accepted", null);
        eventService.apply(canvasId, owner, batch(cancel));
        assertThat(mappingRepository.findByCanvasIdAndConceptIdAndCompany(canvasId, "da", "SKT")).isEmpty();

        int before = events().size();
        eventService.apply(canvasId, owner, batch(new java.util.LinkedHashMap<>(cancel)));
        assertThat(events()).hasSize(before);
    }

    // ---- 보낸 곳(#561) ----

    @Test
    void stela가_보낸_묶음은_이벤트_요청_기록_활동_로그_중계에_stela로_남는다() {
        UUID card = UUID.randomUUID();
        CanvasEventsRequest request = batch(event("add_memo", "cardId", card, "text", "에이전트가 남김"));

        eventService.apply(canvasId, editor, request, RequestSource.STELA);

        assertThat(events()).last().extracting(CanvasEvent::getSource).isEqualTo("stela");
        assertThat(jdbc.queryForObject("select source from canvas_request where canvas_id = ? and request_id = ?",
                String.class, canvasId, request.requestId())).isEqualTo("stela");
        assertThat(canvasService.activities(canvasId, owner)).first()
                .satisfies(a -> assertThat(a.source()).isEqualTo("stela"));
        assertThat(published.stream(CanvasEventsCommitted.class)).last()
                .satisfies(c -> assertThat(c.source()).isEqualTo("stela"));

        // 같은 requestId를 다른 곳에서 다시 보내도 처음 기록을 쓰고 새로 저장하지 않는다
        int before = events().size();
        eventService.apply(canvasId, editor, request, RequestSource.WEB);
        assertThat(events()).hasSize(before);
        assertThat(events()).last().extracting(CanvasEvent::getSource).isEqualTo("stela");
    }

    @Test
    void 출처를_주지_않은_기존_호출은_web이다() {
        addTable(owner);
        canvasService.replaceShares(canvasId, owner, List.of(new ShareMember(editor, CanvasRole.VIEW)));

        assertThat(events()).extracting(CanvasEvent::getSource).containsOnly("web");
        assertThat(canvasService.activities(canvasId, owner)).extracting(a -> a.source()).containsOnly("web");
    }

    @Test
    void stela가_바꾼_공유는_set_share_이벤트_활동_로그_중계에_stela로_남는다() {
        canvasService.replaceShares(canvasId, owner, List.of(new ShareMember(editor, CanvasRole.VIEW)), RequestSource.STELA);

        assertThat(events()).last().satisfies(e -> {
            assertThat(e.getType()).isEqualTo("set_share");
            assertThat(e.getSource()).isEqualTo("stela");
        });
        assertThat(canvasService.activities(canvasId, owner)).first().satisfies(a -> {
            assertThat(a.text()).isEqualTo("공유 권한을 바꿈");
            assertThat(a.source()).isEqualTo("stela");
        });
        assertThat(published.stream(CanvasEventsCommitted.class)).last()
                .satisfies(c -> assertThat(c.source()).isEqualTo("stela"));
    }

    @Test
    void stela가_바꾼_분기는_set_quarter_이벤트_활동_로그_중계에_stela로_남는다() {  // #616
        canvasService.changeQuarter(canvasId, owner, "2026년 3분기", RequestSource.STELA);

        assertThat(events()).last().satisfies(e -> {
            assertThat(e.getType()).isEqualTo("set_quarter");
            assertThat(e.getSource()).isEqualTo("stela");
        });
        assertThat(canvasService.activities(canvasId, owner)).first().satisfies(a -> {
            assertThat(a.text()).isEqualTo("기준 시점을 바꿈");
            assertThat(a.source()).isEqualTo("stela");
        });
        assertThat(published.stream(CanvasEventsCommitted.class)).last()
                .satisfies(c -> assertThat(c.source()).isEqualTo("stela"));
    }

    @Test
    void stela가_바꾼_이름은_set_name_이벤트_활동_로그_중계에_stela로_남는다() {  // #930
        canvasService.rename(canvasId, owner, "stela가 바꾼 이름", RequestSource.STELA);

        assertThat(events()).last().satisfies(e -> {
            assertThat(e.getType()).isEqualTo("set_name");
            assertThat(e.getSource()).isEqualTo("stela");
        });
        assertThat(canvasService.activities(canvasId, owner)).first().satisfies(a -> {
            assertThat(a.text()).isEqualTo("이름을 바꿈");
            assertThat(a.source()).isEqualTo("stela");
        });
        assertThat(published.stream(CanvasEventsCommitted.class)).last()
                .satisfies(c -> assertThat(c.source()).isEqualTo("stela"));
    }

    // ---- 카드를 만든 경로(#571) ----

    @Test
    void stela가_만든_카드는_열기와_분석용_상태에_만든_곳이_stela로_보인다() {
        UUID doc = UUID.randomUUID();
        UUID memo = UUID.randomUUID();
        eventService.apply(canvasId, editor, batch(event("add_doc", "cardId", doc, "docId", "30"),
                event("add_memo", "cardId", memo, "text", "에이전트가 남김")), RequestSource.STELA);

        assertThat(cardView(owner, doc)).containsEntry("createdSource", "stela").containsEntry("cardPlanRunId", null);
        assertThat(cardView(owner, memo)).containsEntry("createdSource", "stela");
        assertThat(canvasService.snapshot(canvasId, owner).cards())
                .allSatisfy(c -> assertThat(c).containsEntry("createdSource", "stela"));
    }

    @Test
    void 카드_구성으로_놓은_카드는_실행_번호가_남고_카드를_고쳐도_유지된다() {
        UUID t1 = UUID.randomUUID();
        UUID t2 = UUID.randomUUID();
        UUID compare = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(
                event("add_card", "cardId", t1, "tableId", "SKT_2026Q1_is", "rows", List.of(3), "cols", List.of(0),
                        "cardPlanRunId", 7),
                event("add_card", "cardId", t2, "tableId", "SKT_2025Q1_is", "rows", List.of(3), "cols", List.of(0),
                        "cardPlanRunId", 7L),
                event("create_compare", "cardId", compare, "sources", ids(t1, t2), "cardPlanRunId", 7)));
        UUID manual = addTable(owner);

        eventService.apply(canvasId, owner, batch(event("add_rows", "cardId", t1, "rows", List.of(5)),
                event("edit_cell", "cardId", t1, "r", 3, "c", 0, "value", 1)));

        for (UUID id : List.of(t1, t2, compare)) {
            assertThat(((Number) cardView(owner, id).get("cardPlanRunId")).longValue()).isEqualTo(7L);
            assertThat(cardView(owner, id)).containsEntry("createdSource", "web");
        }
        assertThat(cardView(owner, t1).get("rows")).isEqualTo(List.of(3, 5));
        assertThat(cardView(owner, manual)).containsEntry("cardPlanRunId", null).containsEntry("createdSource", "web");
        // 다른 사람 화면에는 이벤트 그대로(실행 번호 포함) 전달된다
        assertThat(published.stream(CanvasEventsCommitted.class))
                .anySatisfy(c -> assertThat(c.events()).first().satisfies(e ->
                        assertThat(e).containsEntry("cardPlanRunId", 7)));
    }

    @Test
    void 카드_구성_실행_번호는_1_이상의_정수만_받는다() {
        for (Object bad : List.of(0, -1, "7", 1.5, true)) {
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(event("add_dash", "cardId", UUID.randomUUID(),
                    "panel", "kpis", "cardPlanRunId", bad))))
                    .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        }
        UUID ok = UUID.randomUUID();
        Map<String, Object> e = event("add_dash", "cardId", ok, "panel", "kpis");
        e.put("cardPlanRunId", null);
        eventService.apply(canvasId, owner, batch(e));
        assertThat(cardView(owner, ok)).containsEntry("cardPlanRunId", null);
    }

    @Test
    void 만든_경로가_없는_예전_카드는_web과_실행_번호_없음으로_보인다() {
        UUID id = addTable(owner);
        jdbc.update("update canvas_card set props = cast(? as jsonb) where id = ?",
                "{\"tableId\":\"SKT_2026Q1_is\",\"rows\":[3,5],\"cols\":[0,1],\"vcol\":0,\"edits\":{},\"sort\":null}", id);

        assertThat(cardView(owner, id)).containsEntry("createdSource", "web").containsEntry("cardPlanRunId", null);
    }

    // ---- AI 요약 카드(#630) ----

    @Test
    void stela가_놓은_정리_카드는_실행_번호와_첫_주장을_담고_만든_곳이_stela로_남는다() {
        UUID table = addTable(owner);
        UUID summary = UUID.randomUUID();
        CanvasEventsResponse response = eventService.apply(canvasId, editor, batch(
                event("add_summary", "cardId", summary, "summaryRunId", 31, "text", "  SKT 감가상각비가 줄었다  ",
                        "x", 880, "y", 120),
                event("add_link", "linkId", UUID.randomUUID(), "source", table, "target", summary)),
                RequestSource.STELA);

        Map<String, Object> view = cardView(viewer, summary);
        assertThat(view.get("kind")).isEqualTo(CardKind.SUMMARY);
        assertThat(((Number) view.get("summaryRunId")).longValue()).isEqualTo(31L);
        assertThat(view).containsEntry("text", "SKT 감가상각비가 줄었다").containsEntry("createdSource", "stela")
                .containsEntry("x", 880.0).doesNotContainKey("textVersion");  // 메모 본문 경로(버전·작성자 제한)가 아니다
        assertThat(response.textVersions()).doesNotContainKey(summary.toString());
        assertThat(canvasService.snapshot(canvasId, owner).cards()).anySatisfy(c ->
                assertThat(c).containsEntry("id", summary).containsEntry("text", "SKT 감가상각비가 줄었다"));
        assertThat(canvasService.activities(canvasId, owner)).extracting(a -> a.text()).contains("AI 요약을 만듦");
    }

    @Test
    void 다시_생성은_같은_카드의_실행_번호와_글만_바꾸고_위치와_만든_곳은_그대로다() {
        UUID summary = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_summary", "cardId", summary, "summaryRunId", 31,
                "text", "처음 정리", "x", 5, "y", 6)), RequestSource.STELA);

        CanvasEventsResponse response = eventService.apply(canvasId, editor, batch(
                event("update_summary", "cardId", summary, "summaryRunId", 32, "text", "다시 만든 정리")));

        assertThat(response.firstChangedLayer()).isNull();  // AI가 쓴 글이라 검토 컨텍스트에 영향이 없다
        Map<String, Object> view = cardView(owner, summary);
        assertThat(((Number) view.get("summaryRunId")).longValue()).isEqualTo(32L);
        assertThat(view).containsEntry("text", "다시 만든 정리").containsEntry("createdSource", "stela")
                .containsEntry("x", 5.0).containsEntry("y", 6.0);
        assertThat(events()).last().extracting(CanvasEvent::getType).isEqualTo("update_summary");
        assertThat(canvasService.activities(canvasId, owner)).first()
                .satisfies(a -> assertThat(a.text()).isEqualTo("AI 요약을 다시 만듦"));
    }

    @Test
    void 정리_카드_글은_상한을_넘으면_잘라_저장하고_비면_거절한다() {
        UUID summary = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_summary", "cardId", summary, "summaryRunId", 31,
                "text", "가".repeat(CanvasEventService.SUMMARY_TEXT_MAX) + "넘친 글")));
        assertThat(cardView(owner, summary).get("text")).isEqualTo("가".repeat(CanvasEventService.SUMMARY_TEXT_MAX));
        // 이벤트 기록과 다른 화면에 보내는 메시지에도 자른 글이 간다
        assertThat(events()).last().satisfies(e -> assertThat(e.getPayload()).doesNotContain("넘친 글"));
        assertThat(published.stream(CanvasEventsCommitted.class)).last().satisfies(c ->
                assertThat(c.events()).first().satisfies(e -> assertThat(e).containsEntry("text",
                        "가".repeat(CanvasEventService.SUMMARY_TEXT_MAX))));

        for (Map<String, Object> bad : List.of(
                event("add_summary", "cardId", UUID.randomUUID(), "summaryRunId", 31, "text", "   "),
                event("add_summary", "cardId", UUID.randomUUID(), "summaryRunId", 31),
                event("add_summary", "cardId", UUID.randomUUID(), "text", "실행 번호 없음"),
                event("add_summary", "cardId", UUID.randomUUID(), "summaryRunId", 0, "text", "0"),
                event("add_summary", "cardId", UUID.randomUUID(), "summaryRunId", "31", "text", "문자열"),
                event("add_summary", "cardId", UUID.randomUUID(), "summaryRunId", 1.5, "text", "소수"),
                event("update_summary", "cardId", summary, "summaryRunId", 32, "text", " "),
                event("update_summary", "cardId", addTable(owner), "summaryRunId", 32, "text", "표 카드"))) {
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(bad)))
                    .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        }
        assertThatThrownBy(() -> eventService.apply(canvasId, viewer, batch(
                event("update_summary", "cardId", summary, "summaryRunId", 32, "text", "보기 권한"))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
    }

    @Test
    void 정리_카드에_닿은_선에는_메모를_달_수_없고_빈_값으로_지우기는_받는다() {
        UUID table = addTable(owner);
        UUID summary = UUID.randomUUID();
        UUID evidence = UUID.randomUUID();
        UUID plain = UUID.randomUUID();
        UUID other = addTable(owner);
        eventService.apply(canvasId, owner, batch(
                event("add_summary", "cardId", summary, "summaryRunId", 31, "text", "정리"),
                event("add_link", "linkId", evidence, "source", table, "target", summary),
                event("add_link", "linkId", plain, "source", table, "target", other)));
        int before = events().size();

        // 어느 쪽 끝이 정리 카드여도(stella처럼 화면을 거치지 않은 요청도) 묶음 전체를 400으로 거절한다
        assertThatThrownBy(() -> eventService.apply(canvasId, editor, batch(
                event("set_link_memo", "linkId", plain, "text", "같은 묶음의 다른 선", "baseVersion", 0),
                event("set_link_memo", "linkId", evidence, "text", "근거 선 메모", "baseVersion", 0))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        assertThat(events()).hasSize(before);

        // 빈 값은 지우기라 받는다(이 규칙 전에 달린 메모를 지울 수 있게)
        eventService.apply(canvasId, owner, batch(event("set_link_memo", "linkId", evidence, "text", "", "baseVersion", 0)));
        // 정리 카드가 없는 선은 그대로 메모를 단다
        eventService.apply(canvasId, editor, batch(event("set_link_memo", "linkId", plain, "text", "표끼리", "baseVersion", 0)));
        assertThat(canvasService.open(canvasId, owner).links()).anySatisfy(l -> {
            assertThat(l.id()).isEqualTo(plain);
            assertThat(l.memo()).isEqualTo("표끼리");
        });
    }

    @Test
    void 지워진_정리_카드를_다시_생성하는_이벤트는_무시한다() {
        UUID summary = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(
                event("add_summary", "cardId", summary, "summaryRunId", 31, "text", "정리"),
                event("remove_card", "cardId", summary)));
        int before = events().size();

        eventService.apply(canvasId, editor, batch(
                event("update_summary", "cardId", summary, "summaryRunId", 32, "text", "늦은 다시 생성")));

        assertThat(events()).hasSize(before);
    }

    // ---- 애널리스트 Agent 카드(#657) ----

    @Test
    void 애널리스트_의견_카드는_실행_번호와_제목을_담고_근거_선과_함께_놓인다() {
        UUID doc = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_doc", "cardId", doc, "docId", "17")));
        UUID view = UUID.randomUUID();
        CanvasEventsResponse response = eventService.apply(canvasId, editor, batch(
                event("add_analyst_view", "cardId", view, "analystViewRunId", 7, "text", "  B2B 성장 속 비용 관리 주목  ",
                        "x", 900, "y", 40),
                event("add_link", "linkId", UUID.randomUUID(), "source", doc, "target", view)));

        Map<String, Object> card = cardView(viewer, view);
        assertThat(card.get("kind")).isEqualTo(CardKind.ANALYST_VIEW);
        assertThat(((Number) card.get("analystViewRunId")).longValue()).isEqualTo(7L);
        assertThat(card).containsEntry("text", "B2B 성장 속 비용 관리 주목").containsEntry("createdSource", "web")
                .containsEntry("x", 900.0).doesNotContainKey("textVersion");
        assertThat(response.textVersions()).doesNotContainKey(view.toString());
        assertThat(response.firstChangedLayer()).isEqualTo("L2_workspace");  // 같은 묶음의 add_link만 층을 바꾼다
        assertThat(canvasService.snapshot(canvasId, owner).cards()).anySatisfy(c ->
                assertThat(c).containsEntry("id", view).containsEntry("kind", CardKind.ANALYST_VIEW));
        assertThat(canvasService.activities(canvasId, owner)).extracting(a -> a.text()).contains("애널리스트 Agent 카드를 만듦");
    }

    @Test
    void 애널리스트_의견_다시_생성은_실행_번호와_글만_바꾸고_컨텍스트_층에_영향이_없다() {
        UUID view = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_analyst_view", "cardId", view, "analystViewRunId", 7,
                "text", "처음 의견", "x", 5, "y", 6)));

        CanvasEventsResponse response = eventService.apply(canvasId, editor, batch(
                event("update_analyst_view", "cardId", view, "analystViewRunId", 8, "text", "다시 만든 의견")));

        assertThat(response.firstChangedLayer()).isNull();
        Map<String, Object> card = cardView(owner, view);
        assertThat(((Number) card.get("analystViewRunId")).longValue()).isEqualTo(8L);
        assertThat(card).containsEntry("text", "다시 만든 의견").containsEntry("x", 5.0).containsEntry("y", 6.0);
        assertThat(canvasService.activities(canvasId, owner)).first()
                .satisfies(a -> assertThat(a.text()).isEqualTo("애널리스트 Agent 카드를 다시 만듦"));
    }

    @Test
    void 애널리스트_의견_카드_글은_상한에서_자르고_잘못된_필드와_다른_종류는_거절한다() {
        UUID view = UUID.randomUUID();
        UUID summary = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(
                event("add_analyst_view", "cardId", view, "analystViewRunId", 7,
                        "text", "가".repeat(CanvasEventService.SUMMARY_TEXT_MAX) + "넘친 글"),
                event("add_summary", "cardId", summary, "summaryRunId", 31, "text", "정리")));
        assertThat(cardView(owner, view).get("text")).isEqualTo("가".repeat(CanvasEventService.SUMMARY_TEXT_MAX));

        for (Map<String, Object> bad : List.of(
                event("add_analyst_view", "cardId", UUID.randomUUID(), "analystViewRunId", 7, "text", "   "),
                event("add_analyst_view", "cardId", UUID.randomUUID(), "text", "실행 번호 없음"),
                event("add_analyst_view", "cardId", UUID.randomUUID(), "analystViewRunId", 0, "text", "0"),
                event("add_analyst_view", "cardId", UUID.randomUUID(), "analystViewRunId", "7", "text", "문자열"),
                event("update_analyst_view", "cardId", summary, "analystViewRunId", 8, "text", "정리 카드"),
                event("update_summary", "cardId", view, "summaryRunId", 32, "text", "의견 카드"))) {
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(bad)))
                    .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        }
        assertThatThrownBy(() -> eventService.apply(canvasId, viewer, batch(
                event("update_analyst_view", "cardId", view, "analystViewRunId", 8, "text", "보기 권한"))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
    }

    @Test
    void 애널리스트_의견_카드에_닿은_선에는_메모를_달_수_없고_지운_카드의_다시_생성은_무시한다() {
        UUID table = addTable(owner);
        UUID view = UUID.randomUUID();
        UUID evidence = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(
                event("add_analyst_view", "cardId", view, "analystViewRunId", 7, "text", "의견"),
                event("add_link", "linkId", evidence, "source", table, "target", view)));

        assertThatThrownBy(() -> eventService.apply(canvasId, editor, batch(
                event("set_link_memo", "linkId", evidence, "text", "근거 선 메모", "baseVersion", 0))))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("애널리스트 Agent 카드에 닿은 선에는 메모를 달 수 없습니다");
        eventService.apply(canvasId, owner, batch(event("set_link_memo", "linkId", evidence, "text", "", "baseVersion", 0)));

        eventService.apply(canvasId, owner, batch(event("remove_card", "cardId", view)));
        int before = events().size();
        // 지운 카드면 필드를 확인하지 않고 무시한다(정리 카드와 같은 순서)
        eventService.apply(canvasId, editor, batch(
                event("update_analyst_view", "cardId", view, "analystViewRunId", 8, "text", "늦은 다시 생성")));
        assertThat(events()).hasSize(before);
    }

    @Test
    void 도장은_종류와_찍은_사람을_저장하고_실시간으로_전하며_분석_입력과_카드_수에는_넣지_않는다() {
        UUID table = addTable(owner);
        UUID stamp = UUID.randomUUID();
        published.clear();

        CanvasEventsResponse response = eventService.apply(canvasId, editor, batch(
                event("add_stamp", "cardId", stamp, "stamp", "like", "x", 40, "y", 60)));

        assertThat(response.firstChangedLayer()).isNull();  // 반응 표시라 검토 컨텍스트에 영향이 없다
        Map<String, Object> view = cardView(owner, stamp);
        assertThat(view.get("kind")).isEqualTo(CardKind.STAMP);
        assertThat(view.get("stamp")).isEqualTo("like");
        assertThat(view.get("x")).isEqualTo(40.0);
        assertThat(view.get("createdBy")).extracting("id").isEqualTo(editor);
        List<CanvasEventsCommitted> sent = published.stream(CanvasEventsCommitted.class).toList();
        assertThat(sent).hasSize(1);
        assertThat(sent.get(0).author().id()).isEqualTo(editor);
        assertThat(sent.get(0).events().get(0)).containsEntry("type", "add_stamp").containsEntry("stamp", "like");

        assertThat(canvasService.open(canvasId, owner).meta().cardCount()).isEqualTo(1);
        assertThat(canvasService.snapshot(canvasId, owner).cards()).extracting(c -> c.get("id")).containsExactly(table);
    }

    @Test
    void 정해진_10종_밖의_도장은_거절한다() {
        for (Object kind : List.of("love", "LIKE", "")) {
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(
                    event("add_stamp", "cardId", UUID.randomUUID(), "stamp", kind, "x", 0, "y", 0))))
                    .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        }
        assertThat(canvasService.open(canvasId, owner).cards()).isEmpty();
    }

    @Test
    void 도장은_찍은_사람만_옮기고_지우며_소유자도_예외가_아니다() {
        UUID stamp = UUID.randomUUID();
        eventService.apply(canvasId, editor, batch(event("add_stamp", "cardId", stamp, "stamp", "idea", "x", 0, "y", 0)));
        long seqBefore = lastSeq();

        for (Map<String, Object> e : List.of(
                event("move_card", "cardId", stamp, "x", 500, "y", 500),
                event("remove_card", "cardId", stamp))) {
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(e)))
                    .extracting(x -> ((BusinessException) x).getErrorCode()).isEqualTo(ErrorCode.CANVAS_STAMP_NOT_MINE);
        }
        assertThat(lastSeq()).isEqualTo(seqBefore);

        eventService.apply(canvasId, editor, batch(event("move_card", "cardId", stamp, "x", 120, "y", 80)));
        assertThat(cardView(owner, stamp).get("x")).isEqualTo(120.0);
        CanvasEventsResponse removed = eventService.apply(canvasId, editor, batch(event("remove_card", "cardId", stamp)));
        assertThat(removed.firstChangedLayer()).isNull();  // 도장 지우기는 원본 층을 바꾸지 않는다
        assertThat(canvasService.open(canvasId, owner).cards()).isEmpty();

        // 같은 묶음에서 원본 카드를 지우면 그 층은 그대로 남는다
        UUID table = addTable(editor);
        UUID other = UUID.randomUUID();
        eventService.apply(canvasId, editor, batch(event("add_stamp", "cardId", other, "stamp", "best", "x", 0, "y", 0)));
        CanvasEventsResponse both = eventService.apply(canvasId, editor, batch(
                event("remove_card", "cardId", other), event("remove_card", "cardId", table)));
        assertThat(both.firstChangedLayer()).isEqualTo("L1_sources");
    }

    @Test
    void 도장_크기를_바꾸면_저장하고_실시간으로_전하며_층과_활동_로그에는_영향이_없다() {
        UUID stamp = UUID.randomUUID();
        eventService.apply(canvasId, editor, batch(event("add_stamp", "cardId", stamp, "stamp", "like", "x", 40, "y", 60)));
        assertThat(cardView(owner, stamp)).doesNotContainKey("size");  // 바꾼 적 없으면 화면이 기본 크기로 그린다
        int activities = canvasService.activities(canvasId, owner).size();
        published.clear();

        CanvasEventsResponse response = eventService.apply(canvasId, editor, batch(
                event("resize_stamp", "cardId", stamp, "size", 144)));

        assertThat(response.firstChangedLayer()).isNull();
        assertThat(cardView(owner, stamp)).containsEntry("size", 144).containsEntry("stamp", "like")
                .containsEntry("x", 40.0).containsEntry("y", 60.0);
        assertThat(published.stream(CanvasEventsCommitted.class).toList().get(0).events().get(0))
                .containsEntry("type", "resize_stamp").containsEntry("size", 144);
        assertThat(canvasService.activities(canvasId, owner)).hasSize(activities);
        for (int size : List.of(36, 216)) {
            eventService.apply(canvasId, editor, batch(event("resize_stamp", "cardId", stamp, "size", size)));
            assertThat(cardView(owner, stamp)).containsEntry("size", size);
        }
    }

    @Test
    void 도장_크기는_찍은_사람만_범위_안에서_바꾸고_지운_도장은_무시한다() {
        UUID stamp = UUID.randomUUID();
        UUID table = addTable(editor);
        eventService.apply(canvasId, editor, batch(event("add_stamp", "cardId", stamp, "stamp", "idea", "x", 0, "y", 0)));
        long seqBefore = lastSeq();

        assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(event("resize_stamp", "cardId", stamp, "size", 100))))
                .extracting(x -> ((BusinessException) x).getErrorCode()).isEqualTo(ErrorCode.CANVAS_STAMP_NOT_MINE);
        for (Map<String, Object> e : List.of(
                event("resize_stamp", "cardId", stamp, "size", 35),
                event("resize_stamp", "cardId", stamp, "size", 217),
                event("resize_stamp", "cardId", stamp, "size", 72.5),
                event("resize_stamp", "cardId", stamp, "size", 4294967368L),  // 2^32 + 72: int로 줄이면 72
                event("select_period", "cardId", table, "c", 4294967297L),
                event("remove_row", "cardId", table, "r", 4294967296L),
                event("resize_stamp", "cardId", stamp, "size", "100"),
                event("resize_stamp", "cardId", stamp),
                event("resize_stamp", "cardId", table, "size", 100))) {
            assertThatThrownBy(() -> eventService.apply(canvasId, editor, batch(e)))
                    .extracting(x -> ((BusinessException) x).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        }
        assertThat(lastSeq()).isEqualTo(seqBefore);
        assertThat(cardView(owner, stamp)).doesNotContainKey("size");

        eventService.apply(canvasId, editor, batch(event("remove_card", "cardId", stamp)));
        long afterRemove = lastSeq();
        eventService.apply(canvasId, editor, batch(event("resize_stamp", "cardId", stamp, "size", 100)));
        assertThat(lastSeq()).isEqualTo(afterRemove);
    }

    @Test
    void 도장_지우기는_활동_로그에_남지_않고_카드_지우기는_그대로_남는다() {
        UUID table = addTable(owner);
        UUID stamp = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_stamp", "cardId", stamp, "stamp", "like", "x", 0, "y", 0)));
        published.clear();

        eventService.apply(canvasId, owner, batch(event("remove_card", "cardId", stamp)));
        eventService.apply(canvasId, owner, batch(event("remove_card", "cardId", table)));

        assertThat(canvasService.activities(canvasId, owner))
                .extracting(a -> a.text(), a -> a.cardId())
                .startsWith(tuple("카드를 지움", table), tuple("공시 표를 올림", table));  // 그 앞은 준비 단계의 공유 변경
        // 표시는 저장 기록에만 붙고, 실시간 메시지는 보낸 모양 그대로 전한다
        assertThat(events()).filteredOn(e -> e.getType().equals("remove_card"))
                .extracting(e -> CanvasJson.readMap(e.getPayload()).get(CanvasEvent.STAMP_MARK))
                .containsExactly(true, null);
        assertThat(published.stream(CanvasEventsCommitted.class).toList().get(0).events().get(0))
                .doesNotContainKey(CanvasEvent.STAMP_MARK);
    }

    @Test
    void 보낸_쪽이_도장_표시를_실어도_도장이_아닌_조작은_활동_로그에_남는다() {
        UUID table = addTable(owner);
        Map<String, Object> removal = new LinkedHashMap<>(event("remove_card", "cardId", table));
        removal.put(CanvasEvent.STAMP_MARK, true);

        eventService.apply(canvasId, owner, batch(removal));

        assertThat(canvasService.activities(canvasId, owner)).first()
                .satisfies(a -> assertThat(a.text()).isEqualTo("카드를 지움"));
        assertThat(events()).last()
                .satisfies(e -> assertThat(CanvasJson.readMap(e.getPayload())).doesNotContainKey(CanvasEvent.STAMP_MARK));
    }

    @Test
    void 도장에는_카드_메모를_붙이거나_선을_잇지_않는다() {
        UUID table = addTable(owner);
        UUID stamp = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_stamp", "cardId", stamp, "stamp", "checked", "x", 0, "y", 0)));

        for (Map<String, Object> e : List.of(
                event("set_card_memo", "cardId", stamp, "text", "메모", "baseVersion", 0),
                event("add_link", "linkId", UUID.randomUUID(), "source", stamp, "target", table),
                event("add_link", "linkId", UUID.randomUUID(), "source", table, "target", stamp))) {
            assertThatThrownBy(() -> eventService.apply(canvasId, owner, batch(e)))
                    .extracting(x -> ((BusinessException) x).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        }
        assertThat(canvasService.open(canvasId, owner).links()).isEmpty();
    }

    private UUID addTable(Long who) {
        UUID id = UUID.randomUUID();
        eventService.apply(canvasId, who, batch(event("add_card", "cardId", id,
                "tableId", "SKT_2026Q1_is", "rows", List.of(3, 5), "cols", List.of(0, 1))));
        return id;
    }

    private Map<String, Object> cardView(Long who, UUID cardId) {
        return canvasService.open(canvasId, who).cards().stream()
                .filter(c -> cardId.equals(c.get("id")))
                .findFirst().orElseThrow();
    }

    private List<CanvasEvent> events() {
        return eventRepository.findByCanvasIdOrderBySeqAsc(canvasId);
    }

    private long lastSeq() {
        return canvasService.open(canvasId, owner).lastSeq();
    }
}
