package com.telescope.msa;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

@Tag("msa")
class LoginFlowTest {

    private static MsaStack stack;

    @BeforeAll
    static void up() {
        stack = MsaStack.start();
    }

    @Test
    void auth에서_받은_토큰이_세_서비스에서_통한다() {
        MsaStack.User user = stack.approvedUser("로그인확인");

        assertThat(stack.auth(HttpMethod.GET, "/api/v1/users/me", user.token(), null).status()).isEqualTo(200);
        assertThat(stack.canvas(HttpMethod.GET, "/api/v1/canvases", user.token(), null).status()).isEqualTo(200);
        MsaStack.Res job = stack.research(HttpMethod.GET, "/api/v1/jobs/999999999", user.token(), null);
        assertThat(job.status()).isEqualTo(404);
    }

    @Test
    void 토큰이_없거나_무효면_세_서비스_모두_401_A002() {
        for (String service : new String[]{"auth", "canvas", "research"}) {
            String path = switch (service) {
                case "auth" -> "/api/v1/users/me";
                case "canvas" -> "/api/v1/canvases";
                default -> "/api/v1/jobs/1";
            };
            MsaStack.Res none = stack.call(service, HttpMethod.GET, path, null, null);
            MsaStack.Res invalid = stack.call(service, HttpMethod.GET, path, "not-a-token", null);
            assertThat(none.status()).as(service).isEqualTo(401);
            assertThat(none.errorCode()).as(service).isEqualTo("A002");
            assertThat(invalid.status()).as(service).isEqualTo(401);
            assertThat(invalid.errorCode()).as(service).isEqualTo("A002");
        }
    }

    @Test
    void 같은_사번으로_다시_가입하면_409() {
        Map<String, String> body = Map.of("employeeNo", MsaStack.ADMIN_EMPLOYEE_NO, "password", "another-password", "name", "중복");

        assertThat(stack.auth(HttpMethod.POST, "/api/v1/auth/signup", null, body).status()).isEqualTo(409);
    }
}
