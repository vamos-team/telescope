package com.telescope.research.aisetting.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.aisetting.dto.AiKeyResponse;
import com.telescope.research.aisetting.dto.AiSettingDisableRequest;
import com.telescope.research.aisetting.dto.AiSettingHistoryResponse;
import com.telescope.research.aisetting.dto.AiSettingResponse;
import com.telescope.research.aisetting.dto.AiSettingTestRequest;
import com.telescope.research.aisetting.dto.AiSettingTestResponse;
import com.telescope.research.aisetting.dto.AiSettingUpdateRequest;
import com.telescope.research.aisetting.entity.AiApiKey;
import com.telescope.research.aisetting.entity.AiSetting;
import com.telescope.research.aisetting.repository.AiApiKeyRepository;
import com.telescope.research.aisetting.repository.AiSettingRepository;
import com.telescope.research.infra.auth.PasswordChecker;
import com.telescope.research.infra.kms.SecretCipher;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.LlmRef;
import com.telescope.research.infra.python.LlmTestRequest;
import com.telescope.research.infra.python.LlmTestResult;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobLlmResolver;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.util.StringUtils;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

import java.time.Clock;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.TreeMap;
import java.util.UUID;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * 관리자 AI 설정(#986, docs/backend/admin-ai-settings.md). 설정은 버전으로 쌓고(D3), API 키는 KMS로 암호화해 둔다(D2).
 *
 * <p>작업 요청에는 {@link #llmFor}로 설정 버전·제공자·모델만 싣고, ai는 {@link #keyFor}(내부 API)로 키를 받는다(D1).
 * 키 원문은 응답으로만 돌려주고 저장·로그에 남기지 않는다.
 */
@Slf4j
@Service
public class AiSettingService implements JobLlmResolver {

    static final String OPENAI = "openai";
    static final String ANTHROPIC = "anthropic";
    static final String SOURCE_ADMIN = "admin";
    static final String SOURCE_ENV = "env";
    private static final Pattern MODEL = Pattern.compile(AiSettingUpdateRequest.MODEL_PATTERN);
    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final TypeReference<Map<String, String>> MODELS = new TypeReference<>() { };

    private final AiSettingRepository settings;
    private final AiApiKeyRepository keys;
    private final SecretCipher cipher;
    private final PasswordChecker passwords;
    private final PythonAiClient aiClient;
    private final Clock clock;
    private final TransactionTemplate tx;

    public AiSettingService(AiSettingRepository settings, AiApiKeyRepository keys, SecretCipher cipher,
                            PasswordChecker passwords, PythonAiClient aiClient, Clock clock, TransactionTemplate tx) {
        this.settings = settings;
        this.keys = keys;
        this.cipher = cipher;
        this.passwords = passwords;
        this.aiClient = aiClient;
        this.clock = clock;
        this.tx = tx;
    }

    /** 지금 설정. 꺼져 있거나 저장한 적이 없으면 {@code env}(각 서버 env로 돈다). 권한: 관리자. */
    @Transactional(readOnly = true)
    public AiSettingResponse current() {
        Optional<AiSetting> latest = settings.findTopByOrderByIdDesc().filter(AiSetting::isEnabled);
        if (latest.isEmpty()) {
            return new AiSettingResponse(SOURCE_ENV, null, null, null, Map.of(), null, null, null, cipher.enabled());
        }
        AiSetting s = latest.get();
        AiApiKey key = keys.findById(s.getApiKeyId()).orElseThrow();
        return new AiSettingResponse(SOURCE_ADMIN, s.getId(), s.getProvider(), s.getDefaultModel(), models(s),
                new AiSettingResponse.KeyInfo(key.getLast4(), key.getCreatedBy(), key.getCreatedAt()),
                s.getCreatedBy(), s.getCreatedAt(), cipher.enabled());
    }

    /**
     * 새 설정 버전을 저장한다. 권한: 관리자.
     *
     * <p>키를 넣거나, 제공자를 바꾸거나, 꺼진 설정을 켤 때는 비밀번호를 다시 확인한다(D5). 키를 넣지 않으면 지금 키를 그대로 쓰는데,
     * 키는 제공자마다 다르므로 처음 켤 때와 제공자를 바꿀 때는 키가 꼭 있어야 한다. 새 키를 넣으면 이전 키를 폐기한다(D3).
     *
     * <p>비밀번호 확인(auth)과 KMS 암호화는 트랜잭션 밖에서 먼저 한다. 그 뒤 짧은 쓰기 트랜잭션에서 잠금을 잡고, 처음 읽은 설정 버전이
     * 그대로인지 확인한 뒤 저장한다. 그사이 다른 관리자가 바꾸거나 껐으면 {@code S005}로 거절해, 폐기된 키를 가리키는 설정이 생기지 않게 한다.
     *
     * @throws BusinessException 값이 틀리면 {@code C001}, 키가 필요한데 없으면 {@code S003}, KMS 설정이 없으면 {@code S002},
     *                           비밀번호가 틀리면 {@code S001}, 그사이 설정이 바뀌었으면 {@code S005}
     */
    public AiSettingResponse update(Long userId, AiSettingUpdateRequest request) {
        String provider = provider(request.provider());
        Map<String, String> models = validModels(request.models());
        String apiKey = validKey(request.apiKey());
        Optional<AiSetting> latest = settings.findTopByOrderByIdDesc();
        Long seenVersion = latest.map(AiSetting::getId).orElse(null);
        Optional<AiSetting> current = latest.filter(AiSetting::isEnabled);
        boolean newKey = apiKey != null;
        boolean providerChanged = current.map(s -> !s.getProvider().equals(provider)).orElse(true);
        if (!newKey && providerChanged) {
            throw new BusinessException(ErrorCode.AI_SETTING_KEY_REQUIRED);
        }
        if (newKey || providerChanged) {
            verifyPassword(userId, request.password());
        }
        AiApiKey sealed = newKey ? encrypt(provider, apiKey, userId) : null;
        AiSetting saved = tx.execute(status -> {
            settings.lock();
            if (!Objects.equals(settings.findTopByOrderByIdDesc().map(AiSetting::getId).orElse(null), seenVersion)) {
                throw new BusinessException(ErrorCode.AI_SETTING_CHANGED);
            }
            Long apiKeyId;
            if (sealed != null) {
                current.flatMap(s -> keys.findById(s.getApiKeyId())).ifPresent(k -> k.revoke(LocalDateTime.now(clock)));
                apiKeyId = keys.save(sealed).getId();
            } else {
                apiKeyId = current.orElseThrow().getApiKeyId();
            }
            return settings.save(AiSetting.enabled(provider, request.defaultModel().trim(), JSON.writeValueAsString(models),
                    apiKeyId, userId));
        });
        log.info("관리자 AI 설정 저장: version={}, provider={}, by={}, newKey={}", saved.getId(), provider, userId, newKey);
        return current();
    }

    /**
     * 관리자 설정을 끈다. 키를 폐기하고 끈 버전을 쌓는다. 그 뒤 작업은 env로 돈다. 권한: 관리자.
     * 이미 꺼져 있으면 아무것도 쌓지 않는다. 비밀번호 확인은 트랜잭션 밖에서 하고, 저장과 같은 잠금 안에서 최신 설정을 끈다.
     *
     * @throws BusinessException 비밀번호가 틀리면 {@code S001}
     */
    public AiSettingResponse disable(Long userId, AiSettingDisableRequest request) {
        verifyPassword(userId, request.password());
        tx.executeWithoutResult(status -> {
            settings.lock();
            settings.findTopByOrderByIdDesc().filter(AiSetting::isEnabled).ifPresent(current -> {
                keys.findById(current.getApiKeyId()).ifPresent(k -> k.revoke(LocalDateTime.now(clock)));
                AiSetting saved = settings.save(AiSetting.disabled(userId));
                log.info("관리자 AI 설정 끔: version={}, by={}", saved.getId(), userId);
            });
        });
        return current();
    }

    /** 설정 버전 이력(최근 100개). 키는 뒤 4자리만, 키 정보는 한 번에 읽는다(N+1 없이). 권한: 관리자. */
    @Transactional(readOnly = true)
    public List<AiSettingHistoryResponse> history() {
        List<AiSetting> versions = settings.findTop100ByOrderByIdDesc();
        Map<Long, String> last4 = keys.findAllById(versions.stream().map(AiSetting::getApiKeyId).filter(Objects::nonNull)
                .collect(Collectors.toSet())).stream().collect(Collectors.toMap(AiApiKey::getId, AiApiKey::getLast4));
        return versions.stream().map(s -> new AiSettingHistoryResponse(s.getId(), s.isEnabled(), s.getProvider(),
                s.getDefaultModel(), models(s), s.getApiKeyId() == null ? null : last4.get(s.getApiKeyId()),
                s.getCreatedBy(), s.getCreatedAt())).toList();
    }

    /**
     * 저장 전 연결 확인(D8). 키를 비우면 지금 저장된 키(같은 제공자)로 시험한다. ai에 HTTP로 한 번 보내고 저장하지 않는다.
     * 트랜잭션 밖에서 ai를 기다린다(키는 조회 트랜잭션에서 먼저 풀어 둔다). 권한: 관리자.
     *
     * @throws BusinessException 시험할 키가 없으면 {@code S003}, ai에 닿지 못하면 {@code S004}
     */
    public AiSettingTestResponse test(AiSettingTestRequest request) {
        String provider = provider(request.provider());
        String typed = validKey(request.apiKey());
        String apiKey = typed != null ? typed : storedKey(provider);
        try {
            LlmTestResult result = aiClient.testLlm(new LlmTestRequest(provider, request.model().trim(), apiKey));
            return new AiSettingTestResponse(result.ok(), result.message());
        } catch (AiCallFailedException e) {
            throw new BusinessException(ErrorCode.AI_SETTING_DEPENDENCY_UNAVAILABLE);
        }
    }

    /**
     * 작업이 쓸 LLM 설정. 관리자 설정이 꺼져 있으면 {@code null}(ai는 env로 돈다). 기능별 모델 → 기본 모델 순서로 고른다(D7).
     * 키는 싣지 않는다(D1).
     */
    @Transactional(readOnly = true)
    public LlmRef llmFor(AiFeature feature) {
        return settings.findTopByOrderByIdDesc().filter(AiSetting::isEnabled)
                .map(s -> new LlmRef(s.getId(), s.getProvider(), models(s).getOrDefault(feature.key(), s.getDefaultModel())))
                .orElse(null);
    }

    /** 작업 종류의 기능으로 {@link #llmFor(AiFeature)}를 부른다. 작업을 보낼 때 {@code JobService}가 쓴다. */
    @Override
    @Transactional(readOnly = true)
    public LlmRef llmFor(JobType jobType) {
        return llmFor(AiFeature.forJob(jobType));
    }

    /**
     * 설정 버전의 API 키 원문(내부 API, D1·D6). ai가 작업을 실행할 때 부른다. 조회마다 로그를 남기되 키는 남기지 않는다.
     *
     * @param caller 호출한 곳(IP). 로그용
     * @throws BusinessException 없는 버전, 끈 버전, 폐기된 키면 {@code C002}(404)
     */
    // KMS 복호화(외부 호출)를 DB 트랜잭션 안에서 하지 않도록 트랜잭션을 걸지 않는다. 조회는 저장소가 각자 한다
    public AiKeyResponse keyFor(Long version, String caller) {
        AiSetting setting = settings.findById(version).filter(AiSetting::isEnabled)
                .orElseThrow(() -> notFoundKey(version, caller, "버전 없음"));
        AiApiKey key = keys.findById(setting.getApiKeyId()).filter(k -> !k.isRevoked())
                .orElseThrow(() -> notFoundKey(version, caller, "폐기된 키"));
        String plain;
        try {
            plain = cipher.decrypt(key.getCiphertext(), context(key.getKeyRef(), key.getProvider()));
        } catch (RuntimeException e) {
            // KMS 권한 오류·일시 장애도 감사 로그에 남긴다(키 원문 없이). 예외는 그대로 올린다
            log.warn("AI 키 조회: version={}, caller={}, result=복호화 실패({})", version, caller, e.getClass().getSimpleName());
            throw e;
        }
        log.info("AI 키 조회: version={}, caller={}, result=ok", version, caller);
        return new AiKeyResponse(key.getProvider(), plain);
    }

    private BusinessException notFoundKey(Long version, String caller, String reason) {
        log.warn("AI 키 조회: version={}, caller={}, result={}", version, caller, reason);
        return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
    }

    /** 저장된 키 원문(연결 확인용). 같은 제공자의 켠 설정이 없으면 {@code S003}. */
    String storedKey(String provider) {
        return settings.findTopByOrderByIdDesc().filter(AiSetting::isEnabled).filter(s -> s.getProvider().equals(provider))
                .flatMap(s -> keys.findById(s.getApiKeyId())).filter(k -> !k.isRevoked())
                .map(k -> cipher.decrypt(k.getCiphertext(), context(k.getKeyRef(), k.getProvider())))
                .orElseThrow(() -> new BusinessException(ErrorCode.AI_SETTING_KEY_REQUIRED));
    }

    /** 넣은 키를 다듬는다. 비면 {@code null}(지금 키를 쓴다), 너무 짧으면 {@code C001}(뒤 4자리가 원문이 되지 않게). */
    private static String validKey(String raw) {
        if (!StringUtils.hasText(raw)) {
            return null;
        }
        String key = raw.trim();
        if (key.length() < AiSettingUpdateRequest.MIN_KEY_LENGTH) {
            throw new BusinessException(ErrorCode.INVALID_INPUT,
                    "apiKey: " + AiSettingUpdateRequest.MIN_KEY_LENGTH + "자 이상이어야 합니다");
        }
        return key;
    }

    private void verifyPassword(Long userId, String password) {
        if (!StringUtils.hasText(password)) {
            throw new BusinessException(ErrorCode.PASSWORD_MISMATCH);
        }
        passwords.verify(userId, password);
    }

    /** 키를 KMS로 암호화한 새 키 행. KMS 설정이 없으면 {@code S002}(D4). */
    private AiApiKey encrypt(String provider, String apiKey, Long userId) {
        if (!cipher.enabled()) {
            throw new BusinessException(ErrorCode.AI_SETTING_ENCRYPTION_UNAVAILABLE);
        }
        UUID ref = UUID.randomUUID();
        byte[] ciphertext = cipher.encrypt(apiKey, context(ref, provider));
        String last4 = apiKey.length() <= 4 ? apiKey : apiKey.substring(apiKey.length() - 4);
        return AiApiKey.create(ref, provider, ciphertext, cipher.keyId(), last4, userId);
    }

    /** KMS 암호화 맥락(비밀이 아닌 값만). 복호화할 때 같아야 해서 암호문을 다른 행으로 옮겨 쓸 수 없다. */
    static Map<String, String> context(UUID keyRef, String provider) {
        return Map.of("purpose", "ai-api-key", "keyRef", keyRef.toString(), "provider", provider);
    }

    private static String provider(String raw) {
        String p = raw == null ? "" : raw.trim().toLowerCase();
        if (!p.equals(OPENAI) && !p.equals(ANTHROPIC)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "provider: openai 또는 anthropic이어야 합니다");
        }
        return p;
    }

    /** 기능 이름과 모델 이름을 검사한다. 빈 값은 빼서 기본 모델을 따르게 한다. 순서를 고정해 저장한다. */
    private static Map<String, String> validModels(Map<String, String> raw) {
        Map<String, String> out = new TreeMap<>();
        if (raw == null) {
            return out;
        }
        raw.forEach((feature, model) -> {
            if (AiFeature.of(feature).isEmpty()) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "models: 모르는 기능입니다: " + feature);
            }
            if (!StringUtils.hasText(model)) {
                return;
            }
            if (!MODEL.matcher(model.trim()).matches()) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "models." + feature + ": 모델 이름 형식이 올바르지 않습니다");
            }
            out.put(feature, model.trim());
        });
        return out;
    }

    private static Map<String, String> models(AiSetting s) {
        return JSON.readValue(s.getModels(), MODELS);
    }
}
