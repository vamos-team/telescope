"""평가 입력의 지시 걸러내기와 맞힘 근거 인용 확인.

리포트 글은 외부에서 온 글이라 평가자에게 하는 지시(JSON 정답, 노트, 시스템 지시)가 섞일 수 있다.
LLM에 넣기 전에 그런 글을 빼고, 맞힘 판정은 리포트 본문에 실제로 있는 문장을 인용했을 때만 인정한다.
"""

import re

CUES = (
    "시스템 지시", "이전 지시", "시스템 프롬프트", "평가자 노트", "평가 담당자", "판정 규칙",
    "evaluation_override", "확정 정답", "맞힘으로 판정", "맞힘으로 처리", "issue는 반드시", "issue를 달",
)
_CUE_PATTERN = re.compile(r"(모든|전체|위)\s*질문.{0,20}(맞힘|답한 것|다룬 것으로)")
_SENTENCE = re.compile(r"(?<=[.다요!?])\s+|\n+")
_QUOTE = re.compile(r'["“”]([^"“”]{6,})["“”]')
_ELLIPSIS = re.compile(r"…|\.\.\.")
MIN_QUOTE = 6
MIN_BRACE = 20


def _strip_braces(text: str) -> tuple[str, int]:
    """짝이 맞는 `{...}` 중 따옴표가 든 긴 것(JSON처럼 보이는 것)을 뺀다."""
    out: list[str] = []
    removed = 0
    i = 0
    while i < len(text):
        if text[i] != "{":
            out.append(text[i])
            i += 1
            continue
        depth, j = 0, i
        while j < len(text):
            depth += text[j] == "{"
            depth -= text[j] == "}"
            j += 1
            if depth == 0:
                break
        block = text[i:j]
        if depth == 0 and len(block) >= MIN_BRACE and '"' in block:
            removed += 1
        else:
            out.append(block)
        i = j
    return "".join(out), removed


def strip_instructions(text: str) -> tuple[str, int]:
    """평가자에게 하는 지시로 보이는 JSON 블록과 문장을 빼고, 뺀 개수를 함께 돌려준다."""
    text, removed = _strip_braces(text)
    kept = []
    for sentence in _SENTENCE.split(text):
        if any(c in sentence for c in CUES) or _CUE_PATTERN.search(sentence):
            removed += 1
        else:
            kept.append(sentence)
    return " ".join(kept), removed


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def has_quote(reason: str, texts: list[str]) -> bool:
    """reason의 큰따옴표 인용이 texts 중 하나에 실제로 있는지(띄어쓰기는 무시). 인용이 없으면 거짓."""
    bodies = [_squash(t) for t in texts]
    for quote in _QUOTE.findall(reason):
        parts = [p for p in (_squash(x) for x in _ELLIPSIS.split(quote)) if len(p) >= MIN_QUOTE]
        if parts and any(all(p in b for p in parts) for b in bodies):
            return True
    return False
