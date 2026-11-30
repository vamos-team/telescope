package com.telescope.canvas.canvas.service;

import com.telescope.canvas.CanvasApplication;
import com.telescope.canvas.canvas.dto.CanvasCreateRequest;
import com.telescope.canvas.canvas.dto.CanvasSnapshotLinkResponse;
import com.telescope.canvas.canvas.dto.CanvasSnapshotResponse;
import com.telescope.canvas.canvas.dto.ShareMember;
import com.telescope.canvas.canvas.entity.Canvas;
import com.telescope.canvas.canvas.entity.CanvasRole;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.test.context.event.RecordApplicationEvents;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Clock;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

import static com.telescope.canvas.canvas.service.CanvasTestSupport.batch;
import static com.telescope.canvas.canvas.service.CanvasTestSupport.event;
import static com.telescope.canvas.canvas.service.CanvasTestSupport.user;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;

/** 분석용 캔버스 상태(#237): 열기와 같은 카드·연결을 사람 ID만으로 주고, 권한 규칙은 열기와 같다. */
@DataJpaTest
@ContextConfiguration(classes = CanvasApplication.class)
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, CanvasService.class, CanvasEventService.class,
        CanvasAccessService.class, CanvasPeople.class, StubUserDirectory.class, CanvasSnapshotTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
@RecordApplicationEvents
class CanvasSnapshotTest {

    @TestConfiguration
    static class TestBeans {
        @Bean
        Clock clock() {
            return Clock.systemDefaultZone();
        }
    }

    @Autowired CanvasService canvasService;
    @Autowired CanvasEventService eventService;
    @Autowired JdbcTemplate jdbc;
    @Autowired StubUserDirectory directory;
    @MockitoSpyBean CanvasAccessService access;

    Long owner;
    Long viewer;
    Long stranger;
    Long canvasId;

    @BeforeEach
    void setUp() {
        owner = user(jdbc, "이재무", "네트워크센터");
        viewer = user(jdbc, "오마케", null);
        stranger = user(jdbc);
        directory.register(owner, "이재무", "네트워크센터");
        directory.register(viewer, "오마케", null);
        canvasId = canvasService.create(owner, new CanvasCreateRequest("예산 검토", "2026년 1분기", List.of())).id();
        canvasService.replaceShares(canvasId, owner, List.of(new ShareMember(viewer, CanvasRole.VIEW)));
    }

    @Test
    void 분기_lastSeq_카드_연결을_주고_사람은_ID만_담아_user_서비스를_부르지_않는다() {
        UUID table = UUID.randomUUID();
        UUID memo = UUID.randomUUID();
        UUID link = UUID.randomUUID();
        eventService.apply(canvasId, owner, batch(event("add_card", "cardId", table,
                "tableId", "SKT_2026Q1_is", "rows", List.of(5, 3), "cols", List.of(0, 1))));
        eventService.apply(canvasId, owner, batch(event("add_memo", "cardId", memo, "x", 0, "y", 0, "text", "설비투자 확인")));
        eventService.apply(canvasId, owner, batch(event("add_link", "linkId", link, "source", memo, "target", table)));
        eventService.apply(canvasId, owner, batch(event("set_link_memo", "linkId", link, "text", "근거", "baseVersion", 0)));
        long lastSeq = canvasService.open(canvasId, owner).lastSeq();
        directory.resetCalls();

        CanvasSnapshotResponse snapshot = canvasService.snapshot(canvasId, viewer);

        assertThat(snapshot.canvasId()).isEqualTo(canvasId);
        assertThat(snapshot.quarter()).isEqualTo("2026년 1분기");
        assertThat(snapshot.lastSeq()).isEqualTo(lastSeq);
        Map<String, Object> tableCard = card(snapshot, table);
        assertThat(tableCard.get("tableId")).isEqualTo("SKT_2026Q1_is");
        assertThat(tableCard.get("rows")).isEqualTo(List.of(3, 5));
        assertThat(tableCard.get("createdBy")).isEqualTo(owner);
        assertThat(card(snapshot, memo).get("text")).isEqualTo("설비투자 확인");
        assertThat(snapshot.links()).containsExactly(new CanvasSnapshotLinkResponse(link, memo, table, "근거", 1, owner));
        assertThat(snapshot.warnings()).isEmpty();
        assertThat(directory.calls()).isZero();
    }

    @Test
    void 열기와_같은_카드_필드를_준다() {
        eventService.apply(canvasId, owner, batch(event("add_card", "cardId", UUID.randomUUID(),
                "tableId", "SKT_2026Q1_is", "rows", List.of(3), "cols", List.of(0))));

        Map<String, Object> opened = canvasService.open(canvasId, owner).cards().getFirst();
        Map<String, Object> snapshot = canvasService.snapshot(canvasId, owner).cards().getFirst();

        assertThat(snapshot.keySet()).isEqualTo(opened.keySet());
    }

    @Test
    void 캔버스_행과_카드를_읽는_사이에_커밋된_편집은_보이지_않는다() throws Exception {
        eventService.apply(canvasId, owner, batch(event("add_memo", "cardId", UUID.randomUUID(), "x", 0, "y", 0, "text", "가")));
        long before = canvasService.open(canvasId, owner).lastSeq();
        CountDownLatch reading = new CountDownLatch(1);
        CountDownLatch written = new CountDownLatch(1);
        AtomicBoolean first = new AtomicBoolean(true);
        // 스냅샷이 캔버스 행을 읽은 뒤(권한 확인 시점), 카드를 읽기 전에 다른 편집을 커밋시킨다
        doAnswer(inv -> {
            if (first.getAndSet(false)) {
                reading.countDown();
                written.await(10, TimeUnit.SECONDS);
            }
            return inv.callRealMethod();
        }).when(access).requireView(any(Canvas.class), eq(owner));
        ExecutorService pool = Executors.newSingleThreadExecutor();
        try {
            Future<CanvasSnapshotResponse> pending = pool.submit(() -> canvasService.snapshot(canvasId, owner));
            assertThat(reading.await(10, TimeUnit.SECONDS)).isTrue();
            eventService.apply(canvasId, owner, batch(event("add_memo", "cardId", UUID.randomUUID(), "x", 1, "y", 1, "text", "나")));
            written.countDown();

            CanvasSnapshotResponse snapshot = pending.get(10, TimeUnit.SECONDS);

            assertThat(snapshot.lastSeq()).isEqualTo(before);
            assertThat(snapshot.cards()).extracting(c -> c.get("text")).containsExactly("가");
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void 권한이_없으면_403_K001이고_삭제된_캔버스는_404_C002() {
        assertThatThrownBy(() -> canvasService.snapshot(canvasId, stranger))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getErrorCode())
                .isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);

        canvasService.delete(canvasId, owner);

        assertThatThrownBy(() -> canvasService.snapshot(canvasId, viewer))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getErrorCode())
                .isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    private static Map<String, Object> card(CanvasSnapshotResponse snapshot, UUID id) {
        return snapshot.cards().stream().filter(c -> c.get("id").equals(id)).findFirst().orElseThrow();
    }
}
