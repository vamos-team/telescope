// DART 대시보드 데이터: 로컬 DuckDB 적재 판(XBRL)에서 뽑은 지표 값 목록 financials.json (api-spec 4.4 응답 `values` · `missing`과 같은 모양)
// 값은 원 단위. 억원 환산과 비율·합계·증감은 여기와 dashboard.ts에서 코드로 계산한다 (LLM에 맡기지 않음)
// 실제 서비스: GET /api/v1/dashboard 응답으로 이 파일을 바꾼다. 없는 값은 NaN (차트 빈 칸, 표 "—")
import FIN from "./financials.json";

// derived: 공시 행을 그대로 읽지 않고 계산한 값(4분기 손익 = 연간 − 3분기 누적). 입력이 사업보고서·3분기보고서 두 공시에 있어
// tableId 하나로 가리킬 수 없다 → tableId는 null이고 두 원본은 inputs[]에 있다 (api-spec 4.4 계산한 값의 원본)
export interface DerivedInput { role: "annual" | "ytd_q3"; tableId: string; conceptId: string; period: string; value: number }
export interface Derived { op: "subtract"; expr: string; inputs: DerivedInput[] }
export interface MetricValue { metric: string; company: string; basis: string; period: string; value: number; unit: string;
  conceptId: string; tableId: string | null; member?: string; derived?: Derived }
export const DATASET = FIN.dataset;
const VALUES = FIN.values as MetricValue[];
/** 지표 하나를 기간 순서대로 억원(정수, 공시 원 단위에서 반올림)으로. 없는 칸은 NaN */
export const series = (metric: string, company: string, periods: readonly string[], basis = "consolidated", member?: string) =>
  periods.map((p) => VALUES.find((x) => x.metric === metric && x.company === company && x.basis === basis && x.period === p && x.member === member)?.value ?? NaN)
    .map((v) => Math.round(v / 1e8));
const sub = (a: number[], b: number[]) => a.map((x, i) => x - b[i]);

export const YEARS = ["2021", "2022", "2023", "2024", "2025"];
export const PEERS = ["SKT", "KT", "LGU+"] as const;
export type Peer = typeof PEERS[number];
const of = (co: string, keys: readonly string[], basis = "consolidated") => Object.fromEntries(keys.map((k) => [k, series(k, co, YEARS, basis)]));

// SKT 연결(SKB 등 자회사 포함). 영업비용 = 매출 − 영업이익, 이동전화수익은 XBRL 차원 값이라 이번 범위 밖(빈 칸)
const C = of("SKT", ["rev", "op", "ni", "fee", "dep", "pay", "finI", "finC", "tax", "A", "L", "E", "cash", "curA", "curL", "ppe", "intg", "cfo", "cfi", "cff", "ppeDep", "capex"]);
export const CONS = { ...C, opex: sub(C.rev, C.op), mob: YEARS.map(() => NaN) } as Record<string, number[]>;
// SKT 별도(SKT 단독)
export const SEP = of("SKT", ["rev", "op", "L", "E", "capex"], "separate") as Record<string, number[]>;
// CapEx = 현금흐름표 유형자산 취득. SKT는 연결(자회사 포함) = 단독 + 자회사 등 (api-spec 9장: 정의 미정)
// KT 값의 개념 이름에는 IntangibleAsset이 들어 있지만 이름표는 `유형자산 및 투자부동산의 취득`이다(KT가 요소 이름을 잘못 지음).
// 무형자산 취득은 별도 행이고 여기에 넣지 않는다 — 개념 이름만 보고 고치지 말 것 (api-spec 4.4 주의)
export const CAPEX = { skt: SEP.capex, sub: sub(CONS.capex, SEP.capex), kt: series("capex", "KT", YEARS), lgu: series("capex", "LGU+", YEARS) };
// 동종사(각 사 자회사 포함)
export const PEER = { KT: of("KT", ["rev", "op", "L", "E"]), "LGU+": of("LGU+", ["rev", "op", "L", "E"]) } as Record<"KT" | "LGU+", { rev: number[]; op: number[]; L: number[]; E: number[] }>;
export const PEER_DEP: Record<Peer, number[]> = { SKT: CONS.ppeDep, KT: series("ppeDep", "KT", YEARS), "LGU+": series("ppeDep", "LGU+", YEARS) };
// 분기: 1~3분기는 3개월 값, 4분기는 연간 − 3분기 누적 (추출할 때 계산)
const QP = ["2024Q1", "2024Q2", "2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"];
export const QTR = {
  lab: QP.map((p) => `${p.slice(2, 4)}.${p.slice(5)}Q`),
  cons: { rev: series("rev", "SKT", QP), op: series("op", "SKT", QP) },
  sep: { rev: series("rev", "SKT", QP, "separate"), op: series("op", "SKT", QP, "separate") },
};
// 배당은 XBRL 적재본에 없음(api-spec 4.4 not_in_xbrl). DART 배당 공시에서 손으로 옮긴 값 (SKT 단독)
export const DIV = { dps: [3295, 3320, 3540, 3540, 1660], payout: [29.8, 79.3, 70.0, 60.3, 86.6] };
const at = (k: string, y: number) => CONS[k][YEARS.indexOf(String(y))];
const otherOpex = (y: number) => at("opex", y) - at("fee", y) - at("dep", y) - at("pay", y);
// 2025 영업비용 구성 (SKT 연결, 억원)
export const OPEX_2025: [string, number][] = [["지급수수료", at("fee", 2025)], ["감가상각비", at("dep", 2025)], ["종업원급여", at("pay", 2025)], ["그 밖의 비용", otherOpex(2025)]];
// 영업이익 증감 요인 (2024 → 2025): 매출 증감 − 비용 계정별 증감
const d = (k: string) => at(k, 2025) - at(k, 2024);
export const OP_BRIDGE: [string, number, boolean?][] = [["2024 영업이익", at("op", 2024), true], ["매출", d("rev")], ["지급수수료", -d("fee")], ["감가상각비", -d("dep")],
  ["종업원급여", -d("pay")], ["그 밖의 비용", -(otherOpex(2025) - otherOpex(2024))], ["2025 영업이익", at("op", 2025), true]];
// 현금 증감 (2025): 환율 효과 등 = 기말 − 기초 − 세 활동 합계
export const CASH_BRIDGE: [string, number, boolean?][] = [["기초 현금", at("cash", 2024), true], ["영업활동", at("cfo", 2025)], ["투자활동", at("cfi", 2025)],
  ["재무활동", at("cff", 2025)], ["환율 효과 등", at("cash", 2025) - at("cash", 2024) - at("cfo", 2025) - at("cfi", 2025) - at("cff", 2025)], ["기말 현금", at("cash", 2025), true]];

// ---------- 자산 계정: SKT 별도 분기 장부금액(억원) ----------
export const AQ = ["2024 4Q", "2025 1Q", "2025 2Q", "2025 3Q", "2025 4Q"];
const AQP = ["2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4"];
// [유형(t)/무형(i), 키, 계정명, 분기 값, 비고]. SKT 별도 장부금액 (XBRL 유형·무형자산 종류 축 멤버)
export const AAC: ["t" | "i", string, string, number[], string?][] = ([
  ["t", "land", "토지"], ["t", "bldg", "건물"], ["t", "strc", "구축물"], ["t", "mach", "기계장치"], ["t", "rou", "사용권자산"], ["t", "oppe", "기타유형자산"],
  ["t", "cip", "건설중인자산"], ["i", "freq", "주파수이용권", "정액 상각 · 포인팅 제외"], ["i", "ointg", "기타무형자산"], ["i", "memb", "회원권"],
  ["i", "ip", "저작권·특허권 등"], ["i", "fac", "시설사용이용권"]] as ["t" | "i", string, string, string?][])
  .map(([g, k, n, note]) => [g, k, n, series("asset", "SKT", AQP, "separate", k), ...(note ? [note] : [])] as ["t" | "i", string, string, number[], string?]);
// 근거 칸 상태 (화면 설명용 예시). lv 1약 2중 3강, n 근거 수, unx 설명 안 된 변동, later 이후 공시에서만 확인
export const AEV: Record<string, { lv?: number; n?: number; unx?: boolean; later?: boolean }> = {
  "land|1": { later: true }, "land|4": { unx: true }, "bldg|4": { lv: 2, n: 1 }, "mach|4": { lv: 3, n: 2 }, "rou|2": { lv: 1, n: 1 },
  "cip|1": { lv: 1, n: 1 }, "cip|2": { lv: 3, n: 3 }, "ointg|4": { unx: true } };
export const AREG: Record<string, string> = { mach: "감가상각 추세 안", freq: "정액 상각" };
// 건설중인자산 2025 2Q 근거 카드 (분기 전후 외부 자료 2 + 이후 공시 1)
export const CIP_EVIDENCE = {
  acq: 3623, prevAcq: 1240, formula: "분기 취득 = 반기 누적 3,797 − 1분기 누적 174",
  items: [
    { k: "뉴스", d: "2025.08", r: "관련도 높음", t: "해인 GPU 클러스터 가동", p: "엔비디아 B200 약 1천 장 · 구축 Penguin Solutions", chips: ["GPU 1,000장", "구축사 Penguin", "회사명 일치"], later: false },
    { k: "뉴스", d: "2024.07", r: "배경 · 약 1년 전", t: "SGH에 2억 달러 지분 투자", p: "SGH = 현 Penguin Solutions · 시간 거리 커서 가중 낮음", chips: ["USD 2억", "지분투자"], later: false },
    { k: "DART 주석", d: "2025 사업보고서", r: "사후 확인", t: "Penguin Solutions 자산 매입 998억", p: "특수관계자와의 거래 · 연결·별도 같은 금액", chips: ["998억", "거래상대방 일치"], later: true },
  ],
};

// ---------- 연간 인사이트 3개 (사실 = 공시·계산, AI 해석 = 목업). news = news.json id ----------
export const ANNUAL_INSIGHTS = [
  { id: "ins_op", t: "3사 중 SKT만 2025년 영업이익이 줄었어요", ft: "영업이익, 억원 · 각 사 자회사 포함",
    ai: "SKT 감소는 유심 해킹 사고에 따른 가입자 이탈과 보상 비용 영향이라는 보도가 많아요. KT 증가는 2024년 인력 구조조정 비용이 빠진 기저효과와 부동산 개발 이익이 컸어요. 그래서 본업 경쟁력 차이로만 읽기는 어려워요.",
    news: ["news-v01-9", "news-v01-4"] },
  { id: "ins_capex", t: "SKT·LGU+는 2년째 CapEx를 줄였고 KT는 2025년에 늘렸어요", ft: "CapEx(현금흐름표 유형자산 취득), 억원 · 각 사 자회사 포함",
    ai: "5G 전국망 투자가 끝나고 투자 우선순위가 AI 인프라로 옮겨 가는 흐름이라는 분석과 맞아요. LG유플러스는 5G SA를 대규모 투자 없이 소프트웨어로 전환한다고 밝혔어요. 다만 3사 모두 AI 데이터센터 투자 금액은 공시에 따로 없어서, 예산 검토에서 이 금액을 물을 가능성이 높아요.",
    news: ["news-v01-0", "news-v01-12"] },
  { id: "ins_div", t: "SKT 주당 배당금이 절반 넘게 줄었어요", ft: "SKT 단독 · DART 배당 공시(XBRL 외)",
    ai: "순이익이 줄어 배당금은 줄었지만 배당성향은 오히려 높아졌어요. 컨콜에서 올해 최우선 과제를 실적 정상화로 꼽은 만큼, 배당 회복 시점과 재원이 다음 리포트의 쟁점이 될 수 있어요.",
    news: ["news-v01-9", "news-v01-10"] },
] as const;
