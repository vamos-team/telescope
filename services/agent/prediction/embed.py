"""문서 검색 질의 임베딩. MCP 문서 검색(`search_documents`)은 질의 벡터를 받으므로 agent가 질의를 벡터로 바꿔 넘긴다.

질의는 그 판의 공용 문서 조각을 만든 모델(`ctx.data_version.embed` = `모델@커밋`)로 만든다. 벡터는 모델 서빙(`services/model-server`)이
적재 코드와 같은 방식(최대 256토큰, 정규화, 모델에 질의 앞머리가 있으면 사용)으로 만든다. 다르면 같은 모델이어도 벡터가 어긋난다.
"""

from prediction.model_client import ModelServerClient


def parse_embed(embed: str) -> tuple[str, str | None]:
    """`모델@커밋` → (모델, 커밋). 커밋이 비면 None."""
    model, _, revision = embed.rpartition("@")
    if not model:
        return embed, None
    return model, revision or None


class QueryEmbedder:
    def __init__(self, client: ModelServerClient) -> None:
        self._client = client

    def encode(self, embed: str, texts: list[str], *, timeout: float | None = None) -> list[list[float]]:
        model, revision = parse_embed(embed)
        if timeout is not None:
            return self._client.embed(model, revision, texts, timeout=timeout)
        return self._client.embed(model, revision, texts)
