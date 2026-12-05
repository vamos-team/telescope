"""시세 원본(siseJson)·기업개황 원본(OpenDART company.json) 파서. 원본 열·필드를 모두 남긴다. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import ast
import json
from datetime import date
from pathlib import Path

COLUMNS = {"날짜": "trade_date", "시가": "open", "고가": "high", "저가": "low", "종가": "close", "거래량": "volume",
           "외국인소진율": "foreign_exhaustion_rate"}
COMPANY_FIELDS = ("corp_code", "corp_name", "corp_name_eng", "stock_name", "stock_code", "ceo_nm", "corp_cls",
                  "jurir_no", "bizr_no", "adres", "hm_url", "ir_url", "phn_no", "fax_no", "induty_code", "est_dt",
                  "acc_mt")


def sise_rows(raw: bytes) -> tuple[list[str], list[dict]]:
    table = ast.literal_eval(raw.decode("utf-8", "replace").strip())
    header = [str(h).strip() for h in table[0]]
    rows = []
    for r in table[1:]:
        row = {"extra": {}}
        for h, v in zip(header, r):
            if h in COLUMNS:
                row[COLUMNS[h]] = v
            else:
                row["extra"][h] = v
        d = str(row.get("trade_date") or "")
        row["trade_date"] = date(int(d[:4]), int(d[4:6]), int(d[6:8]))
        rows.append(row)
    return header, rows


def company(raw: bytes) -> dict:
    data = json.loads(raw)
    row = {k: (str(data[k]).strip() if data.get(k) is not None else None) for k in COMPANY_FIELDS}
    row["raw_json"] = raw.decode("utf-8")
    return row


def price_snapshots(raw_dir: Path) -> list[tuple[dict, bytes]]:
    out = []
    for meta in sorted((Path(raw_dir) / "stock_price").glob("*/*.meta.json")):
        m = json.loads(meta.read_text(encoding="utf-8"))
        out.append((m, (Path(raw_dir) / m["file"]).read_bytes()))
    return out


def companies(raw_dir: Path) -> list[tuple[dict, bytes]]:
    out = []
    for meta in sorted((Path(raw_dir) / "dart_company").glob("*/*.meta.json")):
        m = json.loads(meta.read_text(encoding="utf-8"))
        out.append((m, (Path(raw_dir) / m["file"]).read_bytes()))
    return out
