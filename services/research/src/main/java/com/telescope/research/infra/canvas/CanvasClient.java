package com.telescope.research.infra.canvas;

/**
 * canvas 서비스 호출(내부 API). 기능 패키지(문서, 분석)는 구현체가 아니라 이 인터페이스에 의존한다.
 * 확인하지 못하면(응답 없음·오류) 막는다.
 */
public interface CanvasClient {

    /** 보기 권한 이상인지 확인한다. 권한이 없으면 {@code 403 K001}, 없는 캔버스면 {@code 404 C002}. */
    void requireView(Long canvasId, Long userId);

    /** 편집 권한 이상인지 확인한다. 보기 권한이면 {@code 403 K002}, 권한이 없으면 {@code 403 K001}. */
    void requireEdit(Long canvasId, Long userId);

    /**
     * 분석용 캔버스 상태를 읽는다. 보기 권한 이상이어야 한다(canvas 서비스가 확인).
     * 권한이 없으면 {@code 403 K001}, 없는 캔버스면 {@code 404 C002}, 읽지 못하면 {@code 500 C999}.
     */
    CanvasSnapshotResponse snapshot(Long canvasId, Long userId);
}
