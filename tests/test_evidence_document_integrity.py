from pathlib import Path

import duckdb
import pytest

from src.evidence.document_integrity import EvidenceDocumentStore


@pytest.fixture
def store():
    connection = duckdb.connect(":memory:")
    instance = EvidenceDocumentStore(connection, "workspace-a")
    yield instance
    connection.close()


def register(store, path: Path):
    return store.register_document(
        file_path=path,
        entity_type="ORGANIZATION",
        entity_id="ORG-001",
        source_id="CNRC_SIDJILCOM",
        source_reference="registry-record-001",
        actor="tester",
    )


def test_register_and_verify_unchanged_document(store, tmp_path):
    path = tmp_path / "registry.pdf"
    path.write_bytes(b"official-record-sample")
    document = register(store, path)

    result = store.verify_document(document.document_id)

    assert result.status == "MATCH"
    assert result.expected_sha256 == result.actual_sha256
    assert store.verify_event_chain()


def test_detect_modified_document(store, tmp_path):
    path = tmp_path / "registry.pdf"
    path.write_bytes(b"version-one")
    document = register(store, path)
    path.write_bytes(b"version-two")

    result = store.verify_document(document.document_id)

    assert result.status == "MISMATCH"
    assert result.expected_sha256 != result.actual_sha256


def test_detect_missing_document(store, tmp_path):
    path = tmp_path / "registry.pdf"
    path.write_bytes(b"record")
    document = register(store, path)
    path.unlink()

    assert store.verify_document(document.document_id).status == "MISSING"


def test_workspace_isolation(store, tmp_path):
    path = tmp_path / "record.pdf"
    path.write_bytes(b"record")
    document = register(store, path)
    other_workspace = EvidenceDocumentStore(store.conn, "workspace-b")

    assert other_workspace.get_document(document.document_id) is None
    with pytest.raises(KeyError):
        other_workspace.verify_document(document.document_id)


def test_lineage_is_returned_and_chain_validates(store, tmp_path):
    path = tmp_path / "record.pdf"
    path.write_bytes(b"record")
    document = register(store, path)
    store.verify_document(document.document_id, actor="reviewer")

    events = store.get_lineage(document.document_id)

    assert [event.event_type for event in events] == [
        "DOCUMENT_REGISTERED",
        "INTEGRITY_CHECK_MATCH",
    ]
    assert store.verify_event_chain()


def test_reject_invalid_entity_type(store, tmp_path):
    path = tmp_path / "record.pdf"
    path.write_bytes(b"record")
    with pytest.raises(ValueError, match="Unsupported entity_type"):
        store.register_document(
            file_path=path,
            entity_type="UNKNOWN",
            entity_id="X",
            source_id="SRC",
            source_reference="REF",
            actor="tester",
        )
