package com.telescope.research.infra.canvas;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class HttpCanvasClientTest {

    private final RestClient.Builder builder = RestClient.builder().baseUrl("http://canvas");
    private final MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
    private final HttpCanvasClient client = new HttpCanvasClient(builder.build());

    private void respond(String role) {
        String body = role == null
                ? "{\"data\":{\"active\":true,\"role\":null},\"error\":null}"
                : "{\"data\":{\"active\":true,\"role\":\"" + role + "\"},\"error\":null}";
        server.expect(requestTo("http://canvas/internal/v1/canvases/7/access?userId=3"))
                .andExpect(method(HttpMethod.GET))
                .andRespond(withSuccess(body, MediaType.APPLICATION_JSON));
    }

    @Test
    void 볼_권한이_있으면_통과한다() {
        respond("view");
        client.requireView(7L, 3L);
        server.verify();
    }

    @Test
    void 권한이_없으면_볼_수_없다_K001() {
        respond(null);
        assertThatThrownBy(() -> client.requireView(7L, 3L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        server.verify();
    }

    @Test
    void 편집은_소유자_편집만_된다() {
        respond("owner");
        client.requireEdit(7L, 3L);
        server.verify();
    }

    @Test
    void 보기_권한으로는_편집할_수_없다_K002() {
        respond("view");
        assertThatThrownBy(() -> client.requireEdit(7L, 3L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        server.verify();
    }

    @Test
    void 캔버스가_없으면_C002를_그대로_전한다() {
        server.expect(requestTo("http://canvas/internal/v1/canvases/7/access?userId=3"))
                .andRespond(withStatus(org.springframework.http.HttpStatus.NOT_FOUND)
                        .body("{\"data\":null,\"error\":{\"code\":\"C002\",\"message\":\"없음\"}}")
                        .contentType(MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.requireView(7L, 3L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        server.verify();
    }

    @Test
    void 캔버스_상태를_읽어_카드와_연결을_그대로_담는다() {
        server.expect(requestTo("http://canvas/internal/v1/canvases/7/snapshot?userId=3"))
                .andExpect(method(HttpMethod.GET))
                .andRespond(withSuccess("""
                        {"data":{"canvasId":7,"quarter":"2026년 1분기","lastSeq":120,
                          "cards":[{"id":"c1","kind":"table","tableId":"SKT_2026Q1_is","rows":[3,5],"cols":[0,1],"createdBy":1}],
                          "links":[{"id":"l1","source":"m1","target":"c1","memo":"근거","memoVersion":1,"memoBy":1}],
                          "warnings":["비교 카드 b1의 원본 카드 1개가 없습니다."]},"error":null}
                        """, MediaType.APPLICATION_JSON));

        CanvasSnapshotResponse snapshot = client.snapshot(7L, 3L);

        assertThat(snapshot.canvasId()).isEqualTo(7L);
        assertThat(snapshot.quarter()).isEqualTo("2026년 1분기");
        assertThat(snapshot.lastSeq()).isEqualTo(120L);
        assertThat(snapshot.cards()).singleElement()
                .satisfies(c -> assertThat(c).containsEntry("tableId", "SKT_2026Q1_is").containsEntry("rows", List.of(3, 5)));
        assertThat(snapshot.links()).singleElement().satisfies(l -> assertThat(l).containsEntry("memoBy", 1));
        assertThat(snapshot.warnings()).containsExactly("비교 카드 b1의 원본 카드 1개가 없습니다.");
        server.verify();
    }

    @Test
    void 캔버스_상태도_권한이_없으면_K001_없는_캔버스면_C002를_그대로_전한다() {
        server.expect(requestTo("http://canvas/internal/v1/canvases/7/snapshot?userId=3"))
                .andRespond(withStatus(HttpStatus.FORBIDDEN)
                        .body("{\"data\":null,\"error\":{\"code\":\"K001\",\"message\":\"권한 없음\"}}")
                        .contentType(MediaType.APPLICATION_JSON));
        server.expect(requestTo("http://canvas/internal/v1/canvases/8/snapshot?userId=3"))
                .andRespond(withStatus(HttpStatus.NOT_FOUND)
                        .body("{\"data\":null,\"error\":{\"code\":\"C002\",\"message\":\"없음\"}}")
                        .contentType(MediaType.APPLICATION_JSON));

        assertThatThrownBy(() -> client.snapshot(7L, 3L))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> client.snapshot(8L, 3L))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        server.verify();
    }

    @Test
    void 캔버스_상태를_읽지_못하거나_비어_있으면_막는다() {
        server.expect(requestTo("http://canvas/internal/v1/canvases/7/snapshot?userId=3"))
                .andRespond(withServerError());
        server.expect(requestTo("http://canvas/internal/v1/canvases/8/snapshot?userId=3"))
                .andRespond(withSuccess("{\"data\":null,\"error\":null}", MediaType.APPLICATION_JSON));

        assertThatThrownBy(() -> client.snapshot(7L, 3L))
                .extracting("errorCode").isEqualTo(ErrorCode.INTERNAL_SERVER_ERROR);
        assertThatThrownBy(() -> client.snapshot(8L, 3L))
                .extracting("errorCode").isEqualTo(ErrorCode.INTERNAL_SERVER_ERROR);
        server.verify();
    }

    @Test
    void 권한을_확인하지_못하면_막는다() {
        server.expect(requestTo("http://canvas/internal/v1/canvases/7/access?userId=3"))
                .andRespond(withServerError());
        assertThatThrownBy(() -> client.requireView(7L, 3L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.INTERNAL_SERVER_ERROR);
        server.verify();
    }
}
