package com.telescope.common.event;

import org.springframework.boot.autoconfigure.condition.ConditionOutcome;
import org.springframework.boot.autoconfigure.condition.SpringBootCondition;
import org.springframework.boot.context.properties.bind.Bindable;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.context.annotation.ConditionContext;
import org.springframework.context.annotation.Conditional;
import org.springframework.core.type.AnnotatedTypeMetadata;
import org.springframework.util.StringUtils;

import java.lang.annotation.Documented;
import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * Kafka 주소({@code spring.kafka.bootstrap-servers})가 비어 있지 않을 때만 켠다. 서비스는
 * {@code spring.kafka.bootstrap-servers: ${KAFKA_BOOTSTRAP_SERVERS:}}로 주소를 받으므로, 환경변수가 없으면 Kafka 없이 뜬다.
 * Kafka를 쓰는 서비스의 리스너·발행 코드도 이 조건을 붙인다.
 */
@Retention(RetentionPolicy.RUNTIME)
@Target({ElementType.TYPE, ElementType.METHOD})
@Documented
@Conditional(ConditionalOnKafka.KafkaConfiguredCondition.class)
public @interface ConditionalOnKafka {

    /**
     * 주소 설정에 공백이 아닌 주소가 하나라도 있는지 본다. 빈 문자열도 "설정 없음"으로 본다(기본 조건은 빈 문자열을 켜짐으로 본다).
     * 쉼표로 이은 문자열과 YAML 목록({@code bootstrap-servers[0]}) 모두 {@code KafkaProperties}처럼 목록으로 묶어 읽는다.
     */
    class KafkaConfiguredCondition extends SpringBootCondition {

        static final String PROPERTY = "spring.kafka.bootstrap-servers";

        /** 주소가 있으면 켠다. */
        @Override
        public ConditionOutcome getMatchOutcome(ConditionContext context, AnnotatedTypeMetadata metadata) {
            boolean configured = Binder.get(context.getEnvironment())
                    .bind(PROPERTY, Bindable.listOf(String.class))
                    .map(servers -> servers.stream().anyMatch(StringUtils::hasText))
                    .orElse(false);
            return configured
                    ? ConditionOutcome.match(PROPERTY + " 설정됨")
                    : ConditionOutcome.noMatch(PROPERTY + " 없음: Kafka 없이 기동");
        }
    }
}
