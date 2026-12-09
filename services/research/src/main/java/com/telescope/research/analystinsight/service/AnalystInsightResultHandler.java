package com.telescope.research.analystinsight.service;

import com.telescope.research.analystinsight.entity.AnalystInsightRun;
import com.telescope.research.analystinsight.repository.AnalystInsightRunRepository;
import com.telescope.research.analystview.service.AnalystResultChecks;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import com.telescope.research.summary.service.SummaryJson;
import com.telescope.research.summary.service.SummaryResultHandler;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 둘러보기 연간 애널리스트 Agent 작업이 끝나면 결과를 다시 확인해 저장한다(#669, api-spec.md 7.11, ai-contract 2.20).
 *
 * <ul>
 *   <li>핵심 칸은 캔버스 애널리스트 Agent와 같다({@link AnalystResultChecks}). 연도도 실행과 같아야 한다.</li>
 *   <li>요약 cite: 고른 카드가 없으므로 범위는 실행의 허용 문서(문서 cite), 기준 시점까지 접수된 공시 표 셀(표 cite),
 *       형식이 맞는 기사(뉴스 cite)다. 발행일은 있고 기준 시점 이하여야 한다. 대시보드 cite는 받지 않는다. 어긋난 cite만 뺀다.</li>
 *   <li>본문에 남은 cite 밖의 cite가 있으면 저장하지 않는다.</li>
 *   <li>근거 표 셀({@code evidenceTables}): 나중에 캔버스로 옮길 때 표 카드가 된다. 표 ID 모양·접수일 ≤ 기준 시점·행·열이
 *       0 이상 정수 목록인 것만 남긴다.</li>
 *   <li>현재 주가·아젠다·근거 유형은 캔버스와 같은 규칙. 계약 밖 칸은 저장하지 않는다.</li>
 * </ul>
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class AnalystInsightResultHandler implements JobResultHandler {

    /** 저장하는 결과 칸(ai-contract 2.20). 이 밖의 칸은 버린다. */
    static final List<String> FIELDS = List.of("schemaVersion", "company", "year", "opinion", "targetDirection",
            "currentPrice", "agenda", "evidenceTypes", "summary", "evidenceTables", "meta");

    private static final Pattern BODY_CITE =
            Pattern.compile("\\[(?:doc:[^\\[\\]]+|dash:[^\\[\\]]+|news:[^\\[\\]]+|[^\\[\\]\\s]+#r\\d+c\\d+)]");
    private static final Pattern DOC_CITE = Pattern.compile("^\\[doc:([^#\\]]+)(?:#[^\\]]*)?]$");
    private static final Pattern NEWS_CITE = Pattern.compile("^\\[news:[0-9a-f]{16}]$");
    private static final Pattern TABLE_CELL_CITE = Pattern.compile("^\\[\\d{14}:[A-Za-z0-9_]+#r\\d+c\\d+]$");
    /** 공시 표 ID: 접수번호(앞 8자리가 접수일) + 표 코드. */
    private static final Pattern TABLE_ID = Pattern.compile("^\\d{14}:[A-Za-z0-9_]+$");

    private final AnalystInsightRunRepository runRepository;

    /** 연간 애널리스트 Agent 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.ANALYST_INSIGHT;
    }

    /**
     * 작업에 연결된 실행을 찾아 결과를 다시 확인해 저장한다.
     *
     * @throws IllegalStateException 실행이 없거나, 핵심 칸·연도가 계약과 다르거나, 본문에 범위 밖 cite가 있을 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        AnalystInsightRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 연간 애널리스트 Agent 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = SummaryJson.tree(result == null ? Map.of() : result);
        if (!(tree instanceof ObjectNode root)) {
            throw new IllegalStateException("연간 애널리스트 Agent 결과가 객체가 아닙니다: jobId=" + jobId);
        }
        AnalystResultChecks.requireCore(root, run.getCompany(), "연간 애널리스트 Agent", jobId);
        JsonNode year = root.get("year");
        if (year == null || !year.isIntegralNumber() || year.asInt() != run.getYear()) {
            throw new IllegalStateException("연간 애널리스트 Agent 결과의 연도가 요청과 다릅니다: jobId=" + jobId);
        }
        if (!(root.get("summary") instanceof ObjectNode summary)) {
            throw new IllegalStateException("연간 애널리스트 Agent 결과에 summary가 없습니다: jobId=" + jobId);
        }
        root.retain(FIELDS);
        ObjectNode meta = root.get("meta") instanceof ObjectNode m ? m : root.putObject("meta");
        LocalDate asOfDate = run.getAsOfDate();
        Set<String> versions = new HashSet<>();
        SummaryJson.read(run.getAllowedDocuments()).forEach(d -> versions.add(d.path("documentVersionId").asString("")));

        int dropped = 0;
        Set<String> kept = new HashSet<>();
        if (summary.get("cites") instanceof ArrayNode cites) {
            for (int i = cites.size() - 1; i >= 0; i--) {
                JsonNode c = cites.get(i);
                String cite = AnalystResultChecks.text(c.get("cite"));
                if (cite != null && inScope(cite.strip(), versions, asOfDate)
                        && AnalystResultChecks.onOrBefore(c.get("publishedDate"), asOfDate)) {
                    kept.add(cite);
                } else {
                    cites.remove(i);
                    dropped++;
                }
            }
        } else {
            if (summary.has("cites") && !summary.get("cites").isNull()) {
                dropped++;
            }
            summary.set("cites", summary.arrayNode());
        }

        String body = AnalystResultChecks.text(summary.get("body"));
        Matcher m = BODY_CITE.matcher(body == null ? "" : body);
        while (m.find()) {
            if (!kept.contains(m.group())) {
                throw new IllegalStateException("연간 애널리스트 Agent 본문에 범위·기준 시점 밖 근거가 있습니다: jobId=" + jobId
                        + ", cite=" + m.group());
            }
        }

        int droppedTables = keepValidTables(root, asOfDate);
        AnalystResultChecks.checkCurrentPrice(root, meta, asOfDate);
        AnalystResultChecks.limit(root, "agenda", AnalystResultChecks.AGENDA_MAX);
        AnalystResultChecks.limit(root, "evidenceTypes", AnalystResultChecks.EVIDENCE_TYPES_MAX);

        run.complete(SummaryJson.write(root), dropped);
        if (dropped > 0 || droppedTables > 0) {
            log.info("연간 애널리스트 Agent 결과에서 범위·기준 시점 밖 근거를 뺐다: analystInsightRunId={}, droppedCites={}, "
                    + "droppedTables={}", run.getId(), dropped, droppedTables);
        }
    }

    /** 허용 문서의 문서 cite, 기준 시점까지 접수된 표 셀 cite, 형식이 맞는 뉴스 cite만 범위 안이다. */
    private static boolean inScope(String cite, Set<String> versions, LocalDate asOfDate) {
        Matcher doc = DOC_CITE.matcher(cite);
        if (doc.matches()) {
            return versions.contains(doc.group(1));
        }
        if (TABLE_CELL_CITE.matcher(cite).matches()) {
            return SummaryResultHandler.tableFiledOnOrBefore(cite, asOfDate);
        }
        return NEWS_CITE.matcher(cite).matches();
    }

    /** 근거 표 셀에서 모양·접수일이 맞는 것만 남기고 뺀 수를 돌려준다. 목록이 아니면 빈 목록으로 둔다. */
    private static int keepValidTables(ObjectNode root, LocalDate asOfDate) {
        if (!(root.get("evidenceTables") instanceof ArrayNode tables)) {
            root.putArray("evidenceTables");
            return 0;
        }
        int removed = 0;
        for (int i = tables.size() - 1; i >= 0; i--) {
            JsonNode t = tables.get(i);
            String tableId = AnalystResultChecks.text(t.get("tableId"));
            boolean ok = tableId != null && TABLE_ID.matcher(tableId).matches()
                    && SummaryResultHandler.tableFiledOnOrBefore(tableId + "#r0c0", asOfDate)
                    && indexes(t.get("rows")) && indexes(t.get("cols"));
            if (!ok) {
                tables.remove(i);
                removed++;
            }
        }
        return removed;
    }

    /** 비지 않은 0 이상 정수 목록인지. */
    private static boolean indexes(JsonNode node) {
        if (!(node instanceof ArrayNode items) || items.isEmpty()) {
            return false;
        }
        for (JsonNode i : items) {
            if (!i.isIntegralNumber() || i.asInt() < 0) {
                return false;
            }
        }
        return true;
    }
}
