package com.telescope.common.event;

import com.telescope.common.CommonTestApplication;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.ApplicationContext;
import org.springframework.kafka.listener.RecordInterceptor;

import static org.assertj.core.api.Assertions.assertThat;

/** Kafka 주소가 없으면(환경변수 없음·빈 값) Kafka 없이 뜨고 공통 빈이 생기지 않는다(#213). */
class KafkaDisabledTest {

    @Nested
    @SpringBootTest(classes = CommonTestApplication.class, properties = "spring.kafka.bootstrap-servers=")
    class 빈_값이면 {

        @Autowired ApplicationContext context;

        @Test
        void 발행기와_인터셉터가_없다() {
            assertThat(context.getBeanNamesForType(EventPublisher.class)).isEmpty();
            assertThat(context.getBeanNamesForType(RecordInterceptor.class)).isEmpty();
        }
    }

    @Nested
    @SpringBootTest(classes = CommonTestApplication.class)
    class 설정이_없으면 {

        @Autowired ApplicationContext context;

        @Test
        void 발행기가_없다() {
            assertThat(context.getBeanNamesForType(EventPublisher.class)).isEmpty();
        }
    }
}
