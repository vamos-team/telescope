"""적재 배치가 부르는 적재 묶음: 재무제표 판(#248 statements) → 잠정실적(추정) → IR·정기공시 원문(ChromaDB). 명세: docs/ai/document-loading.md"""
from __future__ import annotations

import logging
from pathlib import Path

from loaders import dart_documents, ir_documents, prelim, xbrl
from loaders.statements.store import load_zips

log = logging.getLogger(__name__)


def load(out: str | Path, zips: list[Path], taxonomy_dir: str | Path = xbrl.TAXONOMY_DIR,
         corp_codes: list[str] | None = None) -> dict:
    import duckdb
    stats = load_zips(out, zips, taxonomy_dir, corp_codes)
    corps = sorted(set(corp_codes or ()) | {Path(z).parent.name for z in zips})
    raw_dir = Path(zips[0]).parents[2]
    con = duckdb.connect(str(out))
    try:
        con.execute("BEGIN")
        stats["prelim"] = prelim.load_into(con, raw_dir, corps)
        con.execute("COMMIT")
        log.info("잠정실적 적재: %s", stats["prelim"])
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    data_dir = raw_dir.parent
    chroma = ir_documents._env("CHROMA_URL") or str(data_dir / "chroma")
    steps = (("documents", ir_documents.load, [c for c in corps if c in ir_documents.IR_CORPS]),
             ("dart_documents", dart_documents.load, corps))
    for name, step, codes in steps:
        try:
            stats[name] = step(raw_dir, data_dir / "documents", chroma, codes, log=log.info)
            log.info("%s 적재: %s", name, stats[name])
        except Exception as e:
            log.exception("%s 적재 실패", name)
            stats[name] = {"error": type(e).__name__}
    return stats
