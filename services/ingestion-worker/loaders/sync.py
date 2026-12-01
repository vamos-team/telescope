"""적재 배치가 부르는 적재 묶음: 재무제표 판(#248 statements) → 잠정실적(추정) → IR 문서(ChromaDB). 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import logging
from pathlib import Path

from loaders import ir_documents, prelim, xbrl
from loaders.statements.store import load_zips

log = logging.getLogger(__name__)


def load(out: str | Path, zips: list[Path], taxonomy_dir: str | Path = xbrl.TAXONOMY_DIR) -> dict:
    import duckdb
    stats = load_zips(out, zips, taxonomy_dir)
    raw_dir = Path(zips[0]).parents[2]
    con = duckdb.connect(str(out))
    try:
        con.execute("BEGIN")
        stats["prelim"] = prelim.load_into(con, raw_dir)
        con.execute("COMMIT")
        log.info("잠정실적 적재: %s", stats["prelim"])
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    data_dir = raw_dir.parent
    chroma = ir_documents._env("CHROMA_URL") or str(data_dir / "chroma")
    try:
        stats["documents"] = ir_documents.load(raw_dir, data_dir / "documents", chroma, log=log.info)
        log.info("IR 문서 적재: %s", stats["documents"])
    except Exception as e:
        log.exception("IR 문서 적재 실패")
        stats["documents"] = {"error": type(e).__name__}
    return stats
