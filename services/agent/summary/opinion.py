"""AI 의견 표현 목록(#660). 확인(④ verify)과 문서·뉴스 펼치기(documents)가 함께 쓴다. 본문은 OPINION_RE, 인사이트는 insight_ban."""

import re

# AI 의견 표현(#660): 원인 단정·판정·전망·권고. 걸린 문장은 고치지 않고 지운다.
# "개선"·"악화"는 방향을 뜻하는 말로도 쓰여 넣지 않는다(지침에서만 막는다)
# 계정 이름 안의 글자(단기대여금·장기대출금의 "기대", 기대신용손실)는 의견이 아니다. 검사 전에 근거 줄의 계정 이름을 지우고,
# 기대·예상은 낱말 첫머리일 때만 본다(근거 줄에 없는 계정 이름을 글이 줄여 쓴 경우까지 막는다)
# ponytail: 단어 목록이라 우회 표현은 못 막는다. 실제 LLM 평가(eval.py)에서 새는 표현이 보이면 더한다
OPINION_RE = re.compile(
    r"때문|덕분|탓|(?:으로|로)\s*인(?:해|한)|영향으로|에\s*기인|이에\s*따라|따라서|결과적으로|견인|주도"  # 원인 단정
    r"|충분|타당|입증|양호|우수|부진|호조|견조|긍정적|부정적|바람직"  # 판정
    r"|전망|(?<![가-힣])예상|예측|(?<![가-힣])기대(?!신용)|것으로\s*보|[할될늘줄갈올]\s*것(?:이다|으로|이라)|가능성|우려|향후"  # 전망
    r"|해야|필요(?:하|가\s*있|합|해)|권고|추천|권장|검토할"  # 권고
)

# 회사가 문서에 제시한 가이던스·계획 수치(#660 IR·뉴스). "2026년 매출 전망 17조 8,000억원"은 회사가 적은 사실이라 옮긴다.
# 전망·예상 두 낱말만 풀어 주고, 금액·비율 같은 수치가 있어야 한다(연도·분기 숫자만으로는 안 됨). 다른 의견 표현은 그대로 걸린다.
# 요약 본문(verify)은 "제시했다·발표했다"처럼 회사가 밝힌 것으로 적은 문장만 풀어 준다(AI가 스스로 전망한 글과 가르기 위해).
# 뉴스는 기자·증권가의 전망이라 풀어 주지 않는다.
GUIDANCE_WORD_RE = re.compile(r"전망|(?<![가-힣])예상")
FIGURE_RE = re.compile(r"\d[\d,.]*\s*(?:조|억|만|천)?\s*(?:원|%|명|건|대|개)")
ATTRIBUTED_RE = re.compile(r"제시|발표|밝혔|밝힌|공개|내놓")


# AI 인사이트(summary.insights, #660)에서 쓰지 않는 표현. 원인 해석·시사점은 쓸 수 있다(OPINION_RE를 쓰지 않는다).
# 투자의견·목표가·주가는 애널리스트 Agent 몫, 충분·부족 판정은 검토 몫, 예산 결정 권고는 사람 몫이다.
# AI 자신의 전망도 쓰지 않는다. 회사·문서가 밝힌 전망은 그렇게 밝혀 쓰면(ATTRIBUTED_RE) 문서·뉴스 cite가 있을 때 풀어 준다.
# ponytail: 단어 목록이라 우회 표현은 못 막고, 한 문장에 "밝혔다"와 AI 전망이 섞이면 풀린다. eval.py에서 새면 더한다
INSIGHT_BAN_RE = re.compile(
    r"매수|매도|목표\s*주?가|(?<![가-힣])주가|투자\s*의견|밸류에이션|저평가|고평가|상승\s*여력"  # 투자
    r"|충분|부족|타당|입증"  # 판정
    r"|야\s*(?:한다|할|합|하는)|권고|권장|추천"  # 결정 권고("늘려야 한다"도)
)
INSIGHT_FORECAST_RE = re.compile(
    r"전망|(?<![가-힣])예상|예측|(?<![가-힣])기대(?!신용)|것으로\s*보|[할될늘줄갈올]\s*것(?:이다|으로|이라)|가능성"
)


def insight_ban(text: str, *, doc_cited: bool = False) -> re.Match[str] | None:
    """인사이트 문장에서 찾은 금지 표현. doc_cited(문서·뉴스 cite가 있음)이고 회사·문서가 밝혔다고 적었으면 전망 표현은 보지 않는다."""
    if doc_cited and ATTRIBUTED_RE.search(text):
        return INSIGHT_BAN_RE.search(text)
    return INSIGHT_BAN_RE.search(text) or INSIGHT_FORECAST_RE.search(text)


def opinion(text: str, *, guidance: bool = False, attributed: bool = False) -> re.Match[str] | None:
    """글에서 찾은 의견 표현. guidance면 수치가 있는 가이던스 문장의 전망·예상을 의견으로 보지 않는다.
    attributed면 그 문장이 회사가 제시·발표했다고 밝혀야 풀어 준다."""
    if guidance and FIGURE_RE.search(text) and (not attributed or ATTRIBUTED_RE.search(text)):
        text = GUIDANCE_WORD_RE.sub(" ", text)
    return OPINION_RE.search(text)
