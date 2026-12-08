"""공용 문서(공시 원문·IR 자료)의 목차, 본문 단위 읽기, 본문 낱말 찾기.

화면 조회(`/internal/v1/documents/units`, `/documents/unit`)와 같은 저장소 함수를 쓴다. 화면과 달리 허용 문서
(X-Scope-Allowed-Document-Keys)에 있는 문서만 읽는다. 허용 문서 목록은 research가 기준 시점으로 거른 목록이다.
"""

from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import allowed_document_keys, document_store
from agent_mcp.schemas import DocumentFind, DocumentUnit, DocumentUnitMatch, DocumentUnitRef, DocumentUnits
from errors import DocumentNotAllowed, InvalidQuery
from stores.chroma.documents import DocumentStore

MAX_UNIT_CHARS = 6000       # 본문 한 번에 이만큼 준다
MAX_FIND_KEYWORDS = 10
MAX_FIND_UNITS = 15          # 낱말이 나온 단위를 앞에서부터 이만큼
MAX_LINES_PER_UNIT = 3
MAX_LINE_CHARS = 200

DocumentVersionId = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$", description="문서 버전 번호(document_version_id)")
]


def _doc_version(keys: dict[str, str], document_version_id: str) -> str:
    doc_version = keys.get(document_version_id)
    if doc_version is None:
        raise DocumentNotAllowed("허용 문서가 아니거나 원문이 없는 문서입니다.", document_version_id=document_version_id)
    return doc_version


def list_document_units(
    document_version_id: DocumentVersionId,
    keys: dict[str, str] = Depends(allowed_document_keys),
    store: DocumentStore = Depends(document_store),
) -> DocumentUnits:
    """문서의 본문 단위 목차를 본다. 공시 원문은 절(unit_id 's12' 모양), IR 자료는 쪽('p3' 모양)이다.
    IR 자료는 제목이 '1쪽, 2쪽'뿐이라 무엇이 어디 있는지 모르므로 find_in_document로 먼저 찾는다."""
    units = store.units(_doc_version(keys, document_version_id))
    return DocumentUnits(document_version_id=document_version_id,
                         units=[DocumentUnitRef(unit_id=u["unitId"], title=u["title"], page=u["page"]) for u in units])


def get_document_unit(
    document_version_id: DocumentVersionId,
    unit_id: Annotated[str, Field(pattern=r"^[sp]\d{1,6}$", description="본문 단위 번호. 예 's12', 'p3'")],
    start_char: Annotated[int, Field(ge=0, description="이 글자 위치부터 준다. 이어 읽을 때 next_start_char를 넣는다")] = 0,
    keys: dict[str, str] = Depends(allowed_document_keys),
    store: DocumentStore = Depends(document_store),
) -> DocumentUnit:
    """본문 단위 하나(공시의 절, IR의 쪽)를 읽는다. 본문 안 표 자리에는 표 번호만 있어 table_ids를 get_document_table
    ('#'이 있는 번호) 또는 get_filing_table로 연다. 길면 일부만 주고 truncated와 next_start_char로 알린다."""
    unit = store.unit(_doc_version(keys, document_version_id), unit_id)
    text = unit["text"] or ""
    part = text[start_char:start_char + MAX_UNIT_CHARS]
    end = start_char + len(part)
    return DocumentUnit(document_version_id=document_version_id, unit_id=unit["unitId"], title=unit["title"],
                        page=unit["page"], text=part, table_ids=unit["tableIds"], total_chars=len(text),
                        truncated=end < len(text), next_start_char=end if end < len(text) else None,
                        cite=f"[doc:{document_version_id}]")


def find_in_document(
    document_version_id: DocumentVersionId,
    keywords: Annotated[
        list[str],
        Field(min_length=1, max_length=MAX_FIND_KEYWORDS,
              description="찾을 낱말. 뜻이 비슷한 말은 찾지 못하므로 같은 뜻의 낱말을 여러 개 넣는다. 예: '해킹', '침해', '유심'"),
    ],
    keys: dict[str, str] = Depends(allowed_document_keys),
    store: DocumentStore = Depends(document_store),
) -> DocumentFind:
    """문서 하나의 본문 전체에서 낱말이 나오는 곳을 찾는다. 대소문자를 가리지 않는 글자 일치다.
    문서에 그 내용이 없다고 하기 전에 이 도구로 확인한다. 낱말이 많이 나온 단위가 앞이다.
    맞은 줄은 일부라 내용은 get_document_unit으로 그 단위를 읽어 확인한다."""
    doc_version = _doc_version(keys, document_version_id)
    words = list(dict.fromkeys(k.strip().lower() for k in keywords if k.strip()))
    if not words:
        raise InvalidQuery("찾을 낱말이 없습니다.")
    found: list[tuple[int, int, DocumentUnitMatch]] = []
    for order, ref in enumerate(store.units(doc_version)):
        unit = store.unit(doc_version, ref["unitId"])
        lines = [ln.strip() for ln in (unit["text"] or "").splitlines() if ln.strip()]
        hit = [ln for ln in lines if any(w in ln.lower() for w in words)]
        if not hit:
            continue
        count = sum(ln.lower().count(w) for ln in hit for w in words)
        found.append((-count, order, DocumentUnitMatch(
            unit_id=unit["unitId"], title=unit["title"], page=unit["page"],
            lines=[ln[:MAX_LINE_CHARS] for ln in hit[:MAX_LINES_PER_UNIT]], table_ids=unit["tableIds"])))
    found.sort(key=lambda f: (f[0], f[1]))
    return DocumentFind(document_version_id=document_version_id, keywords=words,
                        units=[m for _, _, m in found[:MAX_FIND_UNITS]], truncated=len(found) > MAX_FIND_UNITS,
                        cite=f"[doc:{document_version_id}]")
