# ACCESS ALGERIA — Evidence Integrity V1

## Files
- `src/evidence/document_integrity.py`
- `tests/test_evidence_document_integrity.py`

## Install
Extract this archive into the repository root, preserving folders.

## Integration with existing LPSME storage
```python
from src.evidence.document_integrity import EvidenceDocumentStore

with LPSMEStorage(db_path, workspace_id=workspace_id) as storage:
    evidence = EvidenceDocumentStore(storage.conn, storage.workspace_id)
    document = evidence.register_document(
        file_path=r"C:\\evidence\\company-extract.pdf",
        entity_type="ORGANIZATION",
        entity_id="ORG-123",
        source_id="CNRC_SIDJILCOM",
        source_reference="CNRC record reference",
        actor="user-id",
    )
    check = evidence.verify_document(document.document_id)
```

## Verify
```powershell
python -m pytest tests/test_evidence_document_integrity.py -q
python -m ruff check src/evidence/document_integrity.py tests/test_evidence_document_integrity.py
```

## Integrity boundary
- `MATCH`: current file bytes match the SHA-256 and size recorded at registration.
- `MISMATCH`: file exists but its bytes or size changed.
- `MISSING`: registered file is no longer available at its recorded path.
- The event chain is tamper-evident, not tamper-proof. An administrator who can rewrite the database can also rewrite the chain.
- A hash does not prove that a document is authentic or was issued by the claimed source. Source authenticity remains a separate verification decision.
- The module stores a resolved local file path; keep evidence files in a controlled repository location with appropriate access controls.
