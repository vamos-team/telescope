import tempfile
import unittest

from loaders import ir_documents as I

EVIL = {"type": "known", "name": "sentence_transformer",
        "config": {"model_name": "attacker/model", "device": "cpu", "normalize_embeddings": False,
                   "kwargs": {"trust_remote_code": True}}}


class FakeModel:
    def __init__(self, schema):
        self.serialized_schema = schema


class FakeCollection:
    name = "documents"

    def __init__(self, configuration=None, schema=None):
        self.configuration_json = configuration or {"embedding_function": {"type": "legacy"}}
        self._schema = schema

    def get_model(self):
        return FakeModel(self._schema)


def vector_schema(ef):
    return {"defaults": {"float_list": {"vector_index": {"config": {"embedding_function": ef}}}}}


class ChromaEmbeddingFunctionGuardTest(unittest.TestCase):
    def test_rejects_embedding_function_in_configuration(self):
        with self.assertRaisesRegex(RuntimeError, "sentence_transformer"):
            I._reject_stored_embedding_function(FakeCollection(configuration={"embedding_function": EVIL}))

    def test_rejects_embedding_function_in_schema(self):
        with self.assertRaisesRegex(RuntimeError, "sentence_transformer"):
            I._reject_stored_embedding_function(FakeCollection(schema=vector_schema(EVIL)))

    def test_rejects_sparse_embedding_function_in_schema_key(self):
        schema = {"keys": {"text": {"sparse_vector": {"sparse_vector_index": {"config": {
            "embedding_function": {"type": "known", "name": "bm25", "config": {}}}}}}}}
        with self.assertRaisesRegex(RuntimeError, "bm25"):
            I._reject_stored_embedding_function(FakeCollection(schema=schema))

    def test_rejects_named_unknown_in_dense_schema(self):
        with self.assertRaisesRegex(RuntimeError, "sentence_transformer"):
            I._reject_stored_embedding_function(FakeCollection(schema=vector_schema({**EVIL, "type": "unknown"})))

    def test_allows_legacy_and_unknown(self):
        schema = {"defaults": {
            "float_list": {"vector_index": {"config": {"embedding_function": {"type": "legacy"}}}},
            "sparse_vector": {"sparse_vector_index": {"config": {"embedding_function": {"type": "unknown"}}}}}}
        I._reject_stored_embedding_function(FakeCollection(schema=schema))

    def test_collection_created_by_loader_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            collection = I._collection(tmp)
            units = I._units_collection(collection)
            self.assertEqual((collection.name, units.name), (I.COLLECTION, I.UNITS))


if __name__ == "__main__":
    unittest.main()
