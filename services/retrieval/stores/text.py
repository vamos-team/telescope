"""낱말 검색 공통: 공백을 뺀 글자 bigram과 BM25. 임베딩 없이 한국어 계정 이름·문서 조각에 쓴다."""
from __future__ import annotations

import math
import re
from collections import Counter


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def bigrams(s: str) -> list[str]:
    s = norm(s)
    return [s] if len(s) < 2 else [s[i:i + 2] for i in range(len(s) - 1)]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self.docs, self.k1, self.b = docs, k1, b
        n = len(docs) or 1
        self.avg = sum(len(d) for d in docs) / n or 1
        df = Counter(g for d in docs for g in set(d))
        self.idf = {g: math.log(1 + (n - f + 0.5) / (f + 0.5)) for g, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for d in self.docs:
            tf = Counter(d)
            s = 0.0
            for g in query:
                f = tf.get(g, 0)
                if f:
                    s += self.idf[g] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            out.append(s)
        return out
