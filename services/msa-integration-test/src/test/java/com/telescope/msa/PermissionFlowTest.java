package com.telescope.msa;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

@Tag("msa")
class PermissionFlowTest {

    private static MsaStack stack;
    private static MsaStack.User owner;
    private static MsaStack.User editor;
    private static MsaStack.User viewer;
    private static MsaStack.User stranger;
    private static long canvasId;

    @BeforeAll
    static void up() {
        stack = MsaStack.start();
        owner = stack.approvedUser("소유자");
        editor = stack.approvedUser("편집자");
        viewer = stack.approvedUser("보기전용");
        stranger = stack.approvedUser("무관계자");
        MsaStack.Res created = stack.canvas(HttpMethod.POST, "/api/v1/canvases", owner.token(),
                Map.of("name", "권한 확인", "quarter", "2026년 1분기"));
        assertThat(created.status()).isEqualTo(201);
        assertThat(created.at("data", "owner", "name")).isEqualTo("소유자");
        canvasId = created.longAt("data", "id");
        MsaStack.Res shared = stack.canvas(HttpMethod.PUT, "/api/v1/canvases/" + canvasId + "/shares", owner.token(),
                Map.of("members", List.of(
                        Map.of("userId", editor.id(), "role", "edit"),
                        Map.of("userId", viewer.id(), "role", "view"))));
        assertThat(shared.status()).isEqualTo(200);
    }

    @Test
    void 보기_권한은_편집할_수_없다() {
        Map<String, Object> events = Map.of("requestId", UUID.randomUUID().toString(),
                "events", List.of(Map.of("type", "card.create")));

        MsaStack.Res res = stack.canvas(HttpMethod.POST, "/api/v1/canvases/" + canvasId + "/events", viewer.token(), events);

        assertThat(res.status()).isEqualTo(403);
        assertThat(res.errorCode()).isEqualTo("K002");
    }

    @Test
    void 편집_권한은_소유자_전용_작업을_할_수_없다() {
        MsaStack.Res share = stack.canvas(HttpMethod.PUT, "/api/v1/canvases/" + canvasId + "/shares", editor.token(),
                Map.of("members", List.of()));
        MsaStack.Res delete = stack.canvas(HttpMethod.DELETE, "/api/v1/canvases/" + canvasId, editor.token(), null);

        assertThat(share.status()).isEqualTo(403);
        assertThat(share.errorCode()).isEqualTo("K002");
        assertThat(delete.status()).isEqualTo(403);
        assertThat(delete.errorCode()).isEqualTo("K002");
    }

    @Test
    void 권한이_없으면_캔버스를_볼_수_없고_목록에도_없다() {
        MsaStack.Res get = stack.canvas(HttpMethod.GET, "/api/v1/canvases/" + canvasId, stranger.token(), null);
        MsaStack.Res list = stack.canvas(HttpMethod.GET, "/api/v1/canvases", stranger.token(), null);

        assertThat(get.status()).isEqualTo(403);
        assertThat(get.errorCode()).isEqualTo("K001");
        assertThat(list.dataList()).isEmpty();
    }

    @Test
    void research_업로드는_canvas의_편집_권한을_따른다() {
        MsaStack.Res byOwner = upload(owner);
        MsaStack.Res byEditor = upload(editor);
        MsaStack.Res byViewer = upload(viewer);
        MsaStack.Res byStranger = upload(stranger);

        assertThat(byOwner.status()).isEqualTo(202);
        assertThat(byOwner.at("data", "jobId")).isNotNull();
        assertThat(byEditor.status()).isEqualTo(202);
        assertThat(byViewer.status()).isEqualTo(403);
        assertThat(byViewer.errorCode()).isEqualTo("K002");
        assertThat(byStranger.status()).isEqualTo(403);
        assertThat(byStranger.errorCode()).isEqualTo("K001");
    }

    @Test
    void research_문서_조회는_canvas의_보기_권한을_따른다() {
        MsaStack.Res uploaded = upload(owner);
        long documentId = ((Number) ((List<?>) uploaded.at("data", "documentIds")).get(0)).longValue();

        MsaStack.Res byViewer = stack.research(HttpMethod.GET, "/api/v1/documents/" + documentId, viewer.token(), null);
        MsaStack.Res byStranger = stack.research(HttpMethod.GET, "/api/v1/documents/" + documentId, stranger.token(), null);

        assertThat(byViewer.status()).isEqualTo(200);
        assertThat(byStranger.status()).isEqualTo(403);
        assertThat(byStranger.errorCode()).isEqualTo("K001");
    }

    private static MsaStack.Res upload(MsaStack.User user) {
        return stack.research(HttpMethod.POST, "/api/v1/documents/uploads", user.token(), MsaStack.uploadForm(canvasId));
    }
}
