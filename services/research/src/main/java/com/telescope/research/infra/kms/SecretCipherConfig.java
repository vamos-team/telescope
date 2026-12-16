package com.telescope.research.infra.kms;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.util.StringUtils;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.kms.KmsClient;

/**
 * {@link SecretCipher} 구현을 고른다(#986).
 * <ul>
 *   <li>{@code app.ai-settings.kms-key-id}(환경변수 {@code AI_SETTINGS_KMS_KEY_ID})가 있으면 {@link KmsSecretCipher}.</li>
 *   <li>없거나 비어 있으면 {@link DisabledSecretCipher}. 관리자 키 등록을 막고 env(#983)로만 돈다(D4).</li>
 * </ul>
 */
@Configuration
public class SecretCipherConfig {

    /**
     * 키 ID가 있으면 KMS, 없으면 꺼진 구현을 만든다. KMS 클라이언트는 이 빈만 쓰므로 여기서 함께 만든다.
     *
     * @throws IllegalStateException 키 ID는 있는데 리전이 비어 있을 때. 잘못된 배포 설정을 기동 시점에 알린다
     */
    @Bean
    SecretCipher secretCipher(@Value("${app.ai-settings.kms-key-id:}") String keyId,
                              @Value("${app.ai-settings.kms-region:}") String region) {
        if (!StringUtils.hasText(keyId)) {
            return new DisabledSecretCipher();
        }
        if (!StringUtils.hasText(region)) {
            throw new IllegalStateException("AI_SETTINGS_KMS_KEY_ID가 설정됐지만 AWS_REGION이 비어 있습니다.");
        }
        return new KmsSecretCipher(KmsClient.builder().region(Region.of(region)).build(), keyId.trim());
    }
}
