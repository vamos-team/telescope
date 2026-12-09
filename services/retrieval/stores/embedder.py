from __future__ import annotations

import array
import base64
import http.client
import json
import urllib.error
import urllib.request

from opentelemetry.propagate import inject

from errors import EmbedUnavailable


class QueryEmbedder:
    def __init__(self, base_url: str, timeout: float) -> None:
        self._url = base_url.rstrip("/") + "/embed"
        self._timeout = timeout

    def encode(self, embed: str, text: str) -> list[float]:
        model, _, revision = embed.rpartition("@")
        payload = json.dumps({"model": model, "revision": revision or None, "texts": [text]}).encode()
        headers = {"Content-Type": "application/json"}
        inject(headers)
        req = urllib.request.Request(self._url, data=payload, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as res:
                body = json.loads(res.read())
            rows, dim = body["shape"]
            flat = array.array("f")
            flat.frombytes(base64.b64decode(body["vectors"], validate=True))
        except urllib.error.HTTPError as e:
            raise EmbedUnavailable("검색어를 임베딩하지 못했습니다.", status=e.code) from e
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as e:
            raise EmbedUnavailable("검색어를 임베딩하지 못했습니다.") from e
        if rows != 1 or not isinstance(dim, int) or dim < 1 or len(flat) != dim:
            raise EmbedUnavailable("검색어 임베딩 결과의 모양이 틀렸습니다.")
        return flat.tolist()
