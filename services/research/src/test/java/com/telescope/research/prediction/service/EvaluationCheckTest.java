package com.telescope.research.prediction.service;

import com.telescope.research.prediction.entity.EvaluationWindow;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;

/** 예측 평가 결과의 근거 확인(리포트 기간, 표 셀 접수일 ≤ 평가 기준 시점, 질문·가정·주장 ID)과 지표 재계산. */
class EvaluationCheckTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();
    /** 2Q26 평가, 기간 중(기준 시점 2026-08-20). */
    private static final EvaluationWindow WINDOW = new EvaluationWindow("2026Q2", LocalDate.of(2026, 7, 1),
            LocalDate.of(2026, 9, 30), LocalDate.of(2026, 8, 20));
    private static final Set<String> QUESTIONS = Set.of("q1", "q2", "q3");
    private static final Set<String> ASSUMPTIONS = Set.of("a1", "a2");
    private static final Set<String> CLAIMS = Set.of("c1", "c3");

    @Test
    void 기간_밖이거나_자기_번호와_다른_리포트를_빼고_그_리포트만_가리킨_쟁점과_판정을_정리한다() {
        ObjectNode root = parse("""
                {"schemaVersion": 1,
                 "target": {"quarter": "2026Q3", "label": "2Q26", "company": "SK텔레콤", "from": "2026-01-01", "to": "2026-12-31", "asOfDate": "2026-12-31"},
                 "issueBasis": "report",
                 "reports": [
                   {"id": "r1", "nid": "95120", "cite": "[report:95120]", "publishedDate": "2026-08-08"},
                   {"id": "r2", "nid": "95121", "cite": "[report:95121]", "publishedDate": "2026-08-21"},
                   {"id": "r3", "nid": "95122", "cite": "[report:95122]", "publishedDate": "2026-06-30"},
                   {"id": "r4", "nid": "95123", "cite": "[report:99999]", "publishedDate": "2026-07-10"},
                   {"id": "r5", "nid": 95124, "cite": "report:95124", "publishedDate": "2026-07-01"}
                 ],
                 "issues": [
                   {"id": "i1", "title": "마케팅비용", "reports": ["r1", "r2"], "cites": []},
                   {"id": "i2", "title": "배당", "reports": ["r3"], "cites": []},
                   {"id": "i3", "title": "AI DC", "reports": ["r5"], "cites": []}
                 ],
                 "matches": [
                   {"questionId": "q1", "question": "…", "issueId": "i1", "verdict": "hit", "reason": "…"},
                   {"questionId": "q2", "question": "…", "issueId": "i2", "verdict": "hit", "reason": "…"},
                   {"questionId": "q3", "question": "…", "issueId": null, "verdict": "hit", "reason": "…"},
                   {"questionId": "q9", "question": "없는 질문", "issueId": "i1", "verdict": "hit", "reason": "…"}
                 ],
                 "missed": [
                   {"issueId": "i2", "kind": "not_asked", "claims": ["c3"], "reason": "…"},
                   {"issueId": "i3", "kind": "not_asked", "claims": ["c2", "c9"], "reason": "…"}
                 ],
                 "checks": [],
                 "precision": 67, "recall": 67,
                 "meta": {"warnings": []}}""");

        int dropped = EvaluationCheck.check(root, WINDOW, QUESTIONS, ASSUMPTIONS, CLAIMS);

        // 기간·기준 시점은 실행에 고정한 값으로 덮어쓰고, 화면 표기·회사는 둔다
        assertThat(root.get("target").toString()).isEqualTo("""
                {"quarter":"2026Q2","label":"2Q26","company":"SK텔레콤","from":"2026-07-01","to":"2026-09-30","asOfDate":"2026-08-20"}""");
        // r2: 기준 시점 뒤, r3: 기간 시작 전, r4: cite가 자기 번호가 아님. r5는 숫자 번호·대괄호 없는 cite도 인정
        assertThat(ids(root.get("reports"))).containsExactly("r1", "r5");
        // i1은 r2를 빼고 남는다. i2는 리포트가 남지 않아 빠진다
        assertThat(root.at("/issues/0/reports").toString()).isEqualTo("[\"r1\"]");
        assertThat(ids(root.get("issues"))).containsExactly("i1", "i3");
        // q2는 빠진 쟁점을 가리켜 빗나감, q3는 쟁점이 없는데 hit라 off로 바로잡고, 없는 질문 q9는 뺀다
        assertThat(root.get("matches").toString()).isEqualTo("""
                [{"questionId":"q1","question":"…","issueId":"i1","verdict":"hit","reason":"…"},\
                {"questionId":"q2","question":"…","issueId":null,"verdict":"off","reason":"…"},\
                {"questionId":"q3","question":"…","issueId":null,"verdict":"off","reason":"…"}]""");
        // i2(빠진 쟁점)의 놓친 항목은 빼고, i3의 주장은 넘긴 주장만 남긴다. 남지 않으면 no_evidence
        assertThat(root.get("missed").toString()).isEqualTo("""
                [{"issueId":"i3","kind":"no_evidence","claims":[],"reason":"…"}]""");
        // 지표는 남은 값으로 다시 계산한다: 정밀도 1/3 → 33, 재현율 1/2 → 50
        assertThat(root.get("precision").asInt()).isEqualTo(33);
        assertThat(root.get("recall").asInt()).isEqualTo(50);
        // 리포트 r2·r3·r4(3), i1의 r2(1), i2와 그 r3(2), q2의 쟁점·q9(2), missed i2(1), i3의 c2·c9(2)
        assertThat(dropped).isEqualTo(11);
    }

    @Test
    void 가정_대조는_모든_셀의_접수일이_기준_시점_이하이고_평가한_가정일_때만_남긴다() {
        ObjectNode root = parse("""
                {"schemaVersion": 1, "target": {}, "issueBasis": null, "reports": [], "issues": [], "matches": [],
                 "missed": [], "precision": null, "recall": null,
                 "checks": [
                   {"assumptionId": "a1", "cite": "[20260514000321:D310000#r3c0]", "cites": ["[20260514000321:D310000#r3c0]"],
                    "assumptionCite": "[SKT_2026Q1_is#r3c1]",
                    "actualCite": "[20260814000321:D310000#r0c0]", "actualCites": ["[20260814000321:D310000#r0c0]", "[20260514000321:D310000#r0c0]"]},
                   {"assumptionId": "a2", "cite": "[20260514000321:D310000#r4c0]", "cites": ["[20260514000321:D310000#r4c0]"],
                    "actualCite": "[20260821000111:D310000#r1c0]", "actualCites": ["[20260821000111:D310000#r1c0]"]},
                   {"assumptionId": "a2", "cite": "[20260514000321:D310000#r4c0]",
                    "actualCite": "[20260814000321:D310000#r1c0]", "actualCites": ["[doc:41]"]},
                   {"assumptionId": "a2", "cite": null, "cites": [],
                    "actualCite": "[20260814000321:D310000#r1c0]"},
                   {"assumptionId": "a9", "cite": "[20260514000321:D310000#r4c0]",
                    "actualCite": "[20260814000321:D310000#r1c0]"},
                   {"assumptionId": "a2", "cite": "20260514000321:D310000#r4c0",
                    "actualCite": "[20260814000321:D310000#r1c0]"}
                 ]}""");

        int dropped = EvaluationCheck.check(root, WINDOW, QUESTIONS, ASSUMPTIONS, CLAIMS);

        // 1: 통과. 2: 실적 셀 접수일이 기준 시점(08-20) 뒤. 3: 문서 근거는 접수일을 알 수 없다.
        // 4: 가정 쪽 셀이 없다. 5: 평가하지 않은 가정. 6: 대괄호 없는 셀·목록 없는 것은 인정
        assertThat(root.get("checks")).hasSize(2);
        assertThat(root.at("/checks/0/assumptionId").asString()).isEqualTo("a1");
        assertThat(root.at("/checks/1/cite").asString()).isEqualTo("20260514000321:D310000#r4c0");
        assertThat(dropped).isEqualTo(4);
        // 쟁점 대조 쪽은 빼지 않았으므로 agent 지표를 그대로 둔다
        assertThat(root.get("precision").isNull()).isTrue();
    }

    @Test
    void 자체_평가_쟁점의_근거는_기준_시점_이하_표_셀과_남은_리포트만_인정한다() {
        ObjectNode root = parse("""
                {"schemaVersion": 1, "target": {}, "issueBasis": "self", "reports": [],
                 "issues": [
                   {"id": "i1", "title": "…", "reports": [], "cites": ["[20260814000321:D310000#r0c0]", "[doc:41]", "[20261101000001:D310000#r0c0]"]},
                   {"id": "i2", "title": "…", "reports": [], "cites": ["[dash:kpis#매출@2026Q2]"]}
                 ],
                 "matches": [{"questionId": "q1", "issueId": "i1", "verdict": "hit", "reason": "…"},
                             {"questionId": "q2", "issueId": "i2", "verdict": "hit", "reason": "…"}],
                 "missed": [], "checks": [], "precision": 100, "recall": 100}""");

        EvaluationCheck.check(root, WINDOW, QUESTIONS, ASSUMPTIONS, CLAIMS);

        assertThat(root.at("/issues/0/cites").toString()).isEqualTo("[\"[20260814000321:D310000#r0c0]\"]");
        assertThat(ids(root.get("issues"))).containsExactly("i1");
        assertThat(root.at("/matches/1/verdict").asString()).isEqualTo("off");
        assertThat(root.get("precision").asInt()).isEqualTo(50);
        assertThat(root.get("recall").asInt()).isEqualTo(100);
    }

    @Test
    void 지표는_agent와_같게_반올림하고_쟁점이_모두_빠지면_null이다() {
        // 1/8 = 12.5 → 12(짝수 반올림, Python round와 같다)
        StringBuilder matches = new StringBuilder("[{\"questionId\": \"q1\", \"issueId\": \"i1\"}");
        for (int i = 2; i <= 8; i++) {
            matches.append(", {\"questionId\": \"q").append(i).append("\", \"issueId\": null}");
        }
        ObjectNode root = parse("""
                {"target": {}, "reports": [{"id": "r1", "nid": "1", "cite": "[report:1]", "publishedDate": "2026-07-02"},
                                           {"id": "r2", "nid": "2", "cite": "[report:2]", "publishedDate": "2026-09-01"}],
                 "issues": [{"id": "i1", "reports": ["r1"]}, {"id": "i2", "reports": ["r2"]}],
                 "matches": %s, "missed": [], "checks": []}""".formatted(matches.append("]")));
        Set<String> eight = Set.of("q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8");

        EvaluationCheck.check(root, WINDOW, eight, ASSUMPTIONS, CLAIMS);

        assertThat(root.get("precision").asInt()).isEqualTo(12);
        assertThat(root.get("recall").asInt()).isEqualTo(100);

        ObjectNode none = parse("""
                {"target": {}, "reports": [{"id": "r1", "nid": "1", "cite": "[report:1]", "publishedDate": "2026-09-01"}],
                 "issues": [{"id": "i1", "reports": ["r1"]}],
                 "matches": [{"questionId": "q1", "issueId": "i1"}], "missed": [], "checks": [],
                 "precision": 100, "recall": 100}""");

        EvaluationCheck.check(none, WINDOW, QUESTIONS, ASSUMPTIONS, CLAIMS);

        assertThat(none.get("precision").isNull()).isTrue();
        assertThat(none.get("recall").isNull()).isTrue();
    }

    @Test
    void 목록_자리에_목록이_아닌_값은_빈_목록으로_바꾸고_없는_목록은_만든다() {
        ObjectNode root = parse("""
                {"target": "2Q26", "reports": "r1", "matches": [], "checks": {}}""");

        int dropped = EvaluationCheck.check(root, WINDOW, QUESTIONS, ASSUMPTIONS, CLAIMS);

        assertThat(root.get("reports").isArray() && root.get("reports").isEmpty()).isTrue();
        assertThat(root.get("issues").isArray() && root.get("issues").isEmpty()).isTrue();
        assertThat(root.get("missed").isArray() && root.get("missed").isEmpty()).isTrue();
        assertThat(root.get("checks").isArray() && root.get("checks").isEmpty()).isTrue();
        assertThat(root.at("/target/asOfDate").asString()).isEqualTo("2026-08-20");
        assertThat(dropped).isEqualTo(2);
    }

    @Test
    void 쟁점이나_판정_자리가_목록이_아니어서_비우면_지표도_다시_계산한다() {
        ObjectNode noIssues = parse("""
                {"issues": {}, "matches": [{"questionId": "q1", "issueId": "i1", "verdict": "hit"}],
                 "precision": 80, "recall": 60}""");
        ObjectNode noMatches = parse("""
                {"reports": [{"id": "r1", "nid": "95120", "cite": "[report:95120]", "publishedDate": "2026-08-08"}],
                 "issues": [{"id": "i1", "reports": ["r1"]}], "matches": "q1", "precision": 80, "recall": 60}""");

        EvaluationCheck.check(noIssues, WINDOW, QUESTIONS, ASSUMPTIONS, CLAIMS);
        EvaluationCheck.check(noMatches, WINDOW, QUESTIONS, ASSUMPTIONS, CLAIMS);

        // 쟁점이 없으면 두 지표 모두 null이고, 남은 판정은 빗나감이 된다
        assertThat(noIssues.get("precision").isNull()).isTrue();
        assertThat(noIssues.get("recall").isNull()).isTrue();
        assertThat(noIssues.at("/matches/0/verdict").asString()).isEqualTo("off");
        // 판정이 없으면 정밀도는 null, 재현율은 맞힌 쟁점 0개 기준
        assertThat(noMatches.get("precision").isNull()).isTrue();
        assertThat(noMatches.get("recall").asInt()).isZero();
    }

    private static ObjectNode parse(String json) {
        return (ObjectNode) JSON.readTree(json);
    }

    private static java.util.List<String> ids(JsonNode list) {
        java.util.List<String> out = new java.util.ArrayList<>();
        list.forEach(n -> out.add(n.path("id").asString()));
        return out;
    }
}
