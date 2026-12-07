package com.telescope.research.claim.service;

import com.telescope.research.claim.entity.ClaimRun;
import com.telescope.research.claim.repository.ClaimRunRepository;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;

import java.time.LocalDate;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** 주장 결과의 근거 재확인(#498): 범위는 research가 고정한 고른 카드와 비교 카드의 원본 표, 기준 시점은 cites[]의 발행일. */
class ClaimResultHandlerTest {

    private static final String CARDS = """
            {"quarter":"2026년 1분기","links":[],"cards":[
              {"id":"t1","kind":"table","tableId":"SKT_is","rows":[3],"cols":[0,1]},
              {"id":"t2","kind":"table","tableId":"KT_is","rows":[1],"cols":[0]},
              {"id":"t3","kind":"table","tableId":"LGU_is","rows":[2],"cols":[0]},
              {"id":"c1","kind":"compare","sources":["t2"]}
            ]}""";

    private final ClaimRunRepository repository = mock(ClaimRunRepository.class);
    private final ClaimResultHandler handler = new ClaimResultHandler(repository);

    /** t1·c1을 고르고 문서 41을 허용한 실행. c1의 원본 t2도 범위다. t3는 고르지 않았다. */
    private ClaimRun run() {
        ClaimRun run = ClaimRun.start(5L, 10L, CARDS, LocalDate.of(2026, 3, 31), null, "[41]", 7L, 1L, "주장",
                "[\"t1\",\"c1\"]");
        when(repository.findByJobId(7L)).thenReturn(Optional.of(run));
        return run;
    }

    private static Map<String, Object> cite(String cite, String date) {
        return Map.of("cite", cite, "publishedDate", date);
    }

    private static Map<String, Object> result(List<Map<String, Object>> support, List<Map<String, Object>> cites,
                                              String body, Map<String, Object> meta) {
        Map<String, Object> claim = new HashMap<>();
        claim.put("statement", "주장 문장");
        claim.put("support", support);
        claim.put("against", List.of());
        claim.put("gaps", List.of());
        claim.put("body", body);
        claim.put("cites", cites);
        return Map.of("schemaVersion", 1, "claim", claim, "meta", meta);
    }

    @Test
    void 고른_표와_비교_카드의_원본_표와_허용_문서는_남기고_고르지_않은_표와_기준_시점_뒤는_뺀다() {
        ClaimRun run = run();
        handler.saveResult(7L, result(
                List.of(Map.of("text", "a", "cites", List.of("[SKT_is#r3c0]", "[LGU_is#r2c0]")),
                        Map.of("text", "b", "cites", List.of("[KT_is#r1c0]")),
                        Map.of("text", "c", "cites", List.of("[doc:41]")),
                        Map.of("text", "d", "cites", List.of("[SKT_is#r3c1]"))),
                List.of(cite("[SKT_is#r3c0]", "2026-03-10"), cite("[KT_is#r1c0]", "2026-03-10"),
                        cite("[doc:41]", "2026-02-10"), cite("[LGU_is#r2c0]", "2026-03-10"),
                        cite("[SKT_is#r3c1]", "2026-04-01")),
                "값은 [SKT_is#r3c0]이다.", Map.of("usedCardIds", List.of("t1", "c1"),
                        "expandedSourceCardIds", List.of("t2"))));

        JsonNode claim = ClaimJson.read(run.getResult()).path("claim");
        assertThat(claim.path("support")).hasSize(3);  // d는 기준 시점 뒤 근거만 있어 빠진다
        assertThat(claim.path("support").get(0).path("cites")).hasSize(1);  // 고르지 않은 t3 근거는 빠진다
        assertThat(claim.path("cites")).hasSize(3);
        // cites[]의 LGU·기준 시점 뒤 SKT 2개 + 항목 a의 LGU + 항목 d의 기준 시점 뒤 SKT
        assertThat(run.getDroppedCiteCount()).isEqualTo(4);
    }

    @Test
    void 워커가_고르지_않은_카드를_썼다고_하면_완료하지_않는다() {
        run();
        assertThatThrownBy(() -> handler.saveResult(7L, result(List.of(), List.of(), "",
                Map.of("usedCardIds", List.of("t3")))))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("usedCardIds");
        assertThatThrownBy(() -> handler.saveResult(7L, result(List.of(), List.of(), "",
                Map.of("expandedSourceCardIds", List.of("t3")))))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("expandedSourceCardIds");
    }

    @Test
    void 단락에_범위_밖_근거가_남아_있으면_완료하지_않는다() {
        run();
        assertThatThrownBy(() -> handler.saveResult(7L, result(List.of(), List.of(cite("[SKT_is#r3c0]", "2026-03-10")),
                "값은 [LGU_is#r2c0]이다.", Map.of())))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("단락");
    }

    @Test
    void cites에_없는_근거는_발행일을_알_수_없어_항목에서도_뺀다() {
        ClaimRun run = run();
        handler.saveResult(7L, result(List.of(Map.of("text", "a", "cites", List.of("[SKT_is#r3c0]"))), List.of(),
                "", Map.of()));

        assertThat(ClaimJson.read(run.getResult()).path("claim").path("support")).isEmpty();
        assertThat(run.getDroppedCiteCount()).isEqualTo(1);
    }

    @Test
    void claim이_없거나_목록_자리에_목록이_아니면() {
        run();
        assertThatThrownBy(() -> handler.saveResult(7L, Map.of("schemaVersion", 1)))
                .isInstanceOf(IllegalStateException.class);

        ClaimRun run = run();
        Map<String, Object> claim = new HashMap<>();
        claim.put("statement", "주장");
        claim.put("support", "목록 아님");
        claim.put("cites", List.of());
        handler.saveResult(7L, Map.of("schemaVersion", 1, "claim", claim));
        assertThat(ClaimJson.read(run.getResult()).path("claim").path("support").isArray()).isTrue();
        assertThat(run.getDroppedCiteCount()).isEqualTo(1);
    }
}
