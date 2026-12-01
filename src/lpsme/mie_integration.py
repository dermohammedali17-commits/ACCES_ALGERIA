"""MIE-to-LPSME market intelligence integration.

This module keeps macroeconomic and trade observations separate from
legal identity evidence and relationship verification.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from src.data.mie.models import EvidenceBundle, Observation, Retrieval
from src.evidence.provenance import ProvenanceTracker


class MIEIntegrationError(ValueError):
    """Raised when MIE evidence cannot be safely integrated."""


@dataclass(frozen=True)
class MarketObservationEvidence:
    observation_id: str
    provenance_id: str
    source_id: str
    indicator_id: str
    value: float | int | str | None
    unit: str
    geography: str
    period: str
    source_mode: str
    source_url: str
    retrieved_at: str
    classification: str
    validation_status: str
    confidence_level: str | None
    attributes: dict[str, Any]
    source_metadata: dict[str, Any]


@dataclass(frozen=True)
class MarketIntelligenceContext:
    bundle_id: str
    schema_version: str
    retrieved_at: str
    parameters: dict[str, Any]
    observations: tuple[MarketObservationEvidence, ...]
    retrievals: tuple[dict[str, Any], ...]
    integration_status: str = "READ_ONLY_MARKET_CONTEXT"


class MIELPSMEAdapter:
    """Validates and maps MIE bundles into a separate LPSME market context."""

    def __init__(self, provenance_tracker: ProvenanceTracker) -> None:
        self.provenance_tracker = provenance_tracker

    @staticmethod
    def _validate_observation_identity(observation: Observation) -> None:
        if not observation.observation_id:
            raise MIEIntegrationError(
                "Observation is missing its deterministic observation_id."
            )

        if not observation.provenance_id:
            raise MIEIntegrationError(
                f"Observation '{observation.observation_id}' "
                "is missing provenance_id."
            )

        if not observation.source_id.strip():
            raise MIEIntegrationError("Observation source_id cannot be empty.")

    def _resolve_provenance(self, observation: Observation):
        record = self.provenance_tracker.get_provenance(
            observation.provenance_id
        )

        if record is None:
            raise MIEIntegrationError(
                f"Provenance record not found: {observation.provenance_id}"
            )

        if record.source_id != observation.source_id:
            raise MIEIntegrationError(
                f"Provenance source mismatch for "
                f"{observation.observation_id}."
            )

        if record.record_key != observation.observation_id:
            raise MIEIntegrationError(
                f"Provenance record_key mismatch for "
                f"{observation.observation_id}."
            )

        if record.source_url != observation.source_url:
            raise MIEIntegrationError(
                f"Provenance source URL mismatch for "
                f"{observation.observation_id}."
            )

        return record

    def _map_observation(
        self,
        observation: Observation,
    ) -> MarketObservationEvidence:
        self._validate_observation_identity(observation)

        provenance = self._resolve_provenance(observation)

        source = self.provenance_tracker.registry.get_source(
            observation.source_id
        )

        if source is None:
            raise MIEIntegrationError(
                f"Source metadata not registered: {observation.source_id}"
            )

        # The adapter preserves the original status.
        # It never promotes UNVERIFIED evidence to VERIFIED.
        if provenance.validation_status != observation.validation_status:
            raise MIEIntegrationError(
                f"Validation status mismatch for "
                f"{observation.observation_id}."
            )

        return MarketObservationEvidence(
            observation_id=observation.observation_id,
            provenance_id=observation.provenance_id,
            source_id=observation.source_id,
            indicator_id=observation.indicator_id,
            value=observation.value,
            unit=observation.unit,
            geography=observation.geography,
            period=observation.period,
            source_mode=observation.source_mode,
            source_url=observation.source_url,
            retrieved_at=observation.retrieved_at,
            classification=observation.classification,
            validation_status=observation.validation_status,
            confidence_level=observation.confidence_level,
            attributes=dict(observation.attributes),
            source_metadata=source.model_dump(mode="json"),
        )

    @staticmethod
    def _map_retrieval(retrieval: Retrieval) -> dict[str, Any]:
        return asdict(retrieval)

    def integrate(
        self,
        bundle: EvidenceBundle,
    ) -> MarketIntelligenceContext:
        """Validate a complete MIE bundle and produce a read-only context."""

        if not bundle.bundle_id:
            raise MIEIntegrationError("EvidenceBundle bundle_id is required.")

        mapped_observations: list[MarketObservationEvidence] = []

        seen_observation_ids: set[str] = set()
        seen_provenance_ids: set[str] = set()

        for observation in bundle.observations:
            mapped = self._map_observation(observation)

            if mapped.observation_id in seen_observation_ids:
                raise MIEIntegrationError(
                    f"Duplicate observation_id: {mapped.observation_id}"
                )

            if mapped.provenance_id in seen_provenance_ids:
                raise MIEIntegrationError(
                    f"Duplicate provenance_id: {mapped.provenance_id}"
                )

            seen_observation_ids.add(mapped.observation_id)
            seen_provenance_ids.add(mapped.provenance_id)

            mapped_observations.append(mapped)

        return MarketIntelligenceContext(
            bundle_id=bundle.bundle_id,
            schema_version=bundle.schema_version,
            retrieved_at=bundle.retrieved_at,
            parameters=dict(bundle.parameters),
            observations=tuple(mapped_observations),
            retrievals=tuple(
                self._map_retrieval(item)
                for item in bundle.retrievals
            ),
        )
