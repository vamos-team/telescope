package com.telescope.canvas.canvas.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.ColumnDefault;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.util.UUID;

/**
 * 캔버스 이벤트 로그 한 줄. 캔버스 단위로 {@code seq}가 1씩 늘어나고 고치지 않는다.
 * 활동 로그와 다른 사람에게 보낼 변경 메시지를 이 기록에서 만든다.
 */
@Getter
@Entity
@Table(name = "canvas_event", uniqueConstraints = @UniqueConstraint(name = "uk_canvas_event_seq", columnNames = {"canvas_id", "seq"}))
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CanvasEvent extends BaseTimeEntity {

    /** 도장 조작 이벤트에만 저장 payload에 붙이는 표시(#773). 활동 로그에서 뺄 때 본다. 실시간 메시지에는 싣지 않는다. */
    public static final String STAMP_MARK = "stamp";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long canvasId;

    @Column(nullable = false)
    private long seq;

    @Column(nullable = false)
    private UUID requestId;

    @Column(nullable = false)
    private Long authorId;

    @Column(nullable = false, length = 40)
    private String type;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String payload;

    /** 변경을 보낸 곳: {@code web}(브라우저) 또는 {@code stela}(#561). 표시용이다. */
    // DB 기본값 web(V30)과 같게 둔다. 배포 중 이 칸을 모르는 예전 파드가 쓰는 행도 web이 된다
    @ColumnDefault("'web'")
    @Column(nullable = false, length = 20)
    private String source;

    private CanvasEvent(Long canvasId, long seq, UUID requestId, Long authorId, String type, String payloadJson,
                        String source) {
        this.canvasId = canvasId;
        this.seq = seq;
        this.requestId = requestId;
        this.authorId = authorId;
        this.type = type;
        this.payload = payloadJson;
        this.source = source;
    }

    /** 반영된 이벤트 한 줄을 기록한다. {@code seq}는 캔버스 행을 잠근 채 발급한 값이어야 한다. */
    public static CanvasEvent of(Long canvasId, long seq, UUID requestId, Long authorId, String type, String payloadJson,
                                 String source) {
        return new CanvasEvent(canvasId, seq, requestId, authorId, type, payloadJson, source);
    }
}
