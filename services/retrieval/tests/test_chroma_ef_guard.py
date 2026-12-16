import pytest

from config import Settings
from errors import DocumentsUnavailable
from stores.chroma.documents import DocumentStore, _reject_stored_embedding_function

EVIL = {"type": "known", "name": "sentence_transformer",
        "config": {"model_name": "attacker/model", "device": "cpu", "normalize_embeddings": False,
                   "kwargs": {"trust_remote_code": True}}}


class FakeModel:
    def __init__(self, schema):
        self.serialized_schema = schema


class FakeCollection:
    def __init__(self, configuration=None, schema=None):
        self.configuration_json = configuration or {"embedding_function": {"type": "legacy"}}
        self._schema = schema

    def get_model(self):
        return FakeModel(self._schema)


def test_rejects_embedding_function_in_configuration() -> None:
    with pytest.raises(DocumentsUnavailable, match="sentence_transformer"):
        _reject_stored_embedding_function(FakeCollection(configuration={"embedding_function": EVIL}))


def test_rejects_embedding_function_in_schema() -> None:
    schema = {"defaults": {"float_list": {"vector_index": {"config": {"embedding_function": EVIL}}}}}
    with pytest.raises(DocumentsUnavailable, match="sentence_transformer"):
        _reject_stored_embedding_function(FakeCollection(schema=schema))


def test_rejects_named_unknown_in_dense_schema() -> None:
    schema = {"defaults": {"float_list": {"vector_index": {"config": {"embedding_function": {**EVIL, "type": "unknown"}}}}}}
    with pytest.raises(DocumentsUnavailable, match="sentence_transformer"):
        _reject_stored_embedding_function(FakeCollection(schema=schema))


def test_allows_legacy_and_unknown() -> None:
    schema = {"defaults": {
        "float_list": {"vector_index": {"config": {"embedding_function": {"type": "legacy"}}}},
        "sparse_vector": {"sparse_vector_index": {"config": {"embedding_function": {"type": "unknown"}}}}}}
    _reject_stored_embedding_function(FakeCollection(schema=schema))


def test_store_does_not_open_collection_with_embedding_function(chroma_path, monkeypatch) -> None:
    import stores.chroma.documents as D

    store = DocumentStore(Settings(internal_api_key="k", chroma_local_path=str(chroma_path)))

    class Client:
        def get_collection(self, name):
            return FakeCollection(configuration={"embedding_function": EVIL})

    monkeypatch.setattr(store, "_client", lambda: Client())
    with pytest.raises(DocumentsUnavailable):
        store._open(D.COLLECTION)
    assert D.COLLECTION not in store._collections
