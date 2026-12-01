"""Workspace-scoped document integrity and evidence lineage for ACCESS ALGERIA.

SHA-256 establishes byte-level integrity relative to registration time. It does
not establish that a document is authentic or was issued by the claimed source.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar, Literal

import duckdb

EntityType = Literal["ORGANIZATION", "INSTITUTION", "RELATIONSHIP", "CONTACT"]
IntegrityStatus = Literal["MATCH", "MISMATCH", "MISSING"]


@dataclass(frozen=True)
class EvidenceDocument:
    document_id: str
    workspace_id: str
    entity_type: EntityType
    entity_id: str
    source_id: str
    source_reference: str
    file_path: str
    media_type: str
    file_size: int
    sha256: str
    registered_at: str
    metadata: dict[str, Any]


@dataclass(frozen=True)
class IntegrityCheck:
    document_id: str
    status: IntegrityStatus
    expected_sha256: str
    actual_sha256: str | None
    expected_size: int
    actual_size: int | None
    checked_at: str


@dataclass(frozen=True)
class LineageEvent:
    event_id: str
    workspace_id: str
    document_id: str
    event_type: str
    occurred_at: str
    actor: str
    details: dict[str, Any]
    previous_hash: str
    event_hash: str


class EvidenceDocumentStore:
    """Persists document fingerprints and hash-linked lineage in a DuckDB connection.

    Pass the connection and workspace_id from an existing LPSMEStorage instance
    to keep evidence records in the same workspace-scoped database.
    """

    _ENTITY_TYPES: ClassVar[frozenset[str]] = frozenset({"ORGANIZATION", "INSTITUTION", "RELATIONSHIP", "CONTACT"})

    def __init__(self, connection: duckdb.DuckDBPyConnection, workspace_id: str) -> None:
        if not isinstance(workspace_id, str) or not workspace_id.strip():
            raise ValueError("A valid workspace_id is required.")
        self.conn = connection
        self.workspace_id = workspace_id.strip()
        self._init_schema()

    @classmethod
    def from_lpsme_storage(cls, storage: Any) -> "EvidenceDocumentStore":
        """Reuse the existing LPSME database connection and workspace."""
        connection = getattr(storage, "conn", None)
        workspace_id = getattr(storage, "workspace_id", None)
        if connection is None or not isinstance(workspace_id, str) or not workspace_id.strip():
            raise TypeError("storage must expose conn and a non-empty workspace_id.")
        return cls(connection, workspace_id)

    def _init_schema(self) -> None:
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS evidence_documents (
                workspace_id VARCHAR NOT NULL,
                document_id VARCHAR NOT NULL,
                entity_type VARCHAR NOT NULL,
                entity_id VARCHAR NOT NULL,
                source_id VARCHAR NOT NULL,
                source_reference VARCHAR NOT NULL,
                file_path VARCHAR NOT NULL,
                media_type VARCHAR NOT NULL,
                file_size BIGINT NOT NULL,
                sha256 VARCHAR NOT NULL,
                registered_at VARCHAR NOT NULL,
                metadata_json VARCHAR NOT NULL,
                PRIMARY KEY (workspace_id, document_id)
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS evidence_document_events (
                workspace_id VARCHAR NOT NULL,
                sequence BIGINT NOT NULL,
                event_id VARCHAR NOT NULL,
                document_id VARCHAR NOT NULL,
                event_type VARCHAR NOT NULL,
                occurred_at VARCHAR NOT NULL,
                actor VARCHAR NOT NULL,
                details_json VARCHAR NOT NULL,
                previous_hash VARCHAR NOT NULL,
                event_hash VARCHAR NOT NULL,
                PRIMARY KEY (workspace_id, sequence),
                UNIQUE (workspace_id, event_id)
            )
        """)

    @staticmethod
    def _fingerprint(path: Path) -> tuple[str, int]:
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        return digest.hexdigest(), size

    @staticmethod
    def _canonical_json(value: dict[str, Any]) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def _append_event(
        self,
        *,
        document_id: str,
        event_type: str,
        actor: str,
        details: dict[str, Any],
    ) -> LineageEvent:
        previous = self.conn.execute(
            """SELECT event_hash FROM evidence_document_events
               WHERE workspace_id = ? ORDER BY sequence DESC LIMIT 1""",
            [self.workspace_id],
        ).fetchone()
        previous_hash = previous[0] if previous else "GENESIS"
        row = self.conn.execute(
            """SELECT COALESCE(MAX(sequence), 0) + 1
               FROM evidence_document_events WHERE workspace_id = ?""",
            [self.workspace_id],
        ).fetchone()
        sequence = int(row[0])
        occurred_at = datetime.now(UTC).isoformat()
        event_id = str(uuid.uuid4())
        payload = {
            "workspace_id": self.workspace_id,
            "sequence": sequence,
            "event_id": event_id,
            "document_id": document_id,
            "event_type": event_type,
            "occurred_at": occurred_at,
            "actor": actor,
            "details": details,
            "previous_hash": previous_hash,
        }
        event_hash = hashlib.sha256(self._canonical_json(payload).encode("utf-8")).hexdigest()
        self.conn.execute(
            """INSERT INTO evidence_document_events
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                self.workspace_id, sequence, event_id, document_id, event_type,
                occurred_at, actor, self._canonical_json(details), previous_hash, event_hash,
            ],
        )
        return LineageEvent(
            event_id, self.workspace_id, document_id, event_type, occurred_at,
            actor, details, previous_hash, event_hash,
        )

    def register_document(
        self,
        *,
        file_path: str | Path,
        entity_type: EntityType,
        entity_id: str,
        source_id: str,
        source_reference: str,
        actor: str,
        metadata: dict[str, Any] | None = None,
    ) -> EvidenceDocument:
        if entity_type not in self._ENTITY_TYPES:
            raise ValueError(f"Unsupported entity_type: {entity_type}")
        for name, value in {
            "entity_id": entity_id,
            "source_id": source_id,
            "source_reference": source_reference,
            "actor": actor,
        }.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string.")

        path = Path(file_path).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("file_path must point to a regular file.")
        sha256, size = self._fingerprint(path)
        registered_at = datetime.now(UTC).isoformat()
        document_id = str(uuid.uuid4())
        media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        safe_metadata = dict(metadata or {})
        metadata_json = self._canonical_json(safe_metadata)

        self.conn.execute(
            """INSERT INTO evidence_documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                self.workspace_id, document_id, entity_type, entity_id.strip(),
                source_id.strip(), source_reference.strip(), str(path), media_type,
                size, sha256, registered_at, metadata_json,
            ],
        )
        self._append_event(
            document_id=document_id,
            event_type="DOCUMENT_REGISTERED",
            actor=actor.strip(),
            details={"sha256": sha256, "file_size": size, "entity_type": entity_type,
                     "entity_id": entity_id.strip(), "source_id": source_id.strip()},
        )
        return EvidenceDocument(
            document_id, self.workspace_id, entity_type, entity_id.strip(),
            source_id.strip(), source_reference.strip(), str(path), media_type,
            size, sha256, registered_at, safe_metadata,
        )

    def get_document(self, document_id: str) -> EvidenceDocument | None:
        row = self.conn.execute(
            """SELECT document_id, workspace_id, entity_type, entity_id, source_id,
                      source_reference, file_path, media_type, file_size, sha256,
                      registered_at, metadata_json
               FROM evidence_documents
               WHERE workspace_id = ? AND document_id = ?""",
            [self.workspace_id, document_id],
        ).fetchone()
        if row is None:
            return None
        return EvidenceDocument(
            *row[:11], json.loads(row[11]),
        )

    def verify_document(self, document_id: str, *, actor: str = "SYSTEM") -> IntegrityCheck:
        document = self.get_document(document_id)
        if document is None:
            raise KeyError(f"Document '{document_id}' was not found in this workspace.")
        path = Path(document.file_path)
        checked_at = datetime.now(UTC).isoformat()
        if not path.is_file():
            result = IntegrityCheck(
                document_id, "MISSING", document.sha256, None,
                document.file_size, None, checked_at,
            )
        else:
            actual_hash, actual_size = self._fingerprint(path)
            status: IntegrityStatus = (
                "MATCH" if actual_hash == document.sha256 and actual_size == document.file_size
                else "MISMATCH"
            )
            result = IntegrityCheck(
                document_id, status, document.sha256, actual_hash,
                document.file_size, actual_size, checked_at,
            )
        self._append_event(
            document_id=document_id,
            event_type=f"INTEGRITY_CHECK_{result.status}",
            actor=actor,
            details=asdict(result),
        )
        return result

    def get_lineage(self, document_id: str) -> list[LineageEvent]:
        rows = self.conn.execute(
            """SELECT event_id, workspace_id, document_id, event_type, occurred_at,
                      actor, details_json, previous_hash, event_hash
               FROM evidence_document_events
               WHERE workspace_id = ? AND document_id = ?
               ORDER BY sequence""",
            [self.workspace_id, document_id],
        ).fetchall()
        return [
            LineageEvent(
                row[0], row[1], row[2], row[3], row[4], row[5],
                json.loads(row[6]), row[7], row[8],
            )
            for row in rows
        ]

    def verify_event_chain(self) -> bool:
        rows = self.conn.execute(
            """SELECT sequence, event_id, document_id, event_type, occurred_at,
                      actor, details_json, previous_hash, event_hash
               FROM evidence_document_events
               WHERE workspace_id = ? ORDER BY sequence""",
            [self.workspace_id],
        ).fetchall()
        previous_hash = "GENESIS"
        for expected_sequence, row in enumerate(rows, start=1):
            sequence, event_id, document_id, event_type, occurred_at, actor, details_json, stored_previous, stored_hash = row
            if sequence != expected_sequence or stored_previous != previous_hash:
                return False
            payload = {
                "workspace_id": self.workspace_id,
                "sequence": sequence,
                "event_id": event_id,
                "document_id": document_id,
                "event_type": event_type,
                "occurred_at": occurred_at,
                "actor": actor,
                "details": json.loads(details_json),
                "previous_hash": stored_previous,
            }
            calculated = hashlib.sha256(self._canonical_json(payload).encode("utf-8")).hexdigest()
            if calculated != stored_hash:
                return False
            previous_hash = stored_hash
        return True
