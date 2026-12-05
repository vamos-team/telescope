"""OpenDART 기업개황(company.json) 원본 수집. 바뀔 때마다 응답 그대로 남긴다. 명세: docs/ai/news-market-loading.md"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collectors import dart_xbrl

SOURCE = "dart_company"
REFRESH_DAYS = 30


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _metas(folder: Path) -> list[dict]:
    return sorted((json.loads(m.read_text(encoding="utf-8")) for m in folder.glob("*.meta.json")),
                  key=lambda m: m["collected_at"])


def fetch(corp_code: str, raw_dir: Path = dart_xbrl.RAW_DIR, key: str | None = None, get=dart_xbrl._get,
          now: datetime | None = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    folder = raw_dir / SOURCE / corp_code
    metas = _metas(folder)
    if metas and stamp - datetime.fromisoformat(metas[-1]["checked_at"]) < timedelta(days=REFRESH_DAYS):
        return "exists"
    raw = get("company.json", {"corp_code": corp_code}, key or dart_xbrl._api_key())
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise dart_xbrl.DartError("", f"JSON이 아닌 응답 (company.json {corp_code})") from e
    if not isinstance(data, dict) or data.get("status") != "000":
        status = data.get("status", "") if isinstance(data, dict) else ""
        raise dart_xbrl.DartError(status, (data.get("message") if isinstance(data, dict) else "") or "기업개황 조회 실패")
    digest = hashlib.sha256(raw).hexdigest()
    same = metas[-1] if metas and metas[-1]["sha256"] == digest else None
    meta = same or {"source": SOURCE, "corp_code": corp_code, "url": "company.json", "collected_at": stamp.isoformat(),
                    "sha256": digest, "file": f"{SOURCE}/{corp_code}/{stamp:%Y%m%dT%H%M%SZ}.json"}
    if same is None:
        _write(raw_dir / meta["file"], raw)
    meta["checked_at"] = stamp.isoformat()
    _write(raw_dir / meta["file"].replace(".json", ".meta.json"),
           json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
    return "unchanged" if same else "saved"
