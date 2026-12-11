package com.telescope.research.analystinsight.service;

import com.telescope.research.datasync.event.DataVersionActivated;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.task.SimpleAsyncTaskExecutor;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import java.util.concurrent.Executor;

/**
 * 새 판이 활성화되면 둘러보기 연간 애널리스트 Agent를 만드는 배치(#669, analyst-view.md I3).
 *
 * <p>적재 결과를 저장한 트랜잭션이 커밋된 뒤에만 돈다. 커밋 직후 단계에서 바로 DB를 쓰면 끝난 트랜잭션에 섞이므로, 생성은 따로 된
 * 스레드에서 새 트랜잭션으로 한다. 실패해도 적재 결과에는 영향이 없고 로그만 남긴다(관리자가 다시 실행할 수 있다).
 */
@Slf4j
@Component
public class AnalystInsightBatch {

    private final AnalystInsightService service;
    private final AnalystInsightProperties properties;
    private final Executor executor;

    @Autowired
    public AnalystInsightBatch(AnalystInsightService service, AnalystInsightProperties properties) {
        this(service, properties, new SimpleAsyncTaskExecutor("analyst-insight-"));
    }

    /** 테스트가 실행기를 바꿔 끼울 수 있게 둔다(같은 스레드에서 바로 돌리기 등). */
    AnalystInsightBatch(AnalystInsightService service, AnalystInsightProperties properties, Executor executor) {
        this.service = service;
        this.properties = properties;
        this.executor = executor;
    }

    /** 새 판이 활성화되면 켜진 상장사 × 연도를 만든다. 설정으로 끌 수 있다({@code app.analyst-insight.auto-generate}). */
    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
    public void onActivated(DataVersionActivated event) {
        if (!properties.autoGenerateEnabled()) {
            return;
        }
        executor.execute(() -> {
            try {
                service.generateForActivated(event.dataVersionId());
            } catch (RuntimeException e) {
                log.error("연간 애널리스트 Agent 배치에 실패했다: dataVersionId={}", event.dataVersionId(), e);
            }
        });
    }
}
