"""P07 Evidence Provenance and Traceability Module for ACCESS ALGERIA.

Connects market intelligence observations and opportunity records to their origins,
provenance history, verification status, and data lineage.
Supports optional durable JSONL persistence.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from src.evidence.source_registry import SourceRegistry


@dataclass(frozen=True)
class ProvenanceRecord:
    provenance_id: str
    source_id: str
    record_key: str
    retrieved_at: str
    source_url: str
    validation_status: str
    confidence_level: str | None
    lineage_metadata: dict[str, Any] = field(default_factory=dict)


class ProvenanceTracker:
    """Tracks provenance lineage with optional persistent JSONL storage."""

    def __init__(
        self,
        registry: SourceRegistry | None = None,
        storage_path: Path | str | None = None,
    ) -> None:
        self.registry = registry or SourceRegistry()
        self.storage_path = Path(storage_path) if storage_path is not None else None
        self._provenance_store: dict[str, ProvenanceRecord] = {}

        if self.storage_path is not None:
            self._load_records()

    def _load_records(self) -> None:
        """Restore previously persisted provenance records."""

        if self.storage_path is None or not self.storage_path.exists():
            return

        with self.storage_path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue

                try:
                    payload = json.loads(line)
                    record = ProvenanceRecord(**payload)
                except (json.JSONDecodeError, TypeError, KeyError) as exc:
                    raise ValueError(
                        "Invalid provenance ledger record "
                        f"at line {line_number}: {exc}"
                    ) from exc

                self._provenance_store[record.provenance_id] = record

    def _persist_record(self, record: ProvenanceRecord) -> None:
        """Append a provenance record to the durable JSONL ledger."""

        if self.storage_path is None:
            return

        self.storage_path.parent.mkdir(parents=True, exist_ok=True)

        with self.storage_path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(
                json.dumps(
                    asdict(record),
                    ensure_ascii=False,
                    sort_keys=True,
                    allow_nan=False,
                )
            )
            handle.write("\n")
            handle.flush()

    def register_provenance(
        self,
        *,
        source_id: str,
        record_key: str,
        source_url: str,
        validation_status: str = "UNVERIFIED",
        confidence_level: str | None = None,
        lineage_metadata: dict[str, Any] | None = None,
    ) -> ProvenanceRecord:
        source = self.registry.get_source(source_id)
        if source is None:
            raise ValueError(
                f"Source ID '{source_id}' is not registered in the SourceRegistry."
            )

        record = ProvenanceRecord(
            provenance_id=f"prov-{source_id.lower()}-{uuid4().hex}",
            source_id=source_id,
            record_key=record_key,
            retrieved_at=datetime.now(UTC).isoformat(),
            source_url=source_url,
            validation_status=validation_status,
            confidence_level=confidence_level,
            lineage_metadata=lineage_metadata or {},
        )

        self._persist_record(record)
        self._provenance_store[record.provenance_id] = record

        return record

    def get_provenance(self, provenance_id: str) -> ProvenanceRecord | None:
        return self._provenance_store.get(provenance_id)

    def list_provenance(self) -> tuple[ProvenanceRecord, ...]:
        """Return all known provenance records in insertion order."""
        return tuple(self._provenance_store.values())
