from pathlib import Path

from src.evidence.document_integrity import EvidenceDocumentStore
from src.lpsme.storage import LPSMEStorage


def test_evidence_store_uses_lpsme_workspace_database(tmp_path: Path):
    database = tmp_path / "lpsme.duckdb"
    evidence_file = tmp_path / "company-extract.pdf"
    evidence_file.write_bytes(b"sample registry extract")

    with LPSMEStorage(str(database), workspace_id="workspace-alpha") as storage:
        evidence = EvidenceDocumentStore.from_lpsme_storage(storage)
        document = evidence.register_document(
            file_path=evidence_file,
            entity_type="ORGANIZATION",
            entity_id="ORG-001",
            source_id="CNRC_SIDJILCOM",
            source_reference="registry-reference-001",
            actor="integration-test",
        )

        assert evidence.get_document(document.document_id) == document
        assert evidence.verify_document(document.document_id).status == "MATCH"
        assert evidence.verify_event_chain()

    with LPSMEStorage(str(database), workspace_id="workspace-beta") as storage:
        evidence = EvidenceDocumentStore.from_lpsme_storage(storage)
        assert evidence.get_document(document.document_id) is None
