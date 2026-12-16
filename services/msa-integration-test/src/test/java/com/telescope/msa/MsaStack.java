package com.telescope.msa;

import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.http.client.ClientHttpResponse;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.RestClient;
import org.testcontainers.containers.ComposeContainer;
import org.testcontainers.containers.wait.strategy.Wait;
import org.testcontainers.containers.wait.strategy.WaitStrategy;
import tools.jackson.databind.json.JsonMapper;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * 루트 {@code docker-compose.yml}을 {@code --profile msa}로 띄워 테스트 클래스들이 함께 쓴다(canvas.md 13장).
 * 한 번 띄우면 JVM이 끝날 때 Testcontainers가 내린다.
 */
final class MsaStack {

    static final String ADMIN_EMPLOYEE_NO = "msa-test-admin";
    static final String ADMIN_PASSWORD = "msa-test-admin-password";
    private static final String PASSWORD = "msa-test-user-password";

    private static ComposeContainer compose;
    private static Map<String, String> bases;

    private MsaStack() {
    }

    static synchronized MsaStack start() {
        if (compose == null) {
            File root = new File(System.getProperty("msa.compose.root", "../.."));
            compose = new ComposeContainer(
                    new File(root, "docker-compose.yml"),
                    new File(root, "services/msa-integration-test/src/test/resources/compose-msa-test.yml"))
                    .withOptions("--profile", "msa")
                    .withServices("postgres", "kafka", "research", "auth", "canvas")
                    .withBuild(true)
                    .withExposedService("research", 8080, health())
                    .withExposedService("auth", 8080, health())
                    .withExposedService("canvas", 8080, health());
            compose.start();
            bases = Map.of(
                    "research", base("research"),
                    "auth", base("auth"),
                    "canvas", base("canvas"));
        }
        return new MsaStack();
    }

    private static WaitStrategy health() {
        return Wait.forHttp("/actuator/health").forStatusCode(200).withStartupTimeout(Duration.ofMinutes(5));
    }

    private static String base(String service) {
        return "http://" + compose.getServiceHost(service, 8080) + ":" + compose.getServicePort(service, 8080);
    }

    private static final JsonMapper JSON = new JsonMapper();

    private final RestClient client = RestClient.create();

    Res auth(HttpMethod method, String path, String token, Object body) {
        return call("auth", method, path, token, body);
    }

    Res canvas(HttpMethod method, String path, String token, Object body) {
        return call("canvas", method, path, token, body);
    }

    Res research(HttpMethod method, String path, String token, Object body) {
        return call("research", method, path, token, body);
    }

    Res call(String service, HttpMethod method, String path, String token, Object body) {
        RestClient.RequestBodySpec spec = client.method(method).uri(bases.get(service) + path);
        if (token != null) {
            spec.header(HttpHeaders.AUTHORIZATION, "Bearer " + token);
        }
        if (body instanceof MultiValueMap<?, ?>) {
            spec.contentType(MediaType.MULTIPART_FORM_DATA).body(body);
        } else if (body != null) {
            spec.contentType(MediaType.APPLICATION_JSON).body(body);
        }
        return spec.exchange((req, res) -> new Res(res.getStatusCode().value(), readJson(res)));
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> readJson(ClientHttpResponse res) throws IOException {
        byte[] bytes = res.getBody().readAllBytes();
        if (bytes.length == 0) {
            return Map.of();
        }
        return JSON.readValue(bytes, Map.class);
    }

    String adminToken() {
        return login(ADMIN_EMPLOYEE_NO, ADMIN_PASSWORD);
    }

    /** 가입 → 관리자 승인 → 로그인한 사용자. */
    User approvedUser(String name) {
        String employeeNo = "msa-" + UUID.randomUUID().toString().substring(0, 8);
        Res signup = auth(HttpMethod.POST, "/api/v1/auth/signup",
                null, Map.of("employeeNo", employeeNo, "password", PASSWORD, "name", name, "dept", "통합테스트"));
        if (signup.status() != 201) {
            throw new IllegalStateException("가입 실패: " + signup);
        }
        long id = signup.longAt("data", "id");
        Res approve = auth(HttpMethod.POST, "/api/v1/users/" + id + "/approve", adminToken(), null);
        if (approve.status() != 200) {
            throw new IllegalStateException("승인 실패: " + approve);
        }
        return new User(id, name, login(employeeNo, PASSWORD));
    }

    String login(String employeeNo, String password) {
        Res res = auth(HttpMethod.POST, "/api/v1/auth/login", null, Map.of("employeeNo", employeeNo, "password", password));
        if (res.status() != 200) {
            throw new IllegalStateException("로그인 실패: " + res);
        }
        return (String) res.at("data", "accessToken");
    }

    static MultiValueMap<String, Object> uploadForm(long canvasId) {
        MultiValueMap<String, Object> form = new LinkedMultiValueMap<>();
        form.add("file", new ByteArrayResource("통합 테스트 메모".getBytes(StandardCharsets.UTF_8)) {
            @Override
            public String getFilename() {
                return "msa-test.txt";
            }
        });
        form.add("canvasId", String.valueOf(canvasId));
        form.add("company", "SKT");
        return form;
    }

    record User(long id, String name, String token) {
    }

    record Res(int status, Map<String, Object> json) {

        Object at(String... keys) {
            Object cur = json;
            for (String k : keys) {
                if (!(cur instanceof Map<?, ?> m)) {
                    return null;
                }
                cur = m.get(k);
            }
            return cur;
        }

        long longAt(String... keys) {
            return ((Number) at(keys)).longValue();
        }

        String errorCode() {
            return (String) at("error", "code");
        }

        List<?> dataList() {
            return (List<?>) at("data");
        }
    }
}
