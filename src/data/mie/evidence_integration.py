from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from src.data.mie.metadata import SOURCES
from src.evidence.provenance import ProvenanceTracker
from src.evidence.source_registry import (
    SourceCategory,
    SourceMetadataRecord,
    SourceRegistry,
    SourceStatus,
)


def build_mie_source_registry() -> SourceRegistry:
    """Register native MIE sources without replacing their original IDs."""

    registry = SourceRegistry()

    for source in SOURCES.values():
        category = (
            SourceCategory.TRADE_DATABASE
            if source.provider == "UN Comtrade"
            else SourceCategory.INTERNATIONAL_ECONOMIC
        )

        status = (
            SourceStatus.ACTIVE
            if source.status == "ACTIVE"
            else SourceStatus.PENDING_VERIFICATION
        )

        record = SourceMetadataRecord(
            source_id=source.source_id,
            source_name=source.definition,
            category=category,
            publisher=source.provider,
            official_url=(
                "https://comtradeapi.un.org"
                if source.provider == "UN Comtrade"
                else "https://api.worldbank.org"
            ),
            geography=source.geography,
            data_domain="Market Intelligence",
            last_verification_date=datetime.now(UTC).date().isoformat(),
            status=status,
            license_conditions="Subject to provider terms and source limitations",
        )

        registry.register_source(record)

    return registry


def create_mie_provenance_tracker(
    storage_path: Path | str | None = None,
) -> ProvenanceTracker:
    """Create a persistent provenance tracker for native MIE sources."""

    if storage_path is None:
        configured_path = os.getenv("ACCESS_ALGERIA_PROVENANCE_PATH")

        storage_path = (
            Path(configured_path)
            if configured_path
            else Path.home()
            / ".access_algeria"
            / "provenance"
            / "mie_provenance.jsonl"
        )

    return ProvenanceTracker(
        registry=build_mie_source_registry(),
        storage_path=storage_path,
    )


def create_observation_identity(
    *,
    source_id: str,
    indicator_id: str,
    unit: str,
    geography: str,
    period: str,
    attributes: dict | None = None,
) -> str:
    """Generate a deterministic identity for a logical market observation."""

    payload = {
        "source_id": source_id,
        "indicator_id": indicator_id,
        "unit": unit,
        "geography": geography,
        "period": period,
        "attributes": attributes or {},
    }

    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )

    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return f"obs-{digest}"
