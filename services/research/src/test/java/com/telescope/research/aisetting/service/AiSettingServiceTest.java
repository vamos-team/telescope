package com.telescope.research.aisetting.service;

import com.telescope.common.config.ClockConfig;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.aisetting.dto.AiKeyResponse;
import com.telescope.research.aisetting.dto.AiSettingDisableRequest;
import com.telescope.research.aisetting.dto.AiSettingResponse;
import com.telescope.research.aisetting.dto.AiSettingTestRequest;
import com.telescope.research.aisetting.dto.AiSettingUpdateRequest;
import com.telescope.research.infra.auth.PasswordChecker;
import com.telescope.research.infra.kms.SecretCipher;
import com.telescope.research.infra.python.LlmRef;
import com.telescope.research.infra.python.LlmTestRequest;
import com.telescope.research.infra.python.LlmTestResult;
import com.telescope.research.infra.python.PythonAiClientStub;
import com.telescope.research.job.entity.JobType;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.function.Consumer;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 관리자 AI 설정(#986). 실제 표(V49)에 쓰고, KMS·auth·ai는 가짜로 둔다. 키 원문이 표·응답에 남지 않는지 본다. */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, ClockConfig.class, AiSettingService.class,
        AiSettingServiceTest.Fakes.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AiSettingServiceTest {

    static final Long ADMIN = 1L;
    static final String PASSWORD = "right-pw";
    static final String KEY_A = "sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA1111";
    static final String KEY_B = "sk-ant-api03-BBBBBBBBBBBBBBBBBBBBBBBB2222";

    @Autowired AiSettingService service;
    @Autowired JdbcTemplate jdbc;
    @Autowired FakeCipher cipher;
    @Autowired FakeAi ai;
    @Autowired FakePasswords passwords;

    @BeforeEach
    void enableCipher() {
        cipher.enabled = true;
    }

    @AfterEach
    void cleanUp() {
        jdbc.update("delete from app.ai_setting");
        jdbc.update("delete from app.ai_api_key");
        ai.requests.clear();
        passwords.duringCheck = null;
    }

    static AiSettingUpdateRequest update(String provider, String model, Map<String, String> models, String key, String password) {
        return new AiSettingUpdateRequest(provider, model, models, key, password);
    }

    static Consumer<Throwable> code(ErrorCode expected) {
        return e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(expected);
    }

    @Test
    void 저장한_적이_없으면_env로_돌고_작업_요청에_싣지_않는다() {
        AiSettingResponse now = service.current();

        assertThat(now.source()).isEqualTo("env");
        assertThat(now.keyRegistrationAvailable()).isTrue();
        assertThat(service.llmFor(JobType.ANALYSIS)).isNull();
    }

    @Test
    void 키를_넣어_켜면_암호문만_저장되고_응답에는_뒤_4자리만_있다() {
        AiSettingResponse saved = service.update(ADMIN, update("anthropic", "claude-sonnet-5-5",
                Map.of("report", "claude-opus-5-5", "summary", " "), KEY_A, PASSWORD));

        assertThat(saved.source()).isEqualTo("admin");
        assertThat(saved.provider()).isEqualTo("anthropic");
        assertThat(saved.models()).containsExactly(Map.entry("report", "claude-opus-5-5"));   // 빈 값은 기본 모델을 따른다
        assertThat(saved.apiKey().last4()).isEqualTo("1111");
        assertThat(saved.toString()).doesNotContain(KEY_A);
        // 표 어디에도 키 원문이 없다
        List<Map<String, Object>> rows = jdbc.queryForList("select ciphertext, last4, kms_key_id from app.ai_api_key");
        assertThat(rows).hasSize(1);
        assertThat(new String((byte[]) rows.get(0).get("ciphertext"), StandardCharsets.UTF_8)).doesNotContain(KEY_A);
        assertThat(rows.get(0).get("kms_key_id")).isEqualTo("test-kms-key");
    }

    @Test
    void 작업에는_기능별_모델_다음_기본_모델을_싣고_키는_싣지_않는다() {
        Long version = service.update(ADMIN, update("anthropic", "claude-sonnet-5-5", Map.of("report", "claude-opus-5-5"),
                KEY_A, PASSWORD)).version();

        assertThat(service.llmFor(JobType.REPORT)).isEqualTo(new LlmRef(version, "anthropic", "claude-opus-5-5"));
        assertThat(service.llmFor(JobType.CARD_PLAN)).isEqualTo(new LlmRef(version, "anthropic", "claude-sonnet-5-5"));
        assertThat(service.llmFor(JobType.DATA_SYNC).model()).isEqualTo("claude-sonnet-5-5");
    }

    @Test
    void 키_조회는_버전의_키를_풀어_돌려주고_맥락이_다르면_풀지_못한다() {
        Long version = service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, PASSWORD)).version();

        AiKeyResponse key = service.keyFor(version, "10.0.0.1");
        assertThat(key.apiKey()).isEqualTo(KEY_A);
        assertThat(key.provider()).isEqualTo("anthropic");
        assertThat(key.toString()).doesNotContain(KEY_A);
        assertThat(cipher.decryptCalls).isPositive();
        assertThatThrownBy(() -> service.keyFor(987_654L, "10.0.0.1")).satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
    }

    @Test
    void 모델만_바꾸면_비밀번호_없이_같은_키를_쓰고_제공자를_바꾸려면_키가_필요하다() {
        Long first = service.update(ADMIN, update("anthropic", "m1", Map.of(), KEY_A, PASSWORD)).version();

        Long second = service.update(ADMIN, update("anthropic", "m2", Map.of(), null, null)).version();
        assertThat(second).isGreaterThan(first);
        assertThat(service.keyFor(second, "x").apiKey()).isEqualTo(KEY_A);
        assertThat(service.keyFor(first, "x").apiKey()).isEqualTo(KEY_A);   // 같은 키라 이미 보낸 작업도 계속 받는다

        assertThatThrownBy(() -> service.update(ADMIN, update("openai", "gpt-x", Map.of(), null, PASSWORD)))
                .satisfies(code(ErrorCode.AI_SETTING_KEY_REQUIRED));
    }

    @Test
    void 처음_켤_때는_키가_필요하고_키를_넣을_때는_비밀번호가_맞아야_한다() {
        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m", Map.of(), null, PASSWORD)))
                .satisfies(code(ErrorCode.AI_SETTING_KEY_REQUIRED));
        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, null)))
                .satisfies(code(ErrorCode.PASSWORD_MISMATCH));
        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, "wrong")))
                .satisfies(code(ErrorCode.PASSWORD_MISMATCH));
        assertThat(jdbc.queryForObject("select count(*) from app.ai_api_key", Integer.class)).isZero();
    }

    @Test
    void 새_키를_넣으면_이전_키를_폐기해_이전_버전으로는_키를_받지_못한다() {
        Long first = service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, PASSWORD)).version();
        Long second = service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_B, PASSWORD)).version();

        assertThat(service.keyFor(second, "x").apiKey()).isEqualTo(KEY_B);
        assertThatThrownBy(() -> service.keyFor(first, "x")).satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
    }

    @Test
    void 끄면_키를_폐기하고_env로_돈다() {
        Long version = service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, PASSWORD)).version();

        assertThatThrownBy(() -> service.disable(ADMIN, new AiSettingDisableRequest("wrong")))
                .satisfies(code(ErrorCode.PASSWORD_MISMATCH));
        AiSettingResponse off = service.disable(ADMIN, new AiSettingDisableRequest(PASSWORD));

        assertThat(off.source()).isEqualTo("env");
        assertThat(service.llmFor(JobType.ANALYSIS)).isNull();
        assertThatThrownBy(() -> service.keyFor(version, "x")).satisfies(code(ErrorCode.RESOURCE_NOT_FOUND));
        assertThat(service.history()).extracting("enabled").containsExactly(false, true);
    }

    @Test
    void KMS가_없으면_키를_등록하지_못한다() {
        cipher.enabled = false;

        assertThat(service.current().keyRegistrationAvailable()).isFalse();
        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, PASSWORD)))
                .satisfies(code(ErrorCode.AI_SETTING_ENCRYPTION_UNAVAILABLE));
    }

    @Test
    void 모르는_기능_틀린_모델_이름_틀린_제공자는_거절한다() {
        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m", Map.of("chat", "x"), KEY_A, PASSWORD)))
                .satisfies(code(ErrorCode.INVALID_INPUT));
        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m", Map.of("report", "bad model!"), KEY_A, PASSWORD)))
                .satisfies(code(ErrorCode.INVALID_INPUT));
        assertThatThrownBy(() -> service.update(ADMIN, update("gemini", "m", Map.of(), KEY_A, PASSWORD)))
                .satisfies(code(ErrorCode.INVALID_INPUT));
    }

    @Test
    void 연결_확인은_키를_비우면_저장된_키로_ai에_묻는다() {
        assertThatThrownBy(() -> service.test(new AiSettingTestRequest("anthropic", "m", null)))
                .satisfies(code(ErrorCode.AI_SETTING_KEY_REQUIRED));
        service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, PASSWORD));

        assertThat(service.test(new AiSettingTestRequest("anthropic", "m2", null)).ok()).isTrue();
        assertThat(ai.requests).extracting(LlmTestRequest::apiKey).containsExactly(KEY_A);
        assertThat(service.test(new AiSettingTestRequest("anthropic", "m2", KEY_B)).ok()).isTrue();
        assertThat(ai.requests.get(1).apiKey()).isEqualTo(KEY_B);
    }

    @Test
    void 짧은_키는_뒤_4자리가_원문이_되므로_거절한다() {
        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m", Map.of(), "abcd", PASSWORD)))
                .satisfies(code(ErrorCode.INVALID_INPUT));
        assertThatThrownBy(() -> service.test(new AiSettingTestRequest("anthropic", "m", "short-key")))
                .satisfies(code(ErrorCode.INVALID_INPUT));
        assertThat(jdbc.queryForObject("select count(*) from app.ai_api_key", Integer.class)).isZero();
    }

    @Test
    void 비밀번호를_확인하는_사이_다른_관리자가_끄면_저장하지_않고_S005() {
        service.update(ADMIN, update("anthropic", "m1", Map.of(), KEY_A, PASSWORD));
        // 제공자를 바꾸며 새 키를 넣는 동안(비밀번호 확인 중) 다른 관리자가 설정을 끈다
        passwords.duringCheck = () -> service.disable(2L, new AiSettingDisableRequest(PASSWORD));

        assertThatThrownBy(() -> service.update(ADMIN, update("anthropic", "m2", Map.of(), KEY_B, PASSWORD)))
                .satisfies(code(ErrorCode.AI_SETTING_CHANGED));
        assertThat(service.current().source()).isEqualTo("env");   // 꺼진 그대로이고, 폐기된 키를 가리키는 켠 설정이 생기지 않는다
        assertThat(jdbc.queryForObject("select count(*) from app.ai_api_key where revoked_at is null", Integer.class)).isZero();
    }

    @Test
    void 이력은_키를_한_번에_읽어_뒤_4자리를_붙인다() {
        service.update(ADMIN, update("anthropic", "m1", Map.of(), KEY_A, PASSWORD));
        service.update(ADMIN, update("anthropic", "m2", Map.of(), null, null));
        service.update(ADMIN, update("anthropic", "m3", Map.of(), KEY_B, PASSWORD));

        assertThat(service.history()).extracting("keyLast4").containsExactly("2222", "1111", "1111");
    }

    @Test
    void 복호화가_실패해도_예외를_그대로_올린다() {
        Long version = service.update(ADMIN, update("anthropic", "m", Map.of(), KEY_A, PASSWORD)).version();
        jdbc.update("update app.ai_api_key set ciphertext = ?", (Object) "broken|x".getBytes(StandardCharsets.UTF_8));

        assertThatThrownBy(() -> service.keyFor(version, "10.0.0.9")).isInstanceOf(IllegalStateException.class);
    }

    @TestConfiguration
    static class Fakes {
        @Bean
        FakeCipher secretCipher() {
            return new FakeCipher();
        }

        @Bean
        FakePasswords passwordChecker() {
            return new FakePasswords();
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        @Bean
        FakeAi pythonAiClient() {
            return new FakeAi();
        }
    }

    /** 비밀번호가 PASSWORD일 때만 통과하는 가짜 auth. duringCheck가 있으면 확인하는 동안 한 번 실행한다(다른 관리자의 동시 변경 흉내). */
    static class FakePasswords implements PasswordChecker {
        Runnable duringCheck;

        @Override
        public void verify(Long userId, String password) {
            Runnable hook = duringCheck;
            duringCheck = null;
            if (hook != null) {
                hook.run();
            }
            if (!PASSWORD.equals(password)) {
                throw new BusinessException(ErrorCode.PASSWORD_MISMATCH);
            }
        }
    }

    /** 맥락까지 묶어 되돌릴 수 있게 바꾸는 가짜 KMS. 맥락이 다르면 실패한다(KMS와 같다). */
    static class FakeCipher implements SecretCipher {
        boolean enabled = true;
        int decryptCalls;

        @Override
        public boolean enabled() {
            return enabled;
        }

        @Override
        public String keyId() {
            return "test-kms-key";
        }

        @Override
        public byte[] encrypt(String plaintext, Map<String, String> context) {
            String sealed = new TreeMap<>(context) + "|" + Base64.getEncoder().encodeToString(
                    new StringBuilder(plaintext).reverse().toString().getBytes(StandardCharsets.UTF_8));
            return sealed.getBytes(StandardCharsets.UTF_8);
        }

        @Override
        public String decrypt(byte[] ciphertext, Map<String, String> context) {
            decryptCalls++;
            String[] parts = new String(ciphertext, StandardCharsets.UTF_8).split("\\|", 2);
            if (!parts[0].equals(new TreeMap<>(context).toString())) {
                throw new IllegalStateException("맥락이 다르다");
            }
            return new StringBuilder(new String(Base64.getDecoder().decode(parts[1]), StandardCharsets.UTF_8)).reverse().toString();
        }
    }

    /** 연결 확인만 받는 가짜 ai. */
    static class FakeAi extends PythonAiClientStub {
        final List<LlmTestRequest> requests = new ArrayList<>();

        @Override
        public LlmTestResult testLlm(LlmTestRequest request) {
            requests.add(request);
            return new LlmTestResult(true, null);
        }
    }
}
