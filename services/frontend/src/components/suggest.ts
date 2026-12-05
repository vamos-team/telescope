// 추천 검색어 고르기(SourcePanel): 칸(공시 · IR·AR · 뉴스)마다 앞에서 첫 번째로 결과가 있고 아직 안 쓴 후보를 하나씩.
// 후보를 묶음 단위로 차례로 검사하고 모든 칸이 차면 멈춘다(#417). 모든 칸이 찬 앞부분의 선택은 전체 목록 선택과 같다.
// 한 번 찬 칸의 선택은 뒤 후보로 바뀌지 않으므로, 뒤 묶음에서는 아직 빈 칸의 검색만 부른다(서버 공시 검색 횟수 줄임).
type Hits<K extends string> = { t: string } & Partial<Record<K, number>>;

function pick<K extends string, L>(hits: Hits<K>[], slots: readonly (readonly [K, L])[]) {
  const used = new Set<string>();
  return slots.flatMap(([k, kind]) => {
    const h = hits.find((x) => x[k] && !used.has(x.t));
    if (!h) return [];
    used.add(h.t);
    return [{ k, t: h.t, kind }];
  });
}

export async function pickSuggestions<K extends string, L>(
  cands: string[], countOf: (t: string, k: K) => Promise<number>, slots: readonly (readonly [K, L])[], batch = 4,
): Promise<{ t: string; kind: L }[]> {
  const hits: Hits<K>[] = [];
  let out: { k: K; t: string; kind: L }[] = [];
  for (let i = 0; i < cands.length && out.length < slots.length; i += batch) {
    const open = slots.map(([k]) => k).filter((k) => !out.some((o) => o.k === k));
    hits.push(...await Promise.all(cands.slice(i, i + batch).map(async (t) =>
      ({ t, ...Object.fromEntries(await Promise.all(open.map(async (k) => [k, await countOf(t, k)]))) }) as Hits<K>)));
    out = pick(hits, slots);
  }
  return out.map(({ t, kind }) => ({ t, kind }));
}
