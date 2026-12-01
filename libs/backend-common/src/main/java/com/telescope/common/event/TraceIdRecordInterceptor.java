package com.telescope.common.event;

import com.telescope.common.web.RequestIdFilter;
import org.apache.kafka.clients.consumer.Consumer;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.common.header.Header;
import org.slf4j.MDC;
import org.springframework.kafka.listener.RecordInterceptor;

import java.nio.charset.StandardCharsets;

/**
 * 받은 메시지의 추적 ID 헤더를 처리하는 동안 로그의 {@code requestId}로 둔다. 보낸 쪽 요청과 받는 쪽 처리를 같은 ID로 묶는다.
 * 헤더가 없거나(다른 생산자) 비어 있으면 아무것도 넣지 않는다.
 */
public class TraceIdRecordInterceptor implements RecordInterceptor<Object, Object> {

    /** 처리 전에 헤더의 추적 ID를 로그 문맥에 넣는다. 레코드는 그대로 돌려준다. */
    @Override
    public ConsumerRecord<Object, Object> intercept(ConsumerRecord<Object, Object> record, Consumer<Object, Object> consumer) {
        Header header = record.headers().lastHeader(EventPublisher.TRACE_ID_HEADER);
        if (header != null && header.value() != null && header.value().length > 0) {
            MDC.put(RequestIdFilter.MDC_KEY, new String(header.value(), StandardCharsets.UTF_8));
        }
        return record;
    }

    /** 처리가 끝나면(성공·실패 모두) 로그 문맥에서 뺀다. 다음 메시지에 섞이지 않게 한다. */
    @Override
    public void afterRecord(ConsumerRecord<Object, Object> record, Consumer<Object, Object> consumer) {
        MDC.remove(RequestIdFilter.MDC_KEY);
    }
}
