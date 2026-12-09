package com.telescope.research.analystinsight.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analysis.service.AsOfDate;
import com.telescope.research.analystinsight.dto.AnalystInsightToCanvasRequest;
import com.telescope.research.analystinsight.dto.AnalystInsightToCanvasRequest.TableCard;
import com.telescope.research.analystinsight.entity.AnalystInsightRun;
import com.telescope.research.analystinsight.repository.AnalystInsightRunRepository;
import com.telescope.research.analystview.dto.AnalystViewStartResponse;
import com.telescope.research.analystview.entity.AnalystViewRun;
import com.telescope.research.analystview.repository.AnalystViewRunRepository;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import com.telescope.research.summary.service.SummaryJson;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 둘러보기 연간 애널리스트 Agent 결과를 캔버스의 애널리스트 Agent 실행으로 옮긴다(#679, analyst-view.md I11~I14).
 *
 * <p>AI를 다시 부르지 않는다. 연간 결과를 그 캔버스의 실행({@code analyst_view_run})으로 복사하고, 함께 놓을 근거 표 카드를
 * 고른 카드로 남긴다. 화면은 돌려받은 실행 번호로 {@code add_analyst_view} · 표 카드 {@code add_card} · {@code add_link}를 한
 * 묶음으로 보낸다. 그러면 카드 조회 · 다시 생성 · 근거 바뀜 판정이 캔버스에서 실행한 것과 똑같이 동작한다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AnalystInsightTransfer {

    /** 표 셀 cite {@code [표ID#r행c열]}. */
    private static final Pattern TABLE_CELL_CITE = Pattern.compile("^\\[(\\d{14}:[A-Za-z0-9_]+)#r(\\d+)c(\\d+)]$");

    private final AnalystInsightRunRepository insightRepository;
    private final AnalystViewRunRepository viewRepository;
    private final CanvasClient canvasClient;
    private final JobService jobService;
    private final TransactionTemplate tx;

    /**
     * 연간 결과를 캔버스로 옮긴다.
     *
     * @param source 요청을 보낸 곳({@code web}·{@code stela}). 표시용
     * @return 옮겨 만든 캔버스 실행. 작업은 이미 성공 상태다
     * @throws BusinessException 연간 실행·캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 보기 권한이면
     *                           {@code K002}, 결과가 아직 없으면 {@code P006}, 연간 결과의 기준 시점이 캔버스 기준 시점보다
     *                           뒤면 {@code P007}, 카드가 많거나 ID가 겹치거나 UUID가 아니거나 이미 캔버스에 있거나 근거 표 셀
     *                           밖이면 {@code C001}, 캔버스 분기 형식이 다르면 {@code C999}
     */
    public AnalystViewStartResponse toCanvas(Long userId, Long insightId, AnalystInsightToCanvasRequest request,
                                             String source) {
        AnalystInsightRun insight = insightRepository.findById(insightId).orElseThrow(() ->
                new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "연간 애널리스트 Agent 결과를 찾을 수 없습니다: " + insightId));
        if (insight.getResult() == null) {
            throw new BusinessException(ErrorCode.ANALYST_INSIGHT_NOT_READY);
        }
        JsonNode result = SummaryJson.read(insight.getResult());
        List<TableCard> cards = request.cards();
        requireCards(cards, result.path("evidenceTables"));

        Long canvasId = request.canvasId();
        canvasClient.requireEdit(canvasId, userId);
        CanvasSnapshotResponse snapshot = canvasClient.snapshot(canvasId, userId);
        List<Map<String, Object>> canvasCards = new ArrayList<>(Objects.requireNonNullElse(snapshot.cards(), List.of()));
        List<Map<String, Object>> links = Objects.requireNonNullElse(snapshot.links(), List.of());
        Set<Object> existing = new HashSet<>(canvasCards.stream().map(c -> c.get("id")).toList());
        if (cards.stream().anyMatch(c -> existing.contains(c.id()))) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "이미 캔버스에 있는 카드 ID입니다. 새 카드 ID로 다시 보내 주세요.");
        }
        LocalDate asOfDate = AsOfDate.fromQuarter(snapshot.quarter()).orElseThrow(() -> {
            log.error("캔버스 분기 형식이 달라 기준 시점을 정하지 못했다: canvasId={}, quarter={}", canvasId, snapshot.quarter());
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR, "캔버스 분기를 읽지 못해 옮길 수 없습니다.");
        });
        // 캔버스는 기준 시점 이전 자료만 쓴다. 연간 결과가 그보다 뒤의 자료로 만든 것이면 옮기지 않는다(I12)
        if (insight.getAsOfDate().isAfter(asOfDate)) {
            throw new BusinessException(ErrorCode.ANALYST_INSIGHT_AFTER_CANVAS);
        }

        // 근거 스냅샷은 지금 캔버스에 놓을 표 카드를 더한 상태다(화면이 같은 묶음으로 놓는다)
        cards.forEach(c -> canvasCards.add(tableCard(c)));
        List<String> selected = cards.stream().map(TableCard::id).toList();
        String copied = SummaryJson.write(canvasResult(result, cards, insight.getId()));

        AnalystViewStartResponse response = Objects.requireNonNull(tx.execute(status -> {
            Long jobId = jobService.createSucceeded(JobType.ANALYST_VIEW).getId();
            AnalystViewRun run = AnalystViewRun.start(canvasId, snapshot.lastSeq(),
                    SummaryJson.write(snapshotJson(snapshot.quarter(), canvasCards, links)), asOfDate,
                    insight.getDataVersionId(), insight.getAllowedDocuments(), SummaryJson.write(selected),
                    insight.getCompany(), jobId, userId, source);
            run.markCopiedFrom(insight.getId());
            run.complete(copied, 0);
            return new AnalystViewStartResponse(jobId, viewRepository.save(run).getId());
        }));
        log.info("연간 애널리스트 Agent 결과를 캔버스로 옮겼다: analystInsightRunId={}, canvasId={}, analystViewRunId={}",
                insight.getId(), canvasId, response.analystViewId());
        return response;
    }

    /** 카드 수 · ID · 표 셀 범위를 본다. 각 카드의 행 · 열은 같은 표의 근거 표 셀 안이어야 한다(I13). */
    private static void requireCards(List<TableCard> cards, JsonNode evidenceTables) {
        if (cards.size() > AnalystInsightToCanvasRequest.CARDS_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT,
                    "한 번에 놓을 수 있는 표 카드는 최대 " + AnalystInsightToCanvasRequest.CARDS_MAX + "장입니다.");
        }
        Set<String> ids = new HashSet<>();
        for (TableCard card : cards) {
            if (!isUuid(card.id()) || !ids.add(card.id())) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "표 카드 ID는 서로 다른 UUID여야 합니다.");
            }
            if (card.rows().isEmpty() || card.cols().isEmpty() || !covered(card, evidenceTables)) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "표 카드는 결과의 근거 표 셀 안에서만 놓을 수 있습니다.");
            }
        }
    }

    /** 같은 표 ID의 근거 표 셀 하나가 카드의 행 · 열을 모두 담는지. */
    private static boolean covered(TableCard card, JsonNode evidenceTables) {
        for (JsonNode t : evidenceTables) {
            if (card.tableId().equals(t.path("tableId").asString(""))
                    && ints(t.path("rows")).containsAll(card.rows()) && ints(t.path("cols")).containsAll(card.cols())) {
                return true;
            }
        }
        return false;
    }

    /**
     * 연간 결과를 캔버스 애널리스트 Agent 결과 모양(ai-contract 2.19)으로 바꾼다. 표 셀 cite는 그 셀을 담은 놓을 카드를
     * {@code cardId}로 붙이고, 근거 카드 목록은 놓을 카드다. 문서 · 뉴스 cite는 놓을 카드가 없어 {@code cardId} 없이 남긴다.
     * 연도 · 근거 표 셀 칸은 캔버스 결과에 없으므로 빼고, 어디서 옮겼는지 {@code meta.copiedFromInsightId}에 남긴다.
     */
    private static ObjectNode canvasResult(JsonNode insightResult, List<TableCard> cards, Long insightId) {
        ObjectNode root = ((ObjectNode) insightResult).deepCopy();
        root.remove("year");
        root.remove("evidenceTables");
        if (root.path("summary").get("cites") instanceof ArrayNode cites) {
            for (JsonNode c : cites) {
                Matcher m = TABLE_CELL_CITE.matcher(c.path("cite").asString(""));
                if (c instanceof ObjectNode cite && m.matches()) {
                    String tableId = m.group(1);
                    int row = Integer.parseInt(m.group(2));
                    int col = Integer.parseInt(m.group(3));
                    cards.stream().filter(card -> card.tableId().equals(tableId) && card.rows().contains(row)
                                    && card.cols().contains(col))
                            .findFirst().ifPresent(card -> cite.put("cardId", card.id()));
                }
            }
        }
        ArrayNode evidence = root.putArray("evidenceCardIds");
        cards.forEach(c -> evidence.add(c.id()));
        ObjectNode meta = root.get("meta") instanceof ObjectNode m ? m : root.putObject("meta");
        meta.put("copiedFromInsightId", insightId);
        return root;
    }

    /** 놓을 표 카드를 캔버스 카드 모양(열기 · 분석용 상태)으로. 사용자 수정값은 없다. */
    private static Map<String, Object> tableCard(TableCard card) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("id", card.id());
        c.put("kind", "table");
        c.put("tableId", card.tableId());
        c.put("rows", card.rows());
        c.put("cols", card.cols());
        c.put("edits", Map.of());
        return c;
    }

    private static Map<String, Object> snapshotJson(String quarter, List<Map<String, Object>> cards,
                                                    List<Map<String, Object>> links) {
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("quarter", quarter);
        json.put("cards", cards);
        json.put("links", links);
        return json;
    }

    private static Set<Integer> ints(JsonNode array) {
        Set<Integer> out = new HashSet<>();
        array.forEach(n -> {
            if (n.isIntegralNumber()) {
                out.add(n.asInt());
            }
        });
        return out;
    }

    private static boolean isUuid(String value) {
        try {
            return UUID.fromString(value).toString().equalsIgnoreCase(value);
        } catch (IllegalArgumentException e) {
            return false;
        }
    }
}
