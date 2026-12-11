package com.telescope.canvas.canvas.service;

import com.telescope.canvas.CanvasApplication;
import org.springframework.test.context.ContextConfiguration;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.canvas.canvas.dto.CanvasActivityResponse;
import com.telescope.canvas.canvas.dto.CanvasCreateRequest;
import com.telescope.canvas.canvas.dto.CanvasSharesResponse;
import com.telescope.canvas.canvas.dto.CanvasSummaryResponse;
import com.telescope.canvas.canvas.dto.ShareMember;
import com.telescope.canvas.canvas.dto.ShareMemberResponse;
import com.telescope.canvas.canvas.entity.CanvasRole;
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
import java.util.List;
import java.util.Map;
import java.util.Set;

import static com.telescope.canvas.canvas.service.CanvasTestSupport.user;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

/** 캔버스 목록·생성·이름 변경·삭제·공유 규칙을 실제로 커밋되는 상태에서 확인한다. */
@DataJpaTest
@ContextConfiguration(classes = CanvasApplication.class)
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, CanvasService.class, CanvasEventService.class,
        CanvasAccessService.class, CanvasPeople.class, StubUserDirectory.class, CanvasServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
@RecordApplicationEvents
class CanvasServiceTest {

    @Test
    void stela가_만든_캔버스는_목록과_열기에_만든_곳이_stela로_보이고_기본은_web이다() {  // #570
        Long byStela = canvasService.create(owner, new CanvasCreateRequest("에이전트", "2026년 1분기", List.of()),
                RequestSource.STELA).id();
        Long byWeb = canvasService.create(owner, new CanvasCreateRequest("사람", "2026년 1분기", List.of())).id();

        assertThat(canvasService.list(owner, "mine")).filteredOn(c -> c.id().equals(byStela))
                .singleElement().extracting(CanvasSummaryResponse::createdSource).isEqualTo("stela");
        assertThat(canvasService.list(owner, "mine")).filteredOn(c -> c.id().equals(byWeb))
                .singleElement().extracting(CanvasSummaryResponse::createdSource).isEqualTo("web");
        assertThat(canvasService.open(byStela, owner).meta().createdSource()).isEqualTo("stela");
    }

    @TestConfiguration
    static class TestBeans {
        @Bean
        Clock clock() {
            return Clock.systemDefaultZone();
        }
    }

    @Autowired CanvasService canvasService;
    @Autowired JdbcTemplate jdbc;
    @Autowired ApplicationEvents published;

    Long owner;
    Long editor;
    Long viewer;
    Long stranger;

    @BeforeEach
    void setUp() {
        owner = user(jdbc);
        editor = user(jdbc);
        viewer = user(jdbc);
        stranger = user(jdbc);
    }

    @Test
    void 만들_때_편집할_사람을_바로_초대하고_없는_사용자면_404() {
        CanvasSummaryResponse created = canvasService.create(owner,
                new CanvasCreateRequest(" ", "2026년 1분기", List.of(editor, owner)));

        assertThat(created.name()).isEqualTo("제목 없는 캔버스");
        assertThat(created.myRole()).isEqualTo(CanvasRole.OWNER);
        assertThat(canvasService.shares(created.id(), editor).members())
                .extracting(ShareMemberResponse::userId, ShareMemberResponse::role)
                .containsExactly(tuple(editor, CanvasRole.EDIT));
        assertThatThrownBy(() -> canvasService.create(owner, new CanvasCreateRequest("x", "2026년 1분기", List.of(-1L))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 목록은_내가_소유하거나_초대받은_캔버스와_내_권한을_보여준다() {
        Long mine = canvas(owner);
        Long theirs = canvas(stranger);
        canvasService.replaceShares(theirs, stranger, List.of(new ShareMember(owner, CanvasRole.VIEW)));

        assertThat(canvasService.list(owner, "all")).extracting(CanvasSummaryResponse::id, CanvasSummaryResponse::myRole)
                .contains(org.assertj.core.groups.Tuple.tuple(mine, CanvasRole.OWNER),
                        org.assertj.core.groups.Tuple.tuple(theirs, CanvasRole.VIEW));
        assertThat(canvasService.list(owner, "mine")).extracting(CanvasSummaryResponse::id).containsExactly(mine);
        assertThat(canvasService.list(owner, "shared")).extracting(CanvasSummaryResponse::id).containsExactly(theirs);
        assertThat(canvasService.list(editor, "all")).isEmpty();
    }

    @Test
    void 공유_설정은_소유자만_바꾼다() {
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(new ShareMember(editor, CanvasRole.EDIT)));

        assertThatThrownBy(() -> canvasService.replaceShares(id, editor, List.of()))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> canvasService.replaceShares(id, owner, List.of(new ShareMember(owner, CanvasRole.EDIT))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
        assertThatThrownBy(() -> canvasService.replaceShares(id, owner, List.of(
                new ShareMember(viewer, CanvasRole.VIEW), new ShareMember(viewer, CanvasRole.EDIT))))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
    }

    @Test
    void 공유에서_빼면_바로_볼_수_없고_변경은_활동_로그와_알림으로_남는다() {
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(
                new ShareMember(editor, CanvasRole.EDIT), new ShareMember(viewer, CanvasRole.VIEW)));
        published.clear();

        CanvasSharesResponse after = canvasService.replaceShares(id, owner, List.of(new ShareMember(viewer, CanvasRole.EDIT)));

        assertThat(after.members()).extracting(ShareMemberResponse::userId, ShareMemberResponse::role)
                .containsExactly(tuple(viewer, CanvasRole.EDIT));
        assertThatThrownBy(() -> canvasService.open(id, editor))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThat(canvasService.activities(id, viewer)).extracting(CanvasActivityResponse::text)
                .first().isEqualTo("공유 권한을 바꿈");
        CanvasAccessChanged changed = published.stream(CanvasAccessChanged.class).findFirst().orElseThrow();
        assertThat(changed.revokedUserIds()).containsExactly(editor);
        assertThat(changed.changedRoles()).isEqualTo(Map.of(viewer, CanvasRole.EDIT));
        assertThat(published.stream(CanvasEventsCommitted.class)).hasSize(1);
    }

    @Test
    void 이름_변경은_소유자와_편집만_삭제는_소유자만_하고_삭제된_캔버스는_404() {
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(
                new ShareMember(editor, CanvasRole.EDIT), new ShareMember(viewer, CanvasRole.VIEW)));

        assertThat(canvasService.rename(id, editor, "새 이름").name()).isEqualTo("새 이름");
        assertThatThrownBy(() -> canvasService.rename(id, viewer, "x"))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> canvasService.delete(id, editor))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);

        published.clear();
        canvasService.delete(id, owner);

        assertThatThrownBy(() -> canvasService.open(id, owner))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        assertThat(canvasService.list(editor, "all")).extracting(CanvasSummaryResponse::id).doesNotContain(id);
        CanvasAccessChanged deleted = published.stream(CanvasAccessChanged.class).findFirst().orElseThrow();
        assertThat(deleted.deleted()).isTrue();
        assertThat(deleted.revokedUserIds()).isEqualTo(Set.of(editor, viewer));
    }

    @Test
    void 분기는_소유자만_바꾸고_활동_로그_실시간_알림_분석용_상태에_반영된다() {  // #616
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(
                new ShareMember(editor, CanvasRole.EDIT), new ShareMember(viewer, CanvasRole.VIEW)));
        long seqBefore = canvasService.open(id, owner).lastSeq();
        published.clear();

        CanvasSummaryResponse changed = canvasService.changeQuarter(id, owner, "2026년 2분기");

        assertThat(changed.quarter()).isEqualTo("2026년 2분기");
        assertThat(changed.myRole()).isEqualTo(CanvasRole.OWNER);
        assertThat(changed.updatedBy().id()).isEqualTo(owner);
        assertThat(canvasService.open(id, viewer).meta().quarter()).isEqualTo("2026년 2분기");
        assertThat(canvasService.open(id, viewer).lastSeq()).isEqualTo(seqBefore + 1);
        // research는 이 상태의 분기로 기준 시점을 계산한다
        assertThat(canvasService.snapshot(id, editor).quarter()).isEqualTo("2026년 2분기");
        assertThat(canvasService.activities(id, viewer)).first().satisfies(a -> {
            assertThat(a.text()).isEqualTo("기준 시점을 바꿈");
            assertThat(a.cardId()).isNull();
            assertThat(a.author().id()).isEqualTo(owner);
        });
        CanvasEventsCommitted sent = published.stream(CanvasEventsCommitted.class).findFirst().orElseThrow();
        assertThat(sent.firstSeq()).isEqualTo(seqBefore + 1);
        assertThat(sent.lastSeq()).isEqualTo(seqBefore + 1);
        assertThat(sent.events()).containsExactly(
                Map.of("type", "set_quarter", "from", "2026년 1분기", "to", "2026년 2분기"));
        assertThat(sent.source()).isEqualTo("web");
    }

    @Test
    void 편집_보기_권한자는_분기를_바꿀_수_없고_권한이_없으면_K001_삭제된_캔버스는_404() {  // #616
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(
                new ShareMember(editor, CanvasRole.EDIT), new ShareMember(viewer, CanvasRole.VIEW)));

        for (Long notOwner : List.of(editor, viewer)) {
            assertThatThrownBy(() -> canvasService.changeQuarter(id, notOwner, "2026년 2분기"))
                    .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        }
        assertThatThrownBy(() -> canvasService.changeQuarter(id, stranger, "2026년 2분기"))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThat(canvasService.open(id, owner).meta().quarter()).isEqualTo("2026년 1분기");

        canvasService.delete(id, owner);
        assertThatThrownBy(() -> canvasService.changeQuarter(id, owner, "2026년 2분기"))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 같은_분기로_바꾸면_이벤트와_번호를_남기지_않는다() {  // #616
        Long id = canvas(owner);
        long seqBefore = canvasService.open(id, owner).lastSeq();
        published.clear();

        assertThat(canvasService.changeQuarter(id, owner, "2026년 1분기").quarter()).isEqualTo("2026년 1분기");

        assertThat(canvasService.open(id, owner).lastSeq()).isEqualTo(seqBefore);
        assertThat(canvasService.activities(id, owner)).isEmpty();
        assertThat(published.stream(CanvasEventsCommitted.class)).isEmpty();
    }

    @Test
    void 이름을_바꾸면_활동_로그와_실시간_알림으로_남는다() {  // #930
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(
                new ShareMember(editor, CanvasRole.EDIT), new ShareMember(viewer, CanvasRole.VIEW)));
        long seqBefore = canvasService.open(id, owner).lastSeq();
        published.clear();

        CanvasSummaryResponse renamed = canvasService.rename(id, editor, "  새 이름 ");

        assertThat(renamed.name()).isEqualTo("새 이름");
        assertThat(renamed.myRole()).isEqualTo(CanvasRole.EDIT);
        assertThat(renamed.updatedBy().id()).isEqualTo(editor);
        assertThat(canvasService.open(id, viewer).meta().name()).isEqualTo("새 이름");
        assertThat(canvasService.open(id, viewer).lastSeq()).isEqualTo(seqBefore + 1);
        assertThat(canvasService.activities(id, viewer)).first().satisfies(a -> {
            assertThat(a.text()).isEqualTo("이름을 바꿈");
            assertThat(a.cardId()).isNull();
            assertThat(a.author().id()).isEqualTo(editor);
        });
        CanvasEventsCommitted sent = published.stream(CanvasEventsCommitted.class).findFirst().orElseThrow();
        assertThat(sent.firstSeq()).isEqualTo(seqBefore + 1);
        assertThat(sent.lastSeq()).isEqualTo(seqBefore + 1);
        assertThat(sent.events()).containsExactly(Map.of("type", "set_name", "from", "캔버스", "to", "새 이름"));
        assertThat(sent.source()).isEqualTo("web");
    }

    @Test
    void 이름을_비우면_정해진_이름으로_바뀌고_실시간_알림에도_그_이름이_간다() {  // #930
        Long id = canvas(owner);
        published.clear();

        assertThat(canvasService.rename(id, owner, "   ").name()).isEqualTo("제목 없는 캔버스");

        assertThat(published.stream(CanvasEventsCommitted.class)).singleElement().satisfies(c ->
                assertThat(c.events()).containsExactly(Map.of("type", "set_name", "from", "캔버스", "to", "제목 없는 캔버스")));
    }

    @Test
    void 정리한_이름이_같으면_이벤트와_수정_시각을_남기지_않는다() {  // #930
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(new ShareMember(editor, CanvasRole.EDIT)));
        canvasService.rename(id, owner, "검토");
        CanvasSummaryResponse before = canvasService.open(id, owner).meta();
        long seqBefore = canvasService.open(id, owner).lastSeq();
        published.clear();

        CanvasSummaryResponse same = canvasService.rename(id, editor, " 검토 ");

        assertThat(same.name()).isEqualTo("검토");
        assertThat(same.updatedBy()).isEqualTo(before.updatedBy());
        assertThat(same.updatedAt()).isEqualTo(before.updatedAt());
        assertThat(canvasService.open(id, owner).lastSeq()).isEqualTo(seqBefore);
        assertThat(published.stream(CanvasEventsCommitted.class)).isEmpty();
    }

    @Test
    void 권한이_없거나_삭제된_캔버스의_이름은_바꿀_수_없고_이벤트도_남지_않는다() {  // #930
        Long id = canvas(owner);
        canvasService.replaceShares(id, owner, List.of(new ShareMember(viewer, CanvasRole.VIEW)));
        published.clear();

        assertThatThrownBy(() -> canvasService.rename(id, viewer, "x"))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> canvasService.rename(id, stranger, "x"))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThat(canvasService.open(id, owner).meta().name()).isEqualTo("캔버스");
        canvasService.delete(id, owner);
        assertThatThrownBy(() -> canvasService.rename(id, owner, "x"))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        assertThat(published.stream(CanvasEventsCommitted.class)).isEmpty();
    }

    @Test
    void 목록_filter가_잘못되면_400() {
        assertThatThrownBy(() -> canvasService.list(owner, "everything"))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT);
    }

    private Long canvas(Long who) {
        return canvasService.create(who, new CanvasCreateRequest("캔버스", "2026년 1분기", List.of())).id();
    }
}
