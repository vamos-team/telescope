package com.telescope.research.infra.retrieval;

/** HTTP와 MVC가 같은 계약 예시를 쓴다. null 셀과 음수·소수 값을 포함한다. */
public final class RetrievalFixtures {
    private RetrievalFixtures() {
    }

    public static final String TABLE_ID = "20260318000001:D210000";
    public static final RetrievalVersion VERSION = new RetrievalVersion(3L, "duckdb/finance-7.duckdb");
    public static final String TABLE = """
            {"tableId":"20260318000001:D210000","rceptNo":"20260318000001","company":"SKT",
             "corpCode":"00159023","title":"재무상태표","noteNo":null,"rceptDate":"2026-03-18",
             "reportCode":"11011","basis":"연결","period":"2025-12-31","unit":"원","caption":[],
             "cols":["당기말","전기말"],
             "colPeriods":[{"type":"instant","start":null,"end":"2025-12-31"},
                           {"type":"instant","start":null,"end":"2024-12-31"}],
             "rows":[{"r":0,"label":"자산","path":"","grp":"","depth":0,"notes":[],
                      "values":[-123456789.125,null],"acodes":["ifrs-full_Assets",null],
                      "conceptId":"ifrs-full_Assets","stdConceptId":"ifrs-full_Assets",
                      "rowKey":"ifrs-full_Assets","negated":true}],
             "headerRows":1,"labelCols":1,"raw":[],"supersededBy":null,
             "dataset":{"version":"loader-1","loadedAt":"2026-12-02T10:00:00","dataVersionId":3}}
            """;
    public static final String SEARCH = """
            {"data":[{"tableId":"20260318000001:D210000","company":"SKT","title":"재무상태표",
                      "basis":"연결","period":"2025-12-31","unit":"원","score":0.123456,
                      "hits":[{"r":0,"label":"자산","grp":"","why":"직접 일치"}]}],
             "dataset":{"dataVersionId":3}}
            """;
    public static final String METRICS = """
            {"values":[{"metric":"rev","company":"SKT","basis":"consolidated","period":"2025Q4",
                        "value":4328672000000,"unit":"원","conceptId":"ifrs-full_Revenue","tableId":null,
                        "derived":{"op":"subtract","expr":"연간 − 3분기 누적","inputs":[
                          {"role":"annual","tableId":"20260318000001:D320000","conceptId":"ifrs-full_Revenue",
                           "period":"2025","value":17099213000000},
                          {"role":"ytd_q3","tableId":"20251114000001:D320000","conceptId":"ifrs-full_Revenue",
                           "period":"2025Q1-Q3","value":12770541000000}]}}],
             "missing":[{"metric":"dps","company":"SKT","basis":"consolidated","period":"2025",
                          "reason":"not_in_xbrl"}],
             "dataset":{"version":"loader-1","loadedAt":"2026-12-02T10:00:00","dataVersionId":3}}
            """;
}
