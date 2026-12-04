// 추천 검색어 고르기(SourcePanel): 칸(공시 · IR·AR · 뉴스)마다 앞에서 첫 번째로 결과가 있고 아직 안 쓴 후보를 하나씩.
// 후보를 묶음 단위로 차례로 검사하고 모든 칸이 차면 멈춘다(#417). 모든 칸이 찬 앞부분의 선택은 전체 목록 선택과 같다.
export type Hits<K extends string> = { t: string } & Record<K, number>;

function pick<K extends string, L>(hits: Hits<K>[], slots: readonly (readonly [K, L])[]) {
  const used = new Set<string>();
  return slots.flatMap(([k, kind]) => {
    const h = hits.find((x) => x[k] && !used.has(x.t));
    if (!h) return [];
    used.add(h.t);
    return [{ t: h.t, kind }];
  });
}

export async function pickSuggestions<K extends string, L>(
  cands: string[], hitsOf: (t: string) => Promise<Hits<K>>, slots: readonly (readonly [K, L])[], batch = 4,
): Promise<{ t: string; kind: L }[]> {
  const hits: Hits<K>[] = [];
  let out: { t: string; kind: L }[] = [];
  for (let i = 0; i < cands.length && out.length < slots.length; i += batch) {
    hits.push(...await Promise.all(cands.slice(i, i + batch).map(hitsOf)));
    out = pick(hits, slots);
  }
  return out;
}
